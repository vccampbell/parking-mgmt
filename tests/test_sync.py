from datetime import date

import pytest

from parking_sync.api_client import ApiError
from parking_sync.sync import run_sync

PAYLOAD = {"vehicleTag": "ABC123", "duration": 720}
TOKEN = "test-token"


class FakeResponse:
    def __init__(self, status_code=200, text="{}", content_type="application/json"):
        self.status_code = status_code
        self.text = text
        self.headers = {"Content-Type": content_type}


class FakeClient:
    def __init__(self, response):
        self._response = response
        self.called = False

    def submit(self):
        self.called = True
        return self._response


def test_run_sync_saves_response(settings):
    client = FakeClient(FakeResponse(201, '{"ok": true}', "application/json"))
    result = run_sync(
        settings,
        run_date=date(2026, 6, 2),
        payload=PAYLOAD,
        token=TOKEN,
        client=client,
    )
    assert client.called is True
    assert result.status_code == 201
    assert result.already_submitted is False
    assert result.file is not None
    assert result.file.suffix == ".json"
    assert result.file.read_text(encoding="utf-8") == '{"ok": true}'


def test_run_sync_extension_from_content_type(settings):
    client = FakeClient(FakeResponse(200, "plain body", "text/plain"))
    result = run_sync(
        settings, run_date=date(2026, 6, 2), payload=PAYLOAD, token=TOKEN, client=client
    )
    assert result.file.suffix == ".txt"


def test_run_sync_duplicate_is_already_submitted(settings):
    client = FakeClient(FakeResponse(400, "session already started"))
    result = run_sync(
        settings, run_date=date(2026, 6, 2), payload=PAYLOAD, token=TOKEN, client=client
    )
    assert result.already_submitted is True
    assert result.status_code == 400
    assert result.file is None
    assert not settings.output_dir.exists()


def test_run_sync_other_error_raises(settings):
    client = FakeClient(FakeResponse(500, "server boom"))
    with pytest.raises(ApiError):
        run_sync(
            settings, run_date=date(2026, 6, 2), payload=PAYLOAD, token=TOKEN, client=client
        )


def test_run_sync_dry_run_does_not_call_api(settings):
    client = FakeClient(FakeResponse())
    result = run_sync(
        settings,
        run_date=date(2026, 6, 2),
        payload=PAYLOAD,
        token=TOKEN,
        dry_run=True,
        client=client,
    )
    assert client.called is False
    assert result.status_code is None
    assert result.file is None
    assert not settings.output_dir.exists()
