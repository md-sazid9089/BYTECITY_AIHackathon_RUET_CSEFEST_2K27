"""Generic aggregator for the 49 historical features.

A FeatureSpec is a pure data description of one feature; `run()` applies it
to a FactContext. No I/O, no state. Time windows and strict-typed key
matching follow the Night Watch rule-language semantics exactly.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Iterable

from app.contracts import FactContext

# --- OUT type set reused across many features ---
OUT_TYPES: frozenset[str] = frozenset({"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"})


# ---------- dotted-path lookup ----------
def get_path(obj: Any, path: str) -> Any:
    """Resolve a dotted path on a JSON-like dict. Missing or JSON-null => None.
    Empty string "" is a present value and is returned as-is."""
    cur: Any = obj
    for part in path.split("."):
        if not isinstance(cur, dict):
            return None
        if part not in cur:
            return None
        cur = cur[part]
    return cur


# ---------- timestamp parsing ----------
def parse_ts(ts: str) -> datetime:
    """Parse 'YYYY-MM-DDTHH:MM:SS+06:00'. Python 3.11+ fromisoformat handles it."""
    return datetime.fromisoformat(ts)


def ts_seconds(ts: str) -> int:
    """Timestamp in whole seconds since epoch (tz-aware)."""
    return int(parse_ts(ts).timestamp())


# ---------- strict typed equality (True != 1) ----------
def strict_eq(a: Any, b: Any) -> bool:
    if type(a) is not type(b):
        return False
    return a == b


# ---------- amount helpers (strict int, not bool) ----------
def _int_amount(e: dict[str, Any]) -> int | None:
    amt = e.get("amount")
    if isinstance(amt, bool):
        return None
    if isinstance(amt, int):
        return amt
    return None


# ---------- Feature specification ----------
@dataclass(frozen=True)
class FeatureSpec:
    agg: str                            # count | sum | max | distinct | latest | mins_since
    types: frozenset[str]               # event.type values that may qualify
    key: str                            # dotted path on both current and past events
    window_min: int | None              # None => whole night (no time filter)
    include_current: bool = False       # INC flag
    field: str | None = None            # for distinct/latest: field whose value is taken
    filter: Callable[[dict[str, Any]], bool] | None = None   # per-event predicate


# ---------- Aggregator ----------
def run(spec: FeatureSpec, ctx: FactContext) -> int | bool | str | None:
    cur = ctx.event
    cur_key = get_path(cur, spec.key)
    # Missing current key => feature result is None (per spec).
    if cur_key is None:
        return None

    cur_type = cur.get("type")
    cur_ts_sec = ts_seconds(cur["ts"]) if "ts" in cur else None

    cutoff: int | None = None
    if spec.window_min is not None and cur_ts_sec is not None:
        cutoff = cur_ts_sec - spec.window_min * 60

    # Collect qualifying past events in history order.
    qualifying: list[dict[str, Any]] = []
    for past in ctx.history:
        if past.get("type") not in spec.types:
            continue
        past_key = get_path(past, spec.key)
        if past_key is None:
            continue
        if not strict_eq(past_key, cur_key):
            continue
        if cutoff is not None:
            past_ts = past.get("ts")
            if not isinstance(past_ts, str):
                continue
            pts = ts_seconds(past_ts)
            if pts < cutoff or pts > cur_ts_sec:
                continue
        if spec.filter is not None and not spec.filter(past):
            continue
        qualifying.append(past)

    # INC: append current if it independently qualifies.
    include_current_now = False
    if spec.include_current and cur_type in spec.types:
        if spec.filter is None or spec.filter(cur):
            include_current_now = True

    agg = spec.agg
    if agg == "count":
        return len(qualifying) + (1 if include_current_now else 0)

    if agg == "sum":
        total = 0
        for e in qualifying:
            amt = _int_amount(e)
            if amt is not None:
                total += amt
        if include_current_now:
            amt = _int_amount(cur)
            if amt is not None:
                total += amt
        return total

    if agg == "max":
        best: int | None = None
        for e in qualifying:
            amt = _int_amount(e)
            if amt is None:
                continue
            if best is None or amt > best:
                best = amt
        if include_current_now:
            amt = _int_amount(cur)
            if amt is not None and (best is None or amt > best):
                best = amt
        return best

    if agg == "distinct":
        assert spec.field is not None, "distinct requires 'field'"
        seen: set[tuple[type, Any]] = set()
        src: Iterable[dict[str, Any]] = qualifying
        if include_current_now:
            src = list(qualifying) + [cur]
        for e in src:
            val = get_path(e, spec.field)
            if val is None:
                continue
            seen.add((type(val), val))
        return len(seen)

    if agg == "latest":
        assert spec.field is not None, "latest requires 'field'"
        # Latest qualifying by history order (current never participates;
        # no 'latest' feature is INC in the registry).
        if not qualifying:
            return None
        last = qualifying[-1]
        if spec.field not in last:
            return None
        v = last[spec.field]
        # JSON null => None; "" is present.
        return v if v is not None else None

    if agg == "mins_since":
        if not qualifying:
            return None
        last = qualifying[-1]
        pts = ts_seconds(last["ts"])
        return (cur_ts_sec - pts) // 60

    raise ValueError(f"unknown aggregator: {agg}")
