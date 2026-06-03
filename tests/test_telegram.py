import json

import pytest
import responses

from parking_sync.telegram import TelegramClient, TelegramError

BASE = "https://tg.test"


def _client(**kw):
    return TelegramClient("TOK", "123", api_base=BASE, **kw)


@responses.activate
def test_send_message_posts_chat_id_and_text():
    responses.add(responses.POST, f"{BASE}/botTOK/sendMessage", json={"ok": True, "result": {}})
    _client().send_message("hello")
    body = json.loads(responses.calls[0].request.body)
    assert body == {"chat_id": "123", "text": "hello"}


@responses.activate
def test_get_updates_returns_result():
    responses.add(
        responses.GET, f"{BASE}/botTOK/getUpdates", json={"ok": True, "result": [{"update_id": 5}]}
    )
    assert _client().get_updates() == [{"update_id": 5}]


@responses.activate
def test_not_ok_raises():
    responses.add(
        responses.GET, f"{BASE}/botTOK/getUpdates", json={"ok": False, "description": "bad token"}
    )
    with pytest.raises(TelegramError):
        _client().get_updates()


@responses.activate
def test_wait_for_code_extracts_six_digits_from_matching_chat():
    responses.add(
        responses.GET,
        f"{BASE}/botTOK/getUpdates",
        json={
            "ok": True,
            "result": [
                {"update_id": 10, "message": {"chat": {"id": 123}, "text": "it's 456789"}}
            ],
        },
    )
    assert _client().wait_for_code(after_id=None, overall_timeout=5) == "456789"


@responses.activate
def test_wait_for_code_ignores_other_chats_then_times_out():
    responses.add(
        responses.GET,
        f"{BASE}/botTOK/getUpdates",
        json={
            "ok": True,
            "result": [
                {"update_id": 10, "message": {"chat": {"id": 999}, "text": "111222"}}
            ],
        },
    )
    clock = iter([0, 0, 1, 10])  # deadline=5; last tick (10) exits the loop
    c = _client(monotonic=lambda: next(clock), sleep=lambda _s: None)
    with pytest.raises(TelegramError):
        c.wait_for_code(after_id=None, overall_timeout=5)
