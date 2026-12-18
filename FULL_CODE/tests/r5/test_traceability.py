"""Requirement traceability: the table points at files that exist and the generated document is current."""

from __future__ import annotations

from feedback_engine.r5.product.requirements import REQUIREMENTS

from .conftest import FULL_CODE_ROOT


def test_requirement_table_points_at_real_files():
    root = FULL_CODE_ROOT
    for r in REQUIREMENTS:
        for path in (*r.modules, *r.tests):
            assert (root / path).exists() or (root.parent / path).exists(), f"{r.key}: {path}"


def test_traceability_doc_is_generated_from_the_requirement_table():
    import importlib.util

    spec = importlib.util.spec_from_file_location("mt", FULL_CODE_ROOT / "scripts" / "r5" / "make_traceability.py")
    mt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mt)
    assert (FULL_CODE_ROOT / "docs" / "r5" / "REQUIREMENT_TRACEABILITY.md").read_text(encoding="utf-8") == mt.render()
