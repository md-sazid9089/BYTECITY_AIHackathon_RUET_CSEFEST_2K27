"""Leaf operators (Rule Language §1.4).

Every function returns a plain bool and never raises.  For every operator
except ``is_missing``, a missing/null fact or a fact/value of a type the
operator does not accept makes the leaf false -- including ``neq`` and
``not_in``.  Booleans are not numbers: ``True`` never equals ``1``.
"""
from __future__ import annotations

import unicodedata
from typing import Any, Callable

MISSING = None  # facts resolve to None when missing or null


def _json_kind(v: Any) -> str | None:
    """JSON type of a scalar, keeping bool and int apart."""
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, int):
        return "number"
    if isinstance(v, float):
        # Facts and rule numbers are whole; a float only appears if a caller
        # passed one.  Treat integral floats as numbers, others as numbers too
        # (comparison stays exact via Python semantics).
        return "number"
    if isinstance(v, str):
        return "string"
    return None  # lists, dicts, anything else: never comparable


def strict_equal(a: Any, b: Any) -> bool:
    ka, kb = _json_kind(a), _json_kind(b)
    if ka is None or kb is None or ka != kb or ka == "null":
        return False
    return a == b


def _is_number(v: Any) -> bool:
    return _json_kind(v) == "number"


def _norm(s: str) -> str:
    # Spec: Unicode NFC normalisation then lower-casing of both sides.
    # Deliberately not casefold() and no trimming.
    return unicodedata.normalize("NFC", s).lower()


def op_eq(fact: Any, value: Any) -> bool:
    return strict_equal(fact, value)


def op_neq(fact: Any, value: Any) -> bool:
    kf, kv = _json_kind(fact), _json_kind(value)
    if kf in (None, "null") or kv in (None, "null") or kf != kv:
        return False
    return fact != value


def _numeric(cmp: Callable[[Any, Any], bool]) -> Callable[[Any, Any], bool]:
    def run(fact: Any, value: Any) -> bool:
        if not _is_number(fact) or not _is_number(value):
            return False
        return cmp(fact, value)

    return run


op_gt = _numeric(lambda a, b: a > b)
op_gte = _numeric(lambda a, b: a >= b)
op_lt = _numeric(lambda a, b: a < b)
op_lte = _numeric(lambda a, b: a <= b)


def _as_list(value: Any) -> tuple | None:
    if isinstance(value, (list, tuple)):
        return tuple(value)
    return None


def op_in(fact: Any, value: Any) -> bool:
    items = _as_list(value)
    if items is None or _json_kind(fact) in (None, "null"):
        return False
    return any(strict_equal(fact, x) for x in items)


def op_not_in(fact: Any, value: Any) -> bool:
    items = _as_list(value)
    if items is None or _json_kind(fact) in (None, "null"):
        return False
    return not any(strict_equal(fact, x) for x in items)


def op_contains_any(fact: Any, value: Any) -> bool:
    items = _as_list(value)
    if items is None or not isinstance(fact, str):
        return False
    hay = _norm(fact)
    for needle in items:
        if isinstance(needle, str) and _norm(needle) in hay:
            return True  # "" is a substring of every present string
    return False


def op_is_missing(fact: Any, value: Any = None) -> bool:
    return fact is None


OPERATOR_FUNCS: dict[str, Callable[[Any, Any], bool]] = {
    "eq": op_eq,
    "neq": op_neq,
    "gt": op_gt,
    "gte": op_gte,
    "lt": op_lt,
    "lte": op_lte,
    "in": op_in,
    "not_in": op_not_in,
    "contains_any": op_contains_any,
    "is_missing": op_is_missing,
}


def apply_operator(op: str, fact: Any, value: Any) -> bool:
    fn = OPERATOR_FUNCS.get(op)
    if fn is None:
        return False
    try:
        return bool(fn(fact, value))
    except Exception:  # pragma: no cover - defensive: a leaf never raises
        return False
