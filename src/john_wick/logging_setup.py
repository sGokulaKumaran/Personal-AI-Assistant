"""Structured logging configuration with automatic API-secret redaction."""

from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable


_SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    re.compile(r"gsk_[0-9A-Za-z]{20,}"),
    re.compile(r"sk-or-v1-[0-9A-Za-z]{20,}"),
    re.compile(r"sk-[0-9A-Za-z\-_]{20,}"),
    re.compile(r"tvly-[0-9A-Za-z\-_]{16,}"),
]


def redact_text(text: str, active_secrets: list[str] | None = None) -> str:
    if not text:
        return text
    masked = text
    for pat in _SECRET_PATTERNS:
        masked = pat.sub("[REDACTED_SECRET]", masked)
    if active_secrets:
        for secret in active_secrets:
            if secret and len(secret) >= 6:
                masked = masked.replace(secret, "[REDACTED_SECRET]")
    return masked


class SecretRedactingFilter(logging.Filter):
    """Log filter scrubbing known key prefixes and active vault secrets."""

    def __init__(self, secret_supplier: Callable[[], list[str]] | None = None) -> None:
        super().__init__()
        self._secret_supplier = secret_supplier

    def filter(self, record: logging.LogRecord) -> bool:
        secrets = self._secret_supplier() if self._secret_supplier else []
        if isinstance(record.msg, str):
            record.msg = redact_text(record.msg, secrets)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    redact_text(a, secrets) if isinstance(a, str) else a for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: redact_text(v, secrets) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        return True


def setup_logging(
    logs_dir: Path,
    level: str = "INFO",
    secret_supplier: Callable[[], list[str]] | None = None,
) -> logging.Logger:
    logs_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("john_wick")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.propagate = False

    if logger.handlers:
        logger.handlers.clear()

    fmt = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    redactor = SecretRedactingFilter(secret_supplier=secret_supplier)

    file_handler = RotatingFileHandler(
        logs_dir / "john_wick.log",
        maxBytes=2 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(fmt)
    file_handler.addFilter(redactor)
    logger.addHandler(file_handler)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(fmt)
    stream_handler.addFilter(redactor)
    logger.addHandler(stream_handler)

    return logger
