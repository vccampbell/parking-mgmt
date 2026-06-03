"""Minimal Telegram Bot API client used to relay the SMS OTP.

The bot DMs you asking for the 6-digit code (which arrived on your phone by SMS),
then long-polls ``getUpdates`` for your reply. Only the standard HTTPS Bot API is
used -- no extra dependencies, no public endpoint, no webhook.

Run ``python -m parking_sync.telegram`` to discover your chat id during setup.
"""

from __future__ import annotations

import logging
import re
import sys
import time
from typing import Any, Callable

import requests

from .config import ConfigError, load_settings

logger = logging.getLogger(__name__)

_API_BASE = "https://api.telegram.org"
_CODE_RE = re.compile(r"(\d{6})")
_LONG_POLL_SECONDS = 25


class TelegramError(Exception):
    """Raised when a Telegram Bot API call fails or times out."""


class TelegramClient:
    def __init__(
        self,
        token: str,
        chat_id: str,
        *,
        session: requests.Session | None = None,
        request_timeout: int = 30,
        api_base: str = _API_BASE,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        if not token:
            raise ConfigError("PARKING_TELEGRAM_BOT_TOKEN is not set.")
        self.token = token
        self.chat_id = str(chat_id)
        self.session = session or requests.Session()
        self.request_timeout = request_timeout
        self.api_base = api_base.rstrip("/")
        self._monotonic = monotonic
        self._sleep = sleep

    def _call(self, method: str, params: dict[str, Any], *, http_post: bool, read_timeout: int) -> dict:
        url = f"{self.api_base}/bot{self.token}/{method}"
        try:
            if http_post:
                resp = self.session.post(url, json=params, timeout=read_timeout)
            else:
                resp = self.session.get(url, params=params, timeout=read_timeout)
        except requests.RequestException as exc:
            raise TelegramError(f"Telegram {method} request failed: {exc}") from exc
        try:
            body = resp.json()
        except ValueError as exc:
            raise TelegramError(f"Telegram {method} returned non-JSON.") from exc
        if not isinstance(body, dict) or not body.get("ok"):
            desc = body.get("description") if isinstance(body, dict) else None
            raise TelegramError(f"Telegram {method} error: {desc or resp.text[:200]}")
        return body

    def send_message(self, text: str) -> None:
        self._call(
            "sendMessage",
            {"chat_id": self.chat_id, "text": text},
            http_post=True,
            read_timeout=self.request_timeout,
        )

    def get_updates(self, *, offset: int | None = None, timeout: int = 0) -> list[dict]:
        params: dict[str, Any] = {"timeout": timeout}
        if offset is not None:
            params["offset"] = offset
        body = self._call(
            "getUpdates", params, http_post=False, read_timeout=timeout + self.request_timeout
        )
        result = body.get("result", [])
        return result if isinstance(result, list) else []

    def latest_update_id(self) -> int | None:
        """Return the newest pending update id (to skip stale messages)."""
        updates = self.get_updates(timeout=0)
        return updates[-1]["update_id"] if updates else None

    def wait_for_code(self, *, after_id: int | None, overall_timeout: int) -> str:
        """Long-poll for a 6-digit reply from the configured chat.

        Ignores updates at or before ``after_id`` (messages from before we asked)
        and messages from other chats. Raises ``TelegramError`` on timeout.
        """
        deadline = self._monotonic() + overall_timeout
        offset = (after_id + 1) if after_id is not None else None
        while self._monotonic() < deadline:
            remaining = int(deadline - self._monotonic())
            if remaining <= 0:
                break
            updates = self.get_updates(offset=offset, timeout=min(_LONG_POLL_SECONDS, remaining))
            for update in updates:
                offset = update["update_id"] + 1
                message = update.get("message") or update.get("edited_message") or {}
                chat = str((message.get("chat") or {}).get("id", ""))
                if self.chat_id and chat != self.chat_id:
                    continue
                match = _CODE_RE.search(message.get("text") or "")
                if match:
                    return match.group(1)
            if not updates:
                self._sleep(1)
        raise TelegramError("Timed out waiting for the OTP reply on Telegram.")


def main(argv: list[str] | None = None) -> int:
    """Setup helper: print chat ids from recent messages sent to the bot."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        settings = load_settings()
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1
    if not settings.telegram_bot_token:
        print("PARKING_TELEGRAM_BOT_TOKEN is not set in .env.", file=sys.stderr)
        return 1

    client = TelegramClient(settings.telegram_bot_token, chat_id="")
    try:
        updates = client.get_updates(timeout=0)
    except TelegramError as exc:
        print(f"Telegram error: {exc}", file=sys.stderr)
        return 2

    if not updates:
        print("No recent messages. Send your bot a message in Telegram, then re-run this.")
        return 0

    print("Recent chats that messaged the bot (use the id as PARKING_TELEGRAM_CHAT_ID):")
    seen = set()
    for update in updates:
        chat = ((update.get("message") or {}).get("chat")) or {}
        cid = chat.get("id")
        if cid is None or cid in seen:
            continue
        seen.add(cid)
        name = chat.get("username") or chat.get("first_name") or chat.get("title") or "?"
        print(f"  {cid}  ({name})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
