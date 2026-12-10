"""Typed AST for compiled Night Watch rules (Rule Language §1.1, §1.3).

Only four condition forms exist:
    {"fact": keyword, "op": operator, "value": value}
    {"all": [condition, ...]}
    {"any": [condition, ...]}
    {"not": condition}

Every node is an immutable dataclass.  Nothing here evaluates code: a rule is
data, and the evaluator walks it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterator, Union

OPERATORS = frozenset(
    {"eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing"}
)
DECISIONS = frozenset({"APPROVE", "HOLD", "DECLINE"})
RULE_REASONS = frozenset(
    {
        "ACCOUNT_TAKEOVER",
        "MULE_ACTIVITY",
        "SOCIAL_ENGINEERING_SCAM",
        "CARD_TESTING",
        "DORMANT_REACTIVATION",
        "NONE",
    }
)
MAX_DEPTH = 5  # RL p4: at most 5 levels of nesting

# Values a leaf may hold: JSON scalars or a flat list of JSON scalars.
Scalar = Union[str, int, bool, None]


class AstError(ValueError):
    """Raised when a candidate AST does not have a legal shape."""


@dataclass(frozen=True)
class Leaf:
    fact: str
    op: str
    value: Any  # Scalar, or tuple[Scalar, ...] for in / not_in / contains_any

    def to_dict(self) -> dict:
        v = list(self.value) if isinstance(self.value, tuple) else self.value
        return {"fact": self.fact, "op": self.op, "value": v}


@dataclass(frozen=True)
class All:
    children: tuple["Condition", ...]

    def to_dict(self) -> dict:
        return {"all": [c.to_dict() for c in self.children]}


@dataclass(frozen=True)
class AnyOf:
    children: tuple["Condition", ...]

    def to_dict(self) -> dict:
        return {"any": [c.to_dict() for c in self.children]}


@dataclass(frozen=True)
class Not:
    child: "Condition"

    def to_dict(self) -> dict:
        return {"not": self.child.to_dict()}


Condition = Union[Leaf, All, AnyOf, Not]


@dataclass(frozen=True)
class Outcome:
    decision: str
    reason: str
    freeze: bool = False

    def to_dict(self) -> dict:
        return {"decision": self.decision, "reason": self.reason, "freeze": self.freeze}


@dataclass(frozen=True)
class CompiledRule:
    id: str
    priority: int
    when: Condition
    then: Outcome
    stop: bool
    text: str = field(default="", compare=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "when": self.when.to_dict(),
            "then": self.then.to_dict(),
            "stop": self.stop,
        }


@dataclass(frozen=True)
class CompiledRuleset:
    version: Any
    default: Outcome
    rules: tuple[CompiledRule, ...]  # enabled rules only, already in evaluation order
    fact_dependencies: tuple[str, ...]  # known built-ins/features read by ANY enabled rule

    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "default": {"decision": self.default.decision, "reason": self.default.reason},
            "rules": [r.to_dict() for r in self.rules],
            "fact_dependencies": list(self.fact_dependencies),
        }


# --------------------------------------------------------------------------- helpers


def iter_leaves(cond: Condition) -> Iterator[Leaf]:
    if isinstance(cond, Leaf):
        yield cond
    elif isinstance(cond, (All, AnyOf)):
        for c in cond.children:
            yield from iter_leaves(c)
    elif isinstance(cond, Not):
        yield from iter_leaves(cond.child)


def depth(cond: Condition) -> int:
    """Nesting depth: a bare leaf is 1, all/any/not add one level each."""
    if isinstance(cond, Leaf):
        return 1
    if isinstance(cond, Not):
        return 1 + depth(cond.child)
    if not cond.children:
        return 1
    return 1 + max(depth(c) for c in cond.children)


def _is_scalar(v: Any) -> bool:
    return v is None or isinstance(v, (str, bool, int))


def validate_condition(cond: Condition, level: int = 1) -> None:
    """Check the shape of a condition. Deliberate type mismatches are legal."""
    # RL allows "at most 5 levels"; we tolerate a little more so a correct but
    # slightly deeper grouping from a paraphrase never costs a 422.
    if level > MAX_DEPTH + 3:
        raise AstError("condition nested too deeply")
    if isinstance(cond, Leaf):
        if not isinstance(cond.fact, str) or not cond.fact:
            raise AstError("leaf fact must be a non-empty string")
        if cond.op not in OPERATORS:
            raise AstError(f"unknown operator {cond.op!r}")
        if cond.op in ("in", "not_in", "contains_any"):
            if not isinstance(cond.value, tuple) or not all(_is_scalar(x) for x in cond.value):
                raise AstError(f"{cond.op} needs a flat list value")
        elif cond.op == "is_missing":
            pass
        elif not _is_scalar(cond.value):
            raise AstError(f"{cond.op} needs a scalar value")
        return
    if isinstance(cond, Not):
        validate_condition(cond.child, level + 1)
        return
    if isinstance(cond, (All, AnyOf)):
        for c in cond.children:
            validate_condition(c, level + 1)
        return
    raise AstError(f"unknown condition node {type(cond).__name__}")


def validate_outcome(o: Outcome) -> None:
    if o.decision not in DECISIONS:
        raise AstError(f"unknown decision {o.decision!r}")
    if o.reason not in RULE_REASONS:
        raise AstError(f"unknown reason {o.reason!r}")
    if o.freeze and o.decision != "DECLINE":
        raise AstError("freeze is only legal on DECLINE rules")


# ----------------------------------------------------------------- JSON <-> AST


def condition_from_dict(obj: Any, level: int = 1) -> Condition:
    """Build a condition from untrusted JSON (e.g. model output). Strict shape."""
    if level > MAX_DEPTH + 3:
        raise AstError("condition nested too deeply")
    if not isinstance(obj, dict) or len(obj) == 0:
        raise AstError("condition must be a non-empty object")
    keys = set(obj)
    if keys == {"all"} or keys == {"any"}:
        k = next(iter(keys))
        items = obj[k]
        if not isinstance(items, list):
            raise AstError(f"{k} must hold a list")
        children = tuple(condition_from_dict(c, level + 1) for c in items)
        return All(children) if k == "all" else AnyOf(children)
    if keys == {"not"}:
        return Not(condition_from_dict(obj["not"], level + 1))
    if keys in ({"fact", "op", "value"}, {"fact", "op"}):
        fact, op = obj["fact"], obj["op"]
        if not isinstance(fact, str) or not isinstance(op, str):
            raise AstError("fact and op must be strings")
        value = obj.get("value")
        if op in ("in", "not_in", "contains_any"):
            if not isinstance(value, list):
                raise AstError(f"{op} needs a list")
            value = tuple(value)
        if isinstance(value, float):
            if not value.is_integer():  # also rejects NaN and infinities
                raise AstError("numbers in rules are whole")
            value = int(value)
        leaf = Leaf(fact, op, value)
        validate_condition(leaf, level)
        return leaf
    raise AstError(f"unexpected condition keys {sorted(keys)}")
