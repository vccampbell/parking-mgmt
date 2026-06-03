from dataclasses import replace
from datetime import datetime, timedelta, timezone

import parking_sync.__main__ as m
from parking_sync.config import TokenInfo


def _tok(days_from_now):
    return TokenInfo(token="t", expires_at=datetime.now(timezone.utc) + timedelta(days=days_from_now))


def test_valid_token_passes_through(settings):
    code, tok = m._resolve_token(settings, _tok(60), allow_refresh=True)
    assert code is None
    assert tok.token == "t"


def test_expired_without_autorefresh_exits_1(settings):
    # auto_refresh is False in the fixture.
    code, _ = m._resolve_token(settings, _tok(-1), allow_refresh=True)
    assert code == 1


def test_expired_dry_run_does_not_refresh(settings, monkeypatch):
    s = replace(settings, auto_refresh=True, telegram_bot_token="T", telegram_chat_id="123")
    called = []
    monkeypatch.setattr(m, "perform_login", lambda *a, **k: called.append(True))
    code, _ = m._resolve_token(s, _tok(-1), allow_refresh=False)
    assert code == 1
    assert called == []  # no SMS/login triggered during a dry run


def test_expired_autorefresh_returns_new_token(settings, monkeypatch):
    s = replace(settings, auto_refresh=True, telegram_bot_token="T", telegram_chat_id="123")
    fresh = TokenInfo(token="new", expires_at=datetime.now(timezone.utc) + timedelta(days=90))
    monkeypatch.setattr(m, "TelegramChannel", lambda *a, **k: object())
    monkeypatch.setattr(m, "perform_login", lambda *a, **k: None)
    monkeypatch.setattr(m, "load_token", lambda *a, **k: fresh)

    code, tok = m._resolve_token(s, _tok(-1), allow_refresh=True)
    assert code is None
    assert tok.token == "new"


def test_expired_autorefresh_requires_telegram(settings):
    s = replace(settings, auto_refresh=True)  # no telegram config
    code, _ = m._resolve_token(s, _tok(-1), allow_refresh=True)
    assert code == 1


def test_warn_window_sends_proactive_telegram(settings, monkeypatch):
    s = replace(settings, telegram_bot_token="T", telegram_chat_id="123")
    sent = []

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def send_message(self, text):
            sent.append(text)

    monkeypatch.setattr(m, "TelegramClient", FakeClient)
    code, _ = m._resolve_token(s, _tok(3), allow_refresh=True)
    assert code is None
    assert sent and "expires" in sent[0].lower()
