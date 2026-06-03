"""Write the raw API response to a dated local file.

Writes are atomic: data goes to a temp file in the target directory which is
then renamed into place, so a crashed run never leaves a half-written file.
"""

from __future__ import annotations

import logging
import os
from datetime import date
from pathlib import Path

logger = logging.getLogger(__name__)

# Maps a response Content-Type to the file extension used for the saved file.
_CONTENT_TYPE_EXT = {
    "application/json": "json",
    "text/json": "json",
    "application/xml": "xml",
    "text/xml": "xml",
    "text/csv": "csv",
    "text/plain": "txt",
    "text/html": "html",
}


def _atomic_write_text(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    os.replace(tmp, path)  # atomic on Windows and POSIX


def extension_for_content_type(content_type: str) -> str:
    """Pick a file extension from a response Content-Type header (default: json)."""
    ct = (content_type or "").split(";")[0].strip().lower()
    return _CONTENT_TYPE_EXT.get(ct, "json")


def write_response(
    content: str,
    output_dir: Path,
    run_date: date,
    extension: str = "json",
) -> Path:
    """Save ``content`` verbatim to ``output_dir`` using a date-stamped filename.

    Re-running the same date overwrites the existing file. Returns the path.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    ext = extension.lstrip(".") or "json"
    path = output_dir / f"parking-{run_date.isoformat()}.{ext}"
    _atomic_write_text(path, content)
    logger.info("Wrote response (%d bytes) to %s", len(content), path)
    return path
