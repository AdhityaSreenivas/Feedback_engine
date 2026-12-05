"""Structured logging and reproducibility utilities."""

from __future__ import annotations

import logging
import random
import numpy as np


def get_logger(name: str, level: int = logging.INFO) -> logging.Logger:
    """Create or return a consistently formatted logger."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    logger.setLevel(level)
    return logger


def set_global_seed(seed: int) -> None:
    """Fix Python and NumPy RNG seeds for deterministic reproducibility."""
    random.seed(seed)
    np.random.seed(seed)
