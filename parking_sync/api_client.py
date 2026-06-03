"""HTTP client for the external parking API.

Sends a single POST (with a JSON body and a bearer/header/query auth token) and
returns the raw response. Interpreting the status (success vs. "already
submitted today" vs. error) is left to the caller in ``sync.py``.

The POST is intentionally NOT retried: it creates a parking session on the
remote side, so an automatic retry after a transient error could submit a
duplicate. Only idempotent reads are safe to retry, and this client issues none.
"""

from __future__ import annotations

import logging
from typing import Any

import requests

from .config import Settings

logger = logging.getLogger(__name__)


class ApiError(Exception):
    """Raised when the request cannot be completed (network/transport failure)."""


class ParkingApiClient:
    def __init__(
        self,
        settings: Settings,
        payload: dict[str, Any],
        token: str,
        session: requests.Session | None = None,
    ):
        self.settings = settings
        self.payload = payload
        self.token = token
        self.session = session or requests.Session()

    def _auth_kwargs(self) -> tuple[dict[str, str], dict[str, str]]:
        """Return (headers, params) carrying the auth token per the configured style."""
        headers: dict[str, str] = {"Accept": "application/json"}
        params: dict[str, str] = {}
        style = self.settings.auth_style
        if style == "bearer":
            headers["Authorization"] = f"Bearer {self.token}"
        elif style == "header":
            headers[self.settings.api_key_header] = self.token
        elif style == "query":
            params[self.settings.api_key_param] = self.token
        return headers, params

    def submit(self) -> requests.Response:
        """POST the JSON payload and return the response.

        Raises ``ApiError`` only on a network/transport failure. Any HTTP
        response (including 4xx/5xx) is returned for the caller to classify.
        """
        headers, params = self._auth_kwargs()
        url = self.settings.url
        logger.info("POST %s", url)
        try:
            response = self.session.post(
                url,
                json=self.payload,
                headers=headers,
                params=params,
                timeout=self.settings.request_timeout,
            )
        except requests.RequestException as exc:
            raise ApiError(f"Request to {url} failed: {exc}") from exc

        logger.info("API returned HTTP %s", response.status_code)
        return response
