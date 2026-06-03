import json

import pytest
import responses

from parking_sync.config import load_token
from parking_sync.login import LoginError, send_otp, verify_otp
import parking_sync.login as login_mod
import requests

CUSTOMER = {"userId": "00000000-0000-0000-0000-000000000000", "phone": "+15551234567"}


@responses.activate
def test_send_otp_posts_send_action(settings):
    responses.add(responses.POST, settings.auth_url, json={"ok": True}, status=200)
    send_otp(requests.Session(), settings)
    assert json.loads(responses.calls[0].request.body) == {
        "action": "sendCustomerOTP",
        "phone": settings.auth_phone,
    }


@responses.activate
def test_verify_otp_returns_token(settings):
    responses.add(
        responses.POST,
        settings.auth_url,
        json={"data": {"customer": CUSTOMER, "authToken": "the-jwt"}},
        status=200,
    )
    token, customer = verify_otp(requests.Session(), settings, "123456")
    assert token == "the-jwt"
    assert customer["userId"] == CUSTOMER["userId"]
    body = json.loads(responses.calls[0].request.body)
    assert body == {"action": "verifyCustomerOTP", "phone": settings.auth_phone, "otp": "123456"}


@responses.activate
def test_verify_otp_empty_token_raises(settings):
    # Mirrors the sample response where data.authToken is "".
    responses.add(
        responses.POST,
        settings.auth_url,
        json={"data": {"customer": CUSTOMER, "authToken": ""}},
        status=200,
    )
    with pytest.raises(LoginError):
        verify_otp(requests.Session(), settings, "000000")


@responses.activate
def test_verify_otp_http_error_raises(settings):
    responses.add(responses.POST, settings.auth_url, status=401, body="bad code")
    with pytest.raises(LoginError):
        verify_otp(requests.Session(), settings, "999999")


@responses.activate
def test_main_writes_token_file(settings, monkeypatch):
    responses.add(responses.POST, settings.auth_url, json={"ok": True}, status=200)
    responses.add(
        responses.POST,
        settings.auth_url,
        json={"data": {"customer": CUSTOMER, "authToken": "fresh-jwt"}},
        status=200,
    )
    monkeypatch.setattr(login_mod, "load_settings", lambda: settings)
    monkeypatch.setattr("builtins.input", lambda _prompt="": "654321")

    rc = login_mod.main([])

    assert rc == 0
    info = load_token(settings.token_file)
    assert info.token == "fresh-jwt"
    saved = json.loads(settings.token_file.read_text(encoding="utf-8"))
    assert saved["userId"] == CUSTOMER["userId"]
    assert "obtainedAt" in saved


def test_main_missing_auth_config_returns_1(settings, monkeypatch):
    from dataclasses import replace

    monkeypatch.setattr(login_mod, "load_settings", lambda: replace(settings, auth_url=""))
    assert login_mod.main([]) == 1


# --- Telegram channel ---

class FakeTgClient:
    def __init__(self, code="222333"):
        self.code = code
        self.sent = []

    def latest_update_id(self):
        return None

    def send_message(self, text):
        self.sent.append(text)

    def wait_for_code(self, *, after_id, overall_timeout):
        return self.code


def _telegram_settings(settings):
    from dataclasses import replace

    return replace(settings, telegram_bot_token="T", telegram_chat_id="123")


def test_telegram_channel_prompts_and_returns_code(settings):
    s = _telegram_settings(settings)
    channel = login_mod.TelegramChannel(s, client=FakeTgClient("222333"))
    assert channel.request_code(s.auth_phone) == "222333"
    assert channel.client.sent  # a prompt was DMed


def test_telegram_channel_requires_config(settings):
    from parking_sync.config import ConfigError

    with pytest.raises(ConfigError):
        login_mod.TelegramChannel(settings)  # no telegram_* in base fixture


@responses.activate
def test_perform_login_via_telegram(settings):
    s = _telegram_settings(settings)
    responses.add(responses.POST, s.auth_url, json={"ok": True}, status=200)  # sendOTP
    responses.add(
        responses.POST,
        s.auth_url,
        json={"data": {"customer": CUSTOMER, "authToken": "tg-jwt"}},
        status=200,
    )  # verifyOTP
    channel = login_mod.TelegramChannel(s, client=FakeTgClient("654321"))

    login_mod.perform_login(requests.Session(), s, channel)

    assert load_token(s.token_file).token == "tg-jwt"
    assert any("refreshed" in m.lower() for m in channel.client.sent)
