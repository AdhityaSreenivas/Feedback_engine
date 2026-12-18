"""Custom Dataset Lab settings (``FULL_CODE/configs/r5/lab.json`` over these defaults)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

from ..settings import CONFIG_DIR, load_settings

LAB_CONFIG_PATH = CONFIG_DIR / "lab.json"


@dataclass(frozen=True)
class LabConfig:
    """Upload limits and evaluation settings for custom datasets."""

    max_file_mb: float = 50.0  # largest single CSV accepted
    max_zip_mb: float = 50.0  # largest ZIP accepted (compressed)
    max_unzipped_mb: float = 250.0  # total size the ZIP may expand to (zip-bomb guard)
    max_zip_members: int = 20
    max_compression_ratio: float = 100.0  # per member: uncompressed / compressed
    test_week_share: float = 0.2  # share of labelled weeks held out (the latest ones) in train-and-evaluate
    min_test_weeks: int = 1
    min_train_labels: int = 50
    rare_class_min: int = 5  # fewer training examples than this -> class-coverage warning
    short_text_chars: int = 5

    def to_dict(self) -> dict:
        return asdict(self)


def lab_settings(path: str | Path = LAB_CONFIG_PATH) -> LabConfig:
    """The lab configuration in force."""
    return load_settings(LabConfig, path)
