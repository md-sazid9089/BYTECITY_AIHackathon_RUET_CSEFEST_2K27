"""Generic aggregator for the 49 historical features.

A FeatureSpec is a pure data description of one feature; `run()` applies
it to a FactContext. No I/O. Timestamps follow Night Watch semantics
(inclusive windows at exact seconds, strict-typed key equality).

Performance: the first call for a given history tuple builds a bucket
index (events grouped by type, each with its `ts` parsed once). Later
calls on the same tuple reuse it, amortizing timestamp parsing across
all 49 feature calls per event.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable

from app.contracts import FactContext

OUT_TYPES: frozenset[str] = frozenset({"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"})


# ---------- dotted-path lookup ----------
def get_path(obj: Any, path: str) -> Any:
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
    return datetime.fromisoformat(ts)


def ts_seconds(ts: str) -> int:
    return int(datetime.fromisoformat(ts).timestamp())


# ---------- strict typed equality (True != 1) ----------
def strict_eq(a: Any, b: Any) -> bool:
    return type(a) is type(b) and a == b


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
    agg: str
    types: frozenset[str]
    key: str
    window_min: int | None
    include_current: bool = False
    field: str | None = None
    filter: Callable[[dict[str, Any]], bool] | None = None


# ---------- History index cache (LRU with mandatory identity verification) ----------
# Cache design:
#
#   key   = id(history)                       -- fast integer lookup
#   value = (history_ref, HistoryIndex)       -- strong ref to the tuple +
#                                                 its bucketed/pre-parsed form
#
# Why identity verification is required:
#   id(x) is unique only among LIVE objects. When an entry is evicted by the
#   LRU, the history tuple's id can later be reused by a completely different
#   tuple. The cache therefore stores the tuple itself and checks
#   `entry[0] is history` before every read. A mismatch forces a fresh build,
#   so a wrong index can never be returned.
#
# Thread-safety:
#   A module-level Lock guards the cache structure. Index BUILDS happen
#   outside the lock to avoid serializing independent requests; the lock
#   only brackets reads and the single insertion of a new entry.
HistoryIndex = dict[str, list[tuple[int, dict[str, Any]]]]

import threading  # noqa: E402

_INDEX_CACHE: "OrderedDict[int, tuple[tuple, HistoryIndex]]" = OrderedDict()
_CACHE_LOCK = threading.Lock()
_MAX_CACHE = 64


def _build_index(history: tuple[dict[str, Any], ...]) -> HistoryIndex:
    buckets: HistoryIndex = {}
    for e in history:
        t = e.get("type")
        ts_str = e.get("ts")
        if not isinstance(t, str) or not isinstance(ts_str, str):
            continue
        try:
            sec = int(datetime.fromisoformat(ts_str).timestamp())
        except ValueError:
            continue
        lst = buckets.get(t)
        if lst is None:
            lst = []
            buckets[t] = lst
        lst.append((sec, e))
    return buckets


def _get_index(history: tuple[dict[str, Any], ...]) -> HistoryIndex:
    """Return the per-history index. Never returns a stale/wrong index:
    an entry is reused only if its stored reference IS the same tuple."""
    if not history:
        return {}
    hid = id(history)

    # Fast path: lookup + identity check under the lock.
    with _CACHE_LOCK:
        entry = _INDEX_CACHE.get(hid)
        if entry is not None and entry[0] is history:
            _INDEX_CACHE.move_to_end(hid)
            return entry[1]

    # Miss: build outside the lock to let independent builds run in parallel.
    idx = _build_index(history)

    # Install the entry; re-check in case another thread beat us for the
    # exact same tuple. Correctness does NOT depend on winning this race —
    # the identity check on entry[0] guarantees whatever ends up stored is
    # bound to `history`.
    with _CACHE_LOCK:
        existing = _INDEX_CACHE.get(hid)
        if existing is not None and existing[0] is history:
            _INDEX_CACHE.move_to_end(hid)
            return existing[1]
        _INDEX_CACHE[hid] = (history, idx)
        _INDEX_CACHE.move_to_end(hid)
        while len(_INDEX_CACHE) > _MAX_CACHE:
            _INDEX_CACHE.popitem(last=False)
    return idx


def _clear_index_cache() -> None:
    """Test hook."""
    with _CACHE_LOCK:
        _INDEX_CACHE.clear()


# ---------- Aggregator ----------
def run(spec: FeatureSpec, ctx: FactContext) -> int | bool | str | None:
    cur = ctx.event
    cur_key = get_path(cur, spec.key)
    if cur_key is None:
        return None

    cur_type = cur.get("type")
    cur_ts_str = cur.get("ts")
    cur_ts_sec: int | None
    if isinstance(cur_ts_str, str):
        try:
            cur_ts_sec = int(datetime.fromisoformat(cur_ts_str).timestamp())
        except ValueError:
            cur_ts_sec = None
    else:
        cur_ts_sec = None

    cutoff: int | None = None
    if spec.window_min is not None and cur_ts_sec is not None:
        cutoff = cur_ts_sec - spec.window_min * 60

    idx = _get_index(ctx.history)

    # Gather qualifying past events as (ts_sec, event) pairs, only visiting
    # buckets whose type matches the spec. Strict typed key equality + window
    # + per-spec filter.
    cur_key_type = type(cur_key)
    qualifying: list[tuple[int, dict[str, Any]]] = []
    for t in spec.types:
        bucket = idx.get(t)
        if not bucket:
            continue
        for pts, past in bucket:
            if cutoff is not None:
                if pts < cutoff or pts > cur_ts_sec:  # type: ignore[operator]
                    continue
            past_key = get_path(past, spec.key)
            if past_key is None:
                continue
            if type(past_key) is not cur_key_type or past_key != cur_key:
                continue
            if spec.filter is not None and not spec.filter(past):
                continue
            qualifying.append((pts, past))

    include_current_now = (
        spec.include_current
        and cur_type in spec.types
        and (spec.filter is None or spec.filter(cur))
    )

    agg = spec.agg
    if agg == "count":
        return len(qualifying) + (1 if include_current_now else 0)

    if agg == "sum":
        total = 0
        for _, e in qualifying:
            a = _int_amount(e)
            if a is not None:
                total += a
        if include_current_now:
            a = _int_amount(cur)
            if a is not None:
                total += a
        return total

    if agg == "max":
        best: int | None = None
        for _, e in qualifying:
            a = _int_amount(e)
            if a is None:
                continue
            if best is None or a > best:
                best = a
        if include_current_now:
            a = _int_amount(cur)
            if a is not None and (best is None or a > best):
                best = a
        return best

    if agg == "distinct":
        assert spec.field is not None, "distinct requires 'field'"
        seen: set[tuple[type, Any]] = set()
        for _, e in qualifying:
            v = get_path(e, spec.field)
            if v is not None:
                seen.add((type(v), v))
        if include_current_now:
            v = get_path(cur, spec.field)
            if v is not None:
                seen.add((type(v), v))
        return len(seen)

    if agg == "latest":
        assert spec.field is not None, "latest requires 'field'"
        if not qualifying:
            return None
        # Latest by ts; ties fall to the later position in iteration (seq order
        # within a single type's bucket is history order, which matches ts
        # order in valid streams).
        latest_pts, latest_event = qualifying[0]
        for pts, e in qualifying[1:]:
            if pts >= latest_pts:
                latest_pts, latest_event = pts, e
        if spec.field not in latest_event:
            return None
        v = latest_event[spec.field]
        return v if v is not None else None

    if agg == "mins_since":
        if not qualifying:
            return None
        latest_pts = qualifying[0][0]
        for pts, _ in qualifying[1:]:
            if pts > latest_pts:
                latest_pts = pts
        return (cur_ts_sec - latest_pts) // 60  # type: ignore[operator]

    raise ValueError(f"unknown aggregator: {agg}")
