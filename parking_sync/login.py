"""Login: obtain a fresh auth token via the PMC SMS-OTP flow.

The 6-digit code is delivered to your phone by SMS; this command collects it
through an "OTP channel" and exchanges it for a JWT written to ``token.json``:

  * console  -- prompt on the terminal (default; for running it by hand)
  * telegram -- DM you for the code and read your reply (unattended-friendly)

    python -m parking_sync.login              # console
    python -m parking_sync.login --telegram   # Telegram DM
    python -m parking_sync.login --otp 123456 # skip the prompt (code already in hand)

Exit codes: 0 = token written, 1 = configuration error, 2 = login failed.
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timezone
from typing import Protocol

import requests

from .config import (
    ConfigError,
    Settings,
    load_settings,
    write_token_file,
)
from .logging_setup import configure_logging
from .telegram import TelegramClient, TelegramError

logger = logging.getLogger(__name__)


class LoginError(Exception):
    """Raised when the OTP login flow fails."""


# --- OTP channels --------------------------------------------------------------

class OtpChannel(Protocol):
    def request_code(self, phone: str) -> str: ...
    def notify(self, message: str) -> None: ...


class ConsoleChannel:
    def request_code(self, phone: str) -> str:
        return input(f"Enter the 6-digit code sent to {phone}: ").strip()

    def notify(self, message: str) -> None:
        logger.info("%s", message)


class TelegramChannel:
    def __init__(self, settings: Settings, client: TelegramClient | None = None):
        if not settings.telegram_bot_token or not settings.telegram_chat_id:
            raise ConfigError(
                "Telegram OTP requires PARKING_TELEGRAM_BOT_TOKEN and "
                "PARKING_TELEGRAM_CHAT_ID (see .env.example)."
            )
        self.client = client or TelegramClient(
            settings.telegram_bot_token,
            settings.telegram_chat_id,
            request_timeout=settings.request_timeout,
        )
        self.timeout = settings.otp_timeout

    def request_code(self, phone: str) -> str:
        after = self.client.latest_update_id()
        self.client.send_message(
            f"\U0001f17f️ Parking JWT expired. Reply here with the 6-digit code "
            f"just sent by SMS to {_mask_phone(phone)}."
        )
        logger.info("Asked for the OTP on Telegram; waiting up to %ds for a reply.", self.timeout)
        return self.client.wait_for_code(after_id=after, overall_timeout=self.timeout)

    def notify(self, message: str) -> None:
        try:
            self.client.send_message(message)
        except TelegramError as exc:
            logger.warning("Telegram notify failed: %s", exc)


def _mask_phone(phone: str) -> str:
    return f"•••{phone[-4:]}" if len(phone) >= 4 else phone


# --- core flow -----------------------------------------------------------------

def _require_auth_settings(settings: Settings) -> None:
    missing = [
        name
        for name, value in (
            ("PARKING_AUTH_URL", settings.auth_url),
            ("PARKING_AUTH_PHONE", settings.auth_phone),
        )
        if not value
    ]
    if missing:
        raise ConfigError(
            "Login requires " + " and ".join(missing) + " to be set (see .env.example)."
        )


def _post_action(
    session: requests.Session, settings: Settings, body: dict[str, str]
) -> requests.Response:
    try:
        response = session.post(settings.auth_url, json=body, timeout=settings.request_timeout)
    except requests.RequestException as exc:
        raise LoginError(f"Request to {settings.auth_url} failed: {exc}") from exc
    if not response.ok:
        raise LoginError(
            f"{body['action']} returned HTTP {response.status_code}: {response.text[:300]}"
        )
    return response


def send_otp(session: requests.Session, settings: Settings) -> None:
    """Trigger an SMS one-time code to the configured phone number."""
    logger.info("Requesting OTP for %s ...", _mask_phone(settings.auth_phone))
    _post_action(session, settings, {"action": "sendCustomerOTP", "phone": settings.auth_phone})
    logger.info("OTP sent.")


def verify_otp(session: requests.Session, settings: Settings, otp: str) -> tuple[str, dict]:
    """Exchange the OTP for an auth token. Returns (token, customer_dict)."""
    response = _post_action(
        session,
        settings,
        {"action": "verifyCustomerOTP", "phone": settings.auth_phone, "otp": otp},
    )
    try:
        body = response.json()
    except ValueError as exc:
        raise LoginError("verifyCustomerOTP response was not valid JSON.") from exc

    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, dict):
        raise LoginError("verifyCustomerOTP response had no 'data' object.")
    token = data.get("authToken")
    if not isinstance(token, str) or not token.strip():
        raise LoginError(
            "verifyCustomerOTP returned an empty authToken "
            "(wrong/expired code, or the token is delivered another way)."
        )
    customer = data.get("customer") if isinstance(data.get("customer"), dict) else {}
    return token.strip(), customer


def _save_token(settings: Settings, token: str, customer: dict) -> datetime | None:
    extra = {}
    user_id = customer.get("userId")
    if isinstance(user_id, str):
        extra["userId"] = user_id
    return write_token_file(
        settings.token_file, token, obtained_at=datetime.now(timezone.utc), extra=extra
    )


def perform_login(
    session: requests.Session, settings: Settings, channel: OtpChannel
) -> datetime | None:
    """Full flow: send OTP, collect the code via ``channel``, verify, save.

    Returns the new token's expiry (or None). Raises LoginError/TelegramError.
    Reused by both the CLI and the daily job's auto-refresh.
    """
    _require_auth_settings(settings)
    send_otp(session, settings)
    code = channel.request_code(settings.auth_phone)
    token, customer = verify_otp(session, settings, code)
    expires_at = _save_token(settings, token, customer)
    channel.notify(
        "✅ Parking token refreshed"
        + (f", valid until {expires_at.date()}." if expires_at else ".")
    )
    return expires_at


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="parking_sync.login",
        description="Log in via SMS OTP and write the auth token to token.json.",
    )
    parser.add_argument(
        "--otp",
        default=None,
        help="Provide the 6-digit code non-interactively (skips OTP request and prompt).",
    )
    parser.add_argument(
        "--telegram",
        action="store_true",
        help="Collect the code via a Telegram DM instead of the terminal.",
    )
    parser.add_argument("--verbose", action="store_true", help="DEBUG-level logging.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    try:
        settings = load_settings()
        _require_auth_settings(settings)
        channel: OtpChannel = TelegramChannel(settings) if args.telegram else ConsoleChannel()
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    configure_logging(settings.log_dir, level=logging.DEBUG if args.verbose else logging.INFO)

    session = requests.Session()
    try:
        if args.otp is not None:
            # Code already in hand: skip the SMS request and the channel prompt.
            token, customer = verify_otp(session, settings, args.otp)
            expires_at = _save_token(settings, token, customer)
        else:
            expires_at = perform_login(session, settings, channel)
    except (LoginError, TelegramError) as exc:
        logger.error("Login failed: %s", exc)
        return 2
    except (KeyboardInterrupt, EOFError):
        logger.error("Login cancelled.")
        return 2

    if expires_at is not None:
        logger.info("Token written to %s (expires %s).", settings.token_file, expires_at.isoformat())
    else:
        logger.info("Token written to %s (no readable expiry).", settings.token_file)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
