import base64
import json

import pytest

from parking_sync.config import ConfigError, load_payload, load_settings, load_token


def _make_jwt(claims: dict) -> str:
    """Build an unsigned-looking JWT with the given claims (header.payload.sig)."""
    def seg(obj: dict) -> str:
        raw = json.dumps(obj).encode("utf-8")
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    return f"{seg({'alg': 'HS256', 'typ': 'JWT'})}.{seg(claims)}.signature"


# --- settings ---

def test_load_settings_reads_env(monkeypatch):
    monkeypatch.setenv("PARKING_API_BASE_URL", "https://api.test.local/")
    monkeypatch.setenv("PARKING_API_ENDPOINT", "/v1/things")
    settings = load_settings(env_file=None)
    assert settings.url == "https://api.test.local/v1/things"
    assert settings.duplicate_status == 400


def test_missing_base_url_raises(monkeypatch):
    monkeypatch.delenv("PARKING_API_BASE_URL", raising=False)
    with pytest.raises(ConfigError):
        load_settings(env_file=None)


def test_invalid_auth_style_raises(monkeypatch):
    monkeypatch.setenv("PARKING_API_BASE_URL", "https://api.test.local")
    monkeypatch.setenv("PARKING_API_AUTH_STYLE", "magic")
    with pytest.raises(ConfigError):
        load_settings(env_file=None)


def test_non_positive_timeout_raises(monkeypatch):
    monkeypatch.setenv("PARKING_API_BASE_URL", "https://api.test.local")
    monkeypatch.setenv("PARKING_REQUEST_TIMEOUT", "0")
    with pytest.raises(ConfigError):
        load_settings(env_file=None)


# --- payload ---

def test_load_payload_reads_json(tmp_path):
    f = tmp_path / "payload.json"
    f.write_text('{"vehicleTag": "ABC123", "duration": 720}', encoding="utf-8")
    assert load_payload(f) == {"vehicleTag": "ABC123", "duration": 720}


def test_load_payload_missing_raises(tmp_path):
    with pytest.raises(ConfigError):
        load_payload(tmp_path / "nope.json")


def test_load_payload_non_object_raises(tmp_path):
    f = tmp_path / "payload.json"
    f.write_text("[1, 2, 3]", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_payload(f)


# --- token ---

def test_load_token_reads_auth_token(tmp_path):
    f = tmp_path / "token.json"
    f.write_text('{"authToken": "opaque-token"}', encoding="utf-8")
    info = load_token(f)
    assert info.token == "opaque-token"
    assert info.expires_at is None  # opaque, no JWT exp


def test_load_token_missing_raises(tmp_path):
    with pytest.raises(ConfigError):
        load_token(tmp_path / "token.json")


def test_load_token_no_auth_token_raises(tmp_path):
    f = tmp_path / "token.json"
    f.write_text('{"somethingElse": "x"}', encoding="utf-8")
    with pytest.raises(ConfigError):
        load_token(f)


def test_load_token_decodes_jwt_expiry(tmp_path):
    # exp = 2030-01-01T00:00:00Z
    jwt = _make_jwt({"sub": "user", "exp": 1893456000})
    f = tmp_path / "token.json"
    f.write_text(json.dumps({"authToken": jwt}), encoding="utf-8")
    info = load_token(f)
    assert info.token == jwt
    assert info.expires_at is not None
    assert info.expires_at.year == 2030
