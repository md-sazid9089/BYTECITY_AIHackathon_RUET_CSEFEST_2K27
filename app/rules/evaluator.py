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


# ------------------------------------------------------------------ evaluation


class _MemoResolver:
    """Resolve each keyword at most once per event; unknown names are missing."""

    def __init__(self, resolve_fact: FactResolver):
        self._resolve = resolve_fact
        self._cache: dict[str, Any] = {}

    def __call__(self, name: str) -> Any:
        if name in self._cache:
            return self._cache[name]
        if name.startswith(UNKNOWN_PREFIX) or not is_known_fact(name):
            value = None  # RL §1.4: anything the table does not define is missing
        else:
            try:
                value = self._resolve(name)
            except Exception:
                # A resolver failure must not crash a money event; it reads as
                # missing.  (T3 resolver is pure and should never raise.)
                value = None
        self._cache[name] = value
        return value


def eval_condition(cond: Condition, facts: Callable[[str], Any]) -> bool:
    if isinstance(cond, Leaf):
        return apply_operator(cond.op, facts(cond.fact), cond.value)
    if isinstance(cond, All):
        return all(eval_condition(c, facts) for c in cond.children)  # empty all -> True
    if isinstance(cond, AnyOf):
        return any(eval_condition(c, facts) for c in cond.children)  # empty any -> False
    if isinstance(cond, Not):
        return not eval_condition(cond.child, facts)
    return False


def evaluate_rules(compiled_ruleset: CompiledRuleset, resolve_fact: FactResolver) -> RuleResult:
    facts = _MemoResolver(resolve_fact)
    matched: list[CompiledRule] = []
    for rule in compiled_ruleset.rules:  # already enabled-only, sorted (priority, id)
        if eval_condition(rule.when, facts):
            matched.append(rule)
            if rule.stop:
                break
    decision, reasons, freeze = aggregate_matches(matched, compiled_ruleset.default)
    # Echo every known built-in/feature read by ANY enabled rule, including
    # rules after a stop and short-circuited branches (PS §8.2).
    echoed = {name: facts(name) for name in compiled_ruleset.fact_dependencies}
    return RuleResult(
        decision=decision,
        reason_codes=reasons,
        matched_rules=[r.id for r in matched],
        freeze_requested=freeze,
        facts=echoed,
    )


def collect_fact_dependencies(rules: Iterable[CompiledRule]) -> tuple[str, ...]:
    """Ordered unique echoable keywords referenced by the given rules."""
    from .ast import iter_leaves

    seen: list[str] = []
    for r in rules:
        for leaf in iter_leaves(r.when):
            if is_echoable(leaf.fact) and leaf.fact not in seen:
                seen.append(leaf.fact)
    return tuple(seen)


# ------------------------------------------------------------------ explanation


def _fmt(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return '"' + v.replace('"', '\\"') + '"'
    return str(v)


def explain(result: RuleResult, final_decision: str | None = None, final_reasons: list[str] | None = None) -> str:
    """Deterministic human-readable explanation of a rule-engine result.

    T1 may pass the final decision/reasons when the pipeline changed them
    (e.g. HOLD_CAPACITY_EXCEEDED).  Not scored, but must be faithful.
    """
    decision = final_decision or result.decision
    reasons = final_reasons or result.reason_codes
    if result.matched_rules:
        head = f"{decision} by {', '.join(result.matched_rules)} ({', '.join(reasons)})"
    else:
        head = f"{decision} by default ({', '.join(reasons)}); no rule matched"
    if final_decision and final_decision != result.decision:
        head += f"; rules said {result.decision}"
    if result.facts:
        head += "; facts: " + ", ".join(f"{k}={_fmt(v)}" for k, v in result.facts.items())
    return head + "."
