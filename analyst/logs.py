"""Logging to stderr and logs/backend.log, with tokens masked. stdout stays free for the protocol lines."""

from __future__ import annotations

import logging
import logging.handlers
import re
import sys
from pathlib import Path

from analyst import paths

MAX_BYTES = 2 * 1024 * 1024
BACKUP_COUNT = 5
FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"

# BLUEPRINT section 15. The whole match is replaced, except the group named "keep".
_PATTERNS = [
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"ya29\.[0-9A-Za-z_\-.]+"),
    re.compile(r"1//[0-9A-Za-z_\-]{10,}"),
    re.compile(r"IGAA[0-9A-Za-z_\-]{10,}"),
    re.compile(r"EAA[0-9A-Za-z]{10,}"),
    re.compile(r"(?<![0-9])[0-9]{6,12}:[A-Za-z0-9_\-]{30,}"),  # Telegram bot token
    # Tokens in URLs, for example the launch token in an access log line.
    re.compile(r"(?P<keep>[?&](?:token|code|state|access_token|refresh_token|client_secret)=)[^&\s\"']+"),
]
MASK = "***"


def mask(text: str) -> str:
    for pattern in _PATTERNS:
        text = pattern.sub(lambda m: (m.groupdict().get("keep") or "") + MASK, text)
    return text


class MaskingFormatter(logging.Formatter):
    """Masks the final text, so messages, arguments, and tracebacks are all covered."""

    def format(self, record: logging.LogRecord) -> str:
        return mask(super().format(record))


def setup(level: int = logging.INFO, log_file: Path | None = None, to_file: bool = True) -> Path | None:
    """Configure the root logger: stderr + a rotating file (5 x 2 MB). Returns the log file path."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()
    formatter = MaskingFormatter(FORMAT)

    err = logging.StreamHandler(sys.stderr)
    err.setFormatter(formatter)
    root.addHandler(err)

    path = None
    if to_file:
        path = log_file or paths.logs_dir() / "backend.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.handlers.RotatingFileHandler(
            path, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8")
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)

    root.setLevel(level)
    # Every Telegram long poll would be logged at INFO, with the bot token in the URL.
    for noisy in ("httpx", "httpcore", "googleapiclient.discovery_cache", "apscheduler.executors.default"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    return path
