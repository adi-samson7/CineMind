"""Logging setup with redaction of credentials that could appear in URLs."""

from __future__ import annotations

import logging
import re

_SECRET_PATTERN = re.compile(r"((?:api_key|apikey|token|access_token|password)=)[^&\s\"']+", re.I)
_BEARER_PATTERN = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+")


def redact(text: str) -> str:
    return _BEARER_PATTERN.sub(r"\1***", _SECRET_PATTERN.sub(r"\1***", text))


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        cleaned = redact(message)
        if cleaned != message:
            record.msg, record.args = cleaned, ()
        return True


def configure_logging(level: int = logging.INFO) -> None:
    root = logging.getLogger()
    if not any(getattr(h, "_cinemind", False) for h in root.handlers):
        handler = logging.StreamHandler()
        handler._cinemind = True  # type: ignore[attr-defined]
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%H:%M:%S")
        )
        handler.addFilter(RedactingFilter())
        root.addHandler(handler)
    root.setLevel(level)
    # httpx logs full URLs (including query-string keys) at INFO.
    for noisy in ("httpx", "httpx2", "httpcore", "httpcore2", "huggingface_hub"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    # Checkpoint "unexpected key" reports are expected for classification heads.
    logging.getLogger("transformers").setLevel(logging.ERROR)
