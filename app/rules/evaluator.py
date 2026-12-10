"""Deterministic rule evaluation (Rule Language §1.2-1.4, PS §8.2, §10.2 step 4).

Pure: reads facts only through the ``resolve_fact(keyword)`` callback and
never touches ledger, history or session state.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable

from .ast import All, AnyOf, CompiledRule, CompiledRuleset, Condition, Leaf, Not, Outcome
from .operators import apply_operator
from .semantics import UNKNOWN_PREFIX, is_echoable, is_known_fact

try:  # Shared contract owned by T1; fall back to an identical local shape.
    from app.contracts import RuleResult  # type: ignore
except Exception:  # pragma: no cover - only until app/contracts.py is merged

    @dataclass
    class RuleResult:  # type: ignore[no-redef]
        decision: str
        reason_codes: list[str]
        matched_rules: list[str]
        freeze_requested: bool
        facts: dict[str, Any]


FactResolver = Callable[[str], Any]

# ------------------------------------------------------------------ aggregation
# PROVISIONAL POLICY (handoff §12): the supplied documents do not say how the
# outcomes of several matching rules combine.  Everything about it lives here.
DECISION_SEVERITY = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}


def aggregate_matches(matched: list[CompiledRule], default: Outcome) -> tuple[str, list[str], bool]:
    """Return (decision, reason_codes, freeze_requested) for the matched rules.

    * no match            -> default decision, [default reason]
    * decision            -> most severe matched decision (DECLINE > HOLD > APPROVE)
    * reason_codes        -> matched rules' reasons in evaluation order, first
                             occurrence only, NONE dropped; ["NONE"] if empty
    * freeze_requested    -> any matched DECLINE rule says freeze
    """
    if not matched:
        return default.decision, [default.reason], False
    decision = max((r.then.decision for r in matched), key=DECISION_SEVERITY.__getitem__)
    reasons: list[str] = []
    for r in matched:
        if r.then.reason != "NONE" and r.then.reason not in reasons:
            reasons.append(r.then.reason)
    if not reasons:
        reasons = ["NONE"]
    freeze = any(r.then.decision == "DECLINE" and r.then.freeze for r in matched)
    return decision, reasons, freeze


