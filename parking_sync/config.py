"""Configuration loading.

Static settings come from environment variables (a local ``.env`` file is loaded
automatically if present). See ``.env.example`` for the full list and defaults.

Two pieces of input are loaded from JSON files rather than the environment:
  * the POST body              -> :func:`load_payload`   (``payload.json``)
  * the rotating auth token    -> :func:`load_token`     (``token.json``)

The auth token is a JWT obtained by logging in to PMC; it expires (~3 months)
and must be refreshed by logging in again. It is kept out of ``.env`` so a
refresh only touches ``token.json``, never the static config.
"""

from __future__ import annotations

import base64
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv


class ConfigError(Exception):
    """Raised when required configuration is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    api_base_url: str
    api_endpoint: str
    auth_style: str          # bearer | header | query
    api_key_header: str
    api_key_param: str
    token_file: Path          # JSON file holding the rotating auth token
    request_body_file: Path   # JSON file holding the POST body
    output_dir: Path
    request_timeout: int
    duplicate_status: int     # HTTP status meaning "already submitted today"
    duplicate_match: str      # optional substring required in the duplicate body
    auth_url: str             # PMC login endpoint (used only by the login command)
    auth_phone: str           # phone number to log in with (used only by login)
    telegram_bot_token: str   # Telegram bot token for OTP relay (optional)
    telegram_chat_id: str     # Telegram chat to DM for the OTP (optional)
    otp_timeout: int          # seconds to wait for the OTP reply via Telegram
    auto_refresh: bool        # auto-run the Telegram login when the token is expired
    log_dir: Path

    @property
    def url(self) -> str:
        return f"{self.api_base_url.rstrip('/')}/{self.api_endpoint.lstrip('/')}"


@dataclass(frozen=True)
class TokenInfo:
    token: str
    expires_at: datetime | None   # None if the token is opaque / has no exp claim


_VALID_AUTH_STYLES = {"bearer", "header", "query"}


def _require(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ConfigError(f"Required environment variable {name!r} is not set.")
    return value


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name, str(default))
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}.") from exc


def _bool_env(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def load_settings(env_file: str | os.PathLike[str] | None = ".env") -> Settings:
    """Load and validate settings from the environment.

    ``env_file`` is loaded if it exists; real environment variables always win.
    Pass ``env_file=None`` to skip dotenv loading (e.g. in tests).
    """
    if env_file is not None and Path(env_file).exists():
        load_dotenv(env_file, override=False)

    auth_style = os.environ.get("PARKING_API_AUTH_STYLE", "bearer").strip().lower()
    if auth_style not in _VALID_AUTH_STYLES:
        raise ConfigError(
            f"PARKING_API_AUTH_STYLE must be one of {sorted(_VALID_AUTH_STYLES)}, "
            f"got {auth_style!r}."
        )

    request_timeout = _int_env("PARKING_REQUEST_TIMEOUT", 30)
    if request_timeout <= 0:
        raise ConfigError("PARKING_REQUEST_TIMEOUT must be a positive integer.")

    return Settings(
        api_base_url=_require("PARKING_API_BASE_URL"),
        api_endpoint=os.environ.get("PARKING_API_ENDPOINT", "/").strip(),
        auth_style=auth_style,
        api_key_header=os.environ.get("PARKING_API_KEY_HEADER", "X-Api-Key").strip(),
        api_key_param=os.environ.get("PARKING_API_KEY_PARAM", "api_key").strip(),
        token_file=Path(os.environ.get("PARKING_TOKEN_FILE", "token.json")),
        request_body_file=Path(os.environ.get("PARKING_REQUEST_BODY_FILE", "payload.json")),
        output_dir=Path(os.environ.get("PARKING_OUTPUT_DIR", "data")),
        request_timeout=request_timeout,
        duplicate_status=_int_env("PARKING_DUPLICATE_STATUS", 400),
        duplicate_match=os.environ.get("PARKING_DUPLICATE_MATCH", "").strip(),
        auth_url=os.environ.get("PARKING_AUTH_URL", "").strip(),
        auth_phone=os.environ.get("PARKING_AUTH_PHONE", "").strip(),
        telegram_bot_token=os.environ.get("PARKING_TELEGRAM_BOT_TOKEN", "").strip(),
        telegram_chat_id=os.environ.get("PARKING_TELEGRAM_CHAT_ID", "").strip(),
        otp_timeout=_int_env("PARKING_OTP_TIMEOUT", 300),
        auto_refresh=_bool_env("PARKING_AUTO_REFRESH", False),
        log_dir=Path(os.environ.get("PARKING_LOG_DIR", "logs")),
    )


def load_payload(path: str | os.PathLike[str]) -> dict[str, Any]:
    """Load and validate the JSON request body sent with the POST.

    Raises ``ConfigError`` if the file is missing or is not a JSON object.
    """
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"Request body file not found: {p}")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ConfigError(f"Request body file {p} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(
            f"Request body file {p} must contain a JSON object, "
            f"got {type(data).__name__}."
        )
    return data


def load_token(path: str | os.PathLike[str]) -> TokenInfo:
    """Load the auth token from ``token.json`` and decode its expiry if present.

    Expects a JSON object with a non-empty ``authToken`` field (the login
    response can be stored verbatim). Raises ``ConfigError`` if the file is
    missing or has no usable token. Does NOT raise on expiry — the caller
    decides how to handle a stale token (see ``__main__``).
    """
    p = Path(path)
    if not p.exists():
        raise ConfigError(
            f"Auth token file not found: {p}. Log in to generate it "
            f"(see token.example.json for the expected shape)."
        )
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ConfigError(f"Auth token file {p} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"Auth token file {p} must contain a JSON object.")

    token = data.get("authToken")
    if not isinstance(token, str) or not token.strip():
        raise ConfigError(
            f"Auth token file {p} must contain a non-empty 'authToken' string."
        )
    token = token.strip()
    return TokenInfo(token=token, expires_at=_jwt_expiry(token))


def write_token_file(
    path: str | os.PathLike[str],
    token: str,
    *,
    obtained_at: datetime,
    extra: dict[str, Any] | None = None,
) -> datetime | None:
    """Write ``token`` to ``path`` in the shape :func:`load_token` expects.

    Records ``obtainedAt`` and, when the token is a JWT, ``expiresAt`` (both ISO
    UTC) for human reference. Returns the decoded expiry (or None). ``extra``
    adds non-secret metadata (e.g. userId). ``obtained_at`` is passed in rather
    than read from the clock so callers control the timestamp.
    """
    expires_at = _jwt_expiry(token)
    data: dict[str, Any] = {"authToken": token, "obtainedAt": obtained_at.isoformat()}
    if expires_at is not None:
        data["expiresAt"] = expires_at.isoformat()
    if extra:
        data.update(extra)
    Path(path).write_text(json.dumps(data, indent=2), encoding="utf-8")
    return expires_at


def _jwt_expiry(token: str) -> datetime | None:
    """Best-effort read of a JWT's ``exp`` claim (UTC). None if not a JWT/no exp.

    The signature is not verified; we only read the unsecured payload to learn
    when the token stops being accepted.
    """
    parts = token.split(".")
    if len(parts) != 3:
        return None
    try:
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        claims = json.loads(base64.urlsafe_b64decode(padded))
    except (ValueError, json.JSONDecodeError):
        return None
    exp = claims.get("exp")
    if not isinstance(exp, (int, float)):
        return None
    return datetime.fromtimestamp(exp, tz=timezone.utc)
