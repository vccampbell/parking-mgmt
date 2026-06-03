from pathlib import Path

import pytest

from parking_sync.config import Settings


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        api_base_url="https://api.test.local",
        api_endpoint="/v1/sessions",
        auth_style="bearer",
        api_key_header="X-Api-Key",
        api_key_param="api_key",
        token_file=tmp_path / "token.json",
        request_body_file=tmp_path / "payload.json",
        output_dir=tmp_path / "data",
        request_timeout=5,
        duplicate_status=400,
        duplicate_match="",
        auth_url="https://auth.test.local/",
        auth_phone="+15551234567",
        telegram_bot_token="",
        telegram_chat_id="",
        otp_timeout=5,
        auto_refresh=False,
        log_dir=tmp_path / "logs",
    )
