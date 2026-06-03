"""Logging configuration: console + a rotating file in the log directory."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


def configure_logging(log_dir: Path, level: int = logging.INFO) -> Path:
    """Configure root logging and return the path of the log file."""
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "parking_sync.log"

    root = logging.getLogger()
    root.setLevel(level)
    # Avoid duplicate handlers if called more than once in the same process.
    for handler in list(root.handlers):
        root.removeHandler(handler)

    formatter = logging.Formatter(_FORMAT)

    file_handler = RotatingFileHandler(
        log_file, maxBytes=2_000_000, backupCount=7, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    console = logging.StreamHandler()
    console.setFormatter(formatter)
    root.addHandler(console)

    return log_file
