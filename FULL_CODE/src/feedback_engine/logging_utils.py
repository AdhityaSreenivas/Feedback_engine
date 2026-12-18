"""Structured logging, PII redaction filter, and reproducibility utilities."""

from __future__ import annotations

import logging
import random

import numpy as np

from feedback_engine.security import mask_pii_for_display


class _PIIRedactingFilter(logging.Filter):
    """Mask email, phone, and long numeric identifier patterns in emitted log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            redacted = mask_pii_for_display(rendered)
            if redacted != rendered:
                record.msg = redacted
                record.args = ()
        except Exception:
            pass
        return True


_REDACT_FILTER = _PIIRedactingFilter()


def get_logger(name: str, level: int = logging.INFO) -> logging.Logger:
    """Create or return a consistently formatted logger with automatic PII redaction."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    if _REDACT_FILTER not in logger.filters:
        logger.addFilter(_REDACT_FILTER)
    logger.setLevel(level)
    return logger


def set_global_seed(seed: int) -> None:
    """Fix Python and NumPy RNG seeds for deterministic reproducibility."""
    random.seed(seed)
    np.random.seed(seed)
