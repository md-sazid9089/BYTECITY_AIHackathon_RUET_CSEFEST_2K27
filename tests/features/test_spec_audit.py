"""Regression lock: our registry must match the Rule-Language PDF Section 2.

Uses the hand-transcribed SPEC from scripts/audit_registry.py so that any
drift in app/features/registry.py (wrong window, missing INC flag, swapped
key, extra/missing name) will fail this test.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from scripts.audit_registry import PDF_BUILTINS, PDF_EVENT_PATHS, SPEC  # noqa: E402

from app.features.registry import BUILTIN_NAMES, EVENT_PATHS_SET, REGISTRY


def test_registry_has_exact_pdf_feature_names() -> None:
    assert set(REGISTRY.keys()) == set(SPEC.keys())
    assert len(REGISTRY) == 49


def test_builtin_names_exactly_match_pdf() -> None:
    assert BUILTIN_NAMES == PDF_BUILTINS
    assert len(BUILTIN_NAMES) == 8


def test_event_paths_exactly_match_pdf() -> None:
    assert EVENT_PATHS_SET == set(PDF_EVENT_PATHS)
    assert len(PDF_EVENT_PATHS) == 36


@pytest.mark.parametrize("name", list(SPEC.keys()))
def test_feature_row_matches_pdf(name: str) -> None:
    expected = SPEC[name]
    spec = REGISTRY[name]
    assert spec.agg == expected["agg"], f"{name} agg"
    assert spec.types == expected["types"], f"{name} types"
    assert spec.key == expected["key"], f"{name} key"
    assert spec.window_min == expected["window_min"], f"{name} window_min"
    assert spec.field == expected["field"], f"{name} field"
    assert spec.include_current == expected["include_current"], f"{name} include_current"


# ---- behavioral empty-default check: proves "0 vs None" per PDF ----
from app.contracts import FactContext
from app.features import resolve_fact


def _empty_ctx() -> FactContext:
    # Current event is ANALYST_VERDICT, a type NO feature consumes, so even
    # INC features don't pick up the current. We still provide every common
    # key so "missing current key" is never the reason for a None result.
    cur = {
        "type": "ANALYST_VERDICT",
        "ts": "2026-12-10T22:30:00+06:00",
        "ref_seq": 1,
        "verdict": "LEGIT",
        # Extra keys so each feature's cur_key resolves to a real value:
        "account_id": "A",
        "customer": {"id": "C", "home_geo": "Dhaka", "avg_monthly_out": 1},
        "device_id": "D",
        "card_id": "K",
        "counterparty": {"account_id": "P", "bank": "B", "name": "N", "first_seen": None},
    }
    return FactContext(cur, (), None, frozenset())


@pytest.mark.parametrize("name,expected_default", [(n, s["empty_default"]) for n, s in SPEC.items()])
def test_empty_default_matches_pdf(name: str, expected_default) -> None:
    v = resolve_fact(name, _empty_ctx())
    assert v == expected_default, f"{name} empty default: expected {expected_default}, got {v!r}"
