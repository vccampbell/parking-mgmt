import json

import pytest
import requests
import responses

from parking_sync.api_client import ApiError, ParkingApiClient

PAYLOAD = {"vehicleTag": "ABC123", "duration": 720}
TOKEN = "test-token"


@responses.activate
def test_submit_posts_json_with_bearer_auth(settings):
    responses.add(responses.POST, settings.url, json={"ok": True}, status=201)

    response = ParkingApiClient(settings, payload=PAYLOAD, token=TOKEN).submit()

    assert response.status_code == 201
    request = responses.calls[0].request
    assert request.method == "POST"
    assert request.headers["Authorization"] == "Bearer test-token"
    assert json.loads(request.body) == PAYLOAD


@responses.activate
def test_submit_returns_error_status_without_raising(settings):
    # Non-2xx is returned for the caller to classify, not raised here.
    responses.add(responses.POST, settings.url, status=400, body="already started")
    response = ParkingApiClient(settings, payload=PAYLOAD, token=TOKEN).submit()
    assert response.status_code == 400


@responses.activate
def test_submit_network_error_raises(settings):
    responses.add(responses.POST, settings.url, body=requests.ConnectionError("boom"))
    with pytest.raises(ApiError):
        ParkingApiClient(settings, payload=PAYLOAD, token=TOKEN).submit()


@responses.activate
def test_submit_header_auth_style(settings):
    from dataclasses import replace

    s = replace(settings, auth_style="header", api_key_header="X-Api-Key")
    responses.add(responses.POST, s.url, json={"ok": True}, status=200)

    ParkingApiClient(s, payload=PAYLOAD, token=TOKEN).submit()

    assert responses.calls[0].request.headers["X-Api-Key"] == "test-token"


@responses.activate
def test_submit_query_auth_style(settings):
    from dataclasses import replace

    s = replace(settings, auth_style="query", api_key_param="api_key")
    responses.add(responses.POST, s.url, json={"ok": True}, status=200)

    ParkingApiClient(s, payload=PAYLOAD, token=TOKEN).submit()

    assert "api_key=test-token" in responses.calls[0].request.url
