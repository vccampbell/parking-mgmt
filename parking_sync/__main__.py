"""Command-line entry point: ``python -m parking_sync``.

Exit codes: 0 = success (incl. already-submitted), 1 = configuration error
(incl. missing/expired token), 2 = sync/runtime error.
This is the command Windows Task Scheduler runs each weekday.
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date, datetime, timezone

import requests

from .api_client import ApiError
from .config import ConfigError, Settings, TokenInfo, load_payload, load_settings, load_token
from .login import LoginError, TelegramChannel, perform_login
from .logging_setup import configure_logging
from .sync import run_sync
from .telegram import TelegramClient, TelegramError

logger = logging.getLogger(__name__)

# Warn this many days before the auth token expires.
_EXPIRY_WARN_DAYS = 7


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="parking_sync",
        description="Submit the daily parking session to the external API.",
    )
    parser.add_argument(
        "--date",
        type=lambda s: datetime.strptime(s, "%Y-%m-%d").date(),
        default=None,
        help="Run date stamp for output files (YYYY-MM-DD). Defaults to today.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Log what would be sent but make no request (sends nothing).",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable DEBUG-level logging.",
    )
    return parser.parse_args(argv)


def _telegram_configured(settings: Settings) -> bool:
    return bool(settings.telegram_bot_token and settings.telegram_chat_id)


def _best_effort_telegram(settings: Settings, message: str) -> None:
    """Send a Telegram notice without ever failing the run."""
    if not _telegram_configured(settings):
        return
    try:
        TelegramClient(
            settings.telegram_bot_token,
            settings.telegram_chat_id,
            request_timeout=settings.request_timeout,
        ).send_message(message)
    except (TelegramError, ConfigError) as exc:
        logger.warning("Telegram notification failed: %s", exc)


def _auto_refresh(settings: Settings) -> TokenInfo | None:
    """Run the Telegram login flow to replace an expired token. None on failure."""
    if not settings.auto_refresh:
        logger.error("Auth token expired. Log in again (run the login command) to refresh token.json.")
        return None
    if not _telegram_configured(settings):
        logger.error(
            "Auto-refresh is enabled but PARKING_TELEGRAM_* is not configured; cannot refresh."
        )
        return None

    logger.warning("Auth token expired; attempting Telegram auto-refresh.")
    try:
        perform_login(requests.Session(), settings, TelegramChannel(settings))
    except (LoginError, TelegramError, ConfigError) as exc:
        logger.error("Auto-refresh failed: %s", exc)
        return None
    return load_token(settings.token_file)


def _resolve_token(
    settings: Settings, token: TokenInfo, *, allow_refresh: bool
) -> tuple[int | None, TokenInfo]:
    """Handle expiry: warn near expiry, auto-refresh once expired.

    Returns (exit_code_or_None, token). A non-None exit code means stop now.
    ``allow_refresh`` is False for dry runs so they never trigger a real SMS.
    """
    if token.expires_at is None:
        logger.debug("Auth token has no readable expiry; skipping expiry check.")
        return None, token

    now = datetime.now(timezone.utc)
    if token.expires_at <= now:
        if not allow_refresh:
            logger.error("Auth token expired at %s.", token.expires_at.isoformat())
            return 1, token
        refreshed = _auto_refresh(settings)
        if refreshed is None:
            return 1, token
        if refreshed.expires_at is not None and refreshed.expires_at <= now:
            logger.error("Refreshed token is already expired; aborting.")
            return 1, refreshed
        logger.info("Token refreshed; continuing.")
        return None, refreshed

    days_left = (token.expires_at - now).days
    if days_left <= _EXPIRY_WARN_DAYS:
        logger.warning(
            "Auth token expires in %d day(s) at %s. Log in again soon to refresh it.",
            days_left,
            token.expires_at.isoformat(),
        )
        _best_effort_telegram(
            settings,
            f"⏰ Parking JWT expires in {days_left} day(s). "
            f"Run the login command to refresh it.",
        )
    else:
        logger.debug("Auth token valid until %s.", token.expires_at.isoformat())
    return None, token


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    run_date = args.date or date.today()

    try:
        settings = load_settings()
        payload = load_payload(settings.request_body_file)
        token = load_token(settings.token_file)
    except ConfigError as exc:
        # Logging may not be configured yet; print to stderr too.
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    configure_logging(settings.log_dir, level=logging.DEBUG if args.verbose else logging.INFO)

    expiry_exit, token = _resolve_token(settings, token, allow_refresh=not args.dry_run)
    if expiry_exit is not None:
        return expiry_exit

    try:
        result = run_sync(
            settings,
            run_date=run_date,
            payload=payload,
            token=token.token,
            dry_run=args.dry_run,
        )
    except ApiError as exc:
        logger.error("Sync failed: %s", exc)
        return 2
    except Exception:  # noqa: BLE001 - last-resort guard so scheduler sees exit code 2
        logger.exception("Unexpected error during sync.")
        return 2

    if result.already_submitted:
        logger.info("Already submitted for %s; nothing to do.", result.run_date)
    elif result.status_code is None:
        logger.info("Dry run complete for %s.", result.run_date)
    else:
        logger.info("Done. HTTP %s for %s -> %s", result.status_code, result.run_date, result.file)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
