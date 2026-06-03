"""Orchestration: POST the payload to the API and save the raw response."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import requests

from .api_client import ApiError, ParkingApiClient
from .config import Settings
from .storage import extension_for_content_type, write_response

logger = logging.getLogger(__name__)


@dataclass
class SyncResult:
    status_code: int | None    # None on a dry run (no request was sent)
    file: Path | None
    run_date: date
    already_submitted: bool = False


def _is_duplicate(settings: Settings, response: requests.Response) -> bool:
    """True if the response means the session was already submitted today."""
    if response.status_code != settings.duplicate_status:
        return False
    if settings.duplicate_match:
        return settings.duplicate_match.lower() in (response.text or "").lower()
    return True


def run_sync(
    settings: Settings,
    run_date: date,
    payload: dict[str, Any],
    token: str,
    dry_run: bool = False,
    client: ParkingApiClient | None = None,
) -> SyncResult:
    """Run one sync cycle.

    ``dry_run`` logs what would be sent and makes NO request: the POST creates a
    parking session, so it must not fire during a dry run.
    ``client`` is injectable for testing.
    """
    if dry_run:
        logger.info(
            "Dry run: would POST to %s with a %d-field body; not sending.",
            settings.url,
            len(payload),
        )
        return SyncResult(status_code=None, file=None, run_date=run_date)

    client = client or ParkingApiClient(settings, payload=payload, token=token)
    response = client.submit()
    status = response.status_code

    if 200 <= status < 300:
        ext = extension_for_content_type(response.headers.get("Content-Type", ""))
        path = write_response(response.text, settings.output_dir, run_date, ext)
        logger.info("Sync complete: HTTP %s -> %s", status, path)
        return SyncResult(status_code=status, file=path, run_date=run_date)

    if _is_duplicate(settings, response):
        logger.info(
            "Already submitted for %s (HTTP %s): %s",
            run_date,
            status,
            (response.text or "")[:300],
        )
        return SyncResult(
            status_code=status, file=None, run_date=run_date, already_submitted=True
        )

    raise ApiError(
        f"API returned HTTP {status} for {settings.url}: {(response.text or '')[:500]}"
    )
