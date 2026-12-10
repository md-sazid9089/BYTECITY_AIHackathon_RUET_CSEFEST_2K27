"""Verify the per-history LRU index never cross-contaminates between
sessions/histories, even when:

  (a) different history tuples happen to share id() after GC,
  (b) many threads interleave resolve_fact() calls on different histories,
  (c) asyncio tasks alternate between two histories of identical shape.

A wrong index can never be returned: the cache stores the tuple itself
and must identity-match on every read.
"""
from __future__ import annotations

import asyncio
import gc
import random
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from app.contracts import FactContext
from app.features import resolve_fact
from app.features.aggregations import _clear_index_cache, _INDEX_CACHE

DHAKA = timezone(timedelta(hours=6))


def _ts(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%S") + "+06:00"


def _transfer(ts_str: str, *, account: str, amount: int, payee: str) -> dict[str, Any]:
    return {
        "type": "TRANSFER", "ts": ts_str,
        "account_id": account, "amount": amount, "rail": "NPSB",
        "customer": {"id": "C", "home_geo": "Dhaka", "avg_monthly_out": 30000},
        "device_id": "D",
        "counterparty": {"account_id": payee, "bank": "B", "name": "N", "first_seen": None},
    }


def _login(ts_str: str, *, cust: str, success: bool) -> dict[str, Any]:
    return {
        "type": "LOGIN", "ts": ts_str,
        "customer": {"id": cust, "home_geo": "Dhaka", "avg_monthly_out": 100},
        "device_id": "D", "geo": "Dhaka", "success": success,
    }


# ---- scenario builders: identical shapes (same length, same timestamps) with
#      different contents, so a wrong index would silently return wrong numbers.
def _make_pair(seed: int = 0) -> tuple[tuple, tuple, dict[str, int], dict[str, int]]:
    rng = random.Random(seed)
    t0 = datetime(2026, 12, 10, 22, 30, tzinfo=DHAKA)
    stamps = [t0 + timedelta(minutes=i) for i in range(20)]

    def fail_count(hist: tuple, cust: str, window_min: int, at: datetime) -> int:
        cutoff = at - timedelta(minutes=window_min)
        return sum(
            1
            for e in hist
            if e["type"] == "LOGIN"
            and e["customer"]["id"] == cust
            and e["success"] is False
            and cutoff <= datetime.fromisoformat(e["ts"]) <= at
        )

    def sum_out(hist: tuple, account: str, window_min: int, at: datetime) -> int:
        cutoff = at - timedelta(minutes=window_min)
        total = 0
        for e in hist:
            if e["type"] != "TRANSFER":
                continue
            if e["account_id"] != account:
                continue
            et = datetime.fromisoformat(e["ts"])
            if cutoff <= et <= at:
                total += e["amount"]
        return total

    # Session A: customer C-A, lots of failed logins on account A-A.
    hist_a = tuple(
        _login(_ts(s), cust="C-A", success=(rng.random() < 0.2))
        if i % 2 == 0
        else _transfer(_ts(s), account="A-A", amount=100 + i, payee="P")
        for i, s in enumerate(stamps)
    )
    # Session B: SAME timestamps, SAME length, but a different customer/account
    # and different transfer amounts. If the index got mixed up, our oracle
    # numbers would not match.
    hist_b = tuple(
        _login(_ts(s), cust="C-B", success=(rng.random() < 0.8))
        if i % 2 == 0
        else _transfer(_ts(s), account="A-B", amount=9000 + i, payee="Q")
        for i, s in enumerate(stamps)
    )
    at = stamps[-1] + timedelta(minutes=1)
    ora_a = {
        "f.failed_logins_60m": fail_count(hist_a, "C-A", 60, at),
        "f.out_sum_60m": sum_out(hist_a, "A-A", 60, at),
    }
    ora_b = {
        "f.failed_logins_60m": fail_count(hist_b, "C-B", 60, at),
        "f.out_sum_60m": sum_out(hist_b, "A-B", 60, at),
    }
    assert ora_a != ora_b, "histories must produce different oracle values"
    return hist_a, hist_b, ora_a, ora_b


def _query_ctx(history: tuple, account: str, cust: str) -> FactContext:
    at = datetime.fromisoformat(history[-1]["ts"]) + timedelta(minutes=1)
    cur = _transfer(_ts(at), account=account, amount=1, payee="P")
    cur["customer"]["id"] = cust
    return FactContext(cur, history, None, frozenset())


# ====================================================================
# Sanity: alternating two different histories gives two different results
# ====================================================================
def test_alternating_two_sessions_no_cross_contamination() -> None:
    _clear_index_cache()
    hist_a, hist_b, ora_a, ora_b = _make_pair(seed=1)
    ctx_a = _query_ctx(hist_a, "A-A", "C-A")
    ctx_b = _query_ctx(hist_b, "A-B", "C-B")
    for _ in range(50):
        for name, expected in ora_a.items():
            assert resolve_fact(name, ctx_a) == expected, name
        for name, expected in ora_b.items():
            assert resolve_fact(name, ctx_b) == expected, name


# ====================================================================
# Forced id() reuse: build-release-rebuild many short-lived histories
# ====================================================================
def test_forced_id_reuse_cannot_leak() -> None:
    _clear_index_cache()
    # Build thousands of short-lived histories with completely different
    # contents. Each loop iteration releases the previous tuple so its id
    # becomes free; CPython commonly reuses the same id for the next tuple
    # allocated at the same size. If the cache ever returned the stale
    # entry, the values would mismatch the oracle.
    for seed in range(300):
        hist_a, hist_b, ora_a, ora_b = _make_pair(seed=seed)
        ctx_a = _query_ctx(hist_a, "A-A", "C-A")
        ctx_b = _query_ctx(hist_b, "A-B", "C-B")
        assert resolve_fact("f.failed_logins_60m", ctx_a) == ora_a["f.failed_logins_60m"]
        assert resolve_fact("f.out_sum_60m", ctx_a) == ora_a["f.out_sum_60m"]
        assert resolve_fact("f.failed_logins_60m", ctx_b) == ora_b["f.failed_logins_60m"]
        assert resolve_fact("f.out_sum_60m", ctx_b) == ora_b["f.out_sum_60m"]
        # Encourage gc; histories go out of scope, their ids free up.
        del hist_a, hist_b, ctx_a, ctx_b
        if seed % 50 == 0:
            gc.collect()


# ====================================================================
# Threaded: many workers, many histories, interleaved — no wrong result
# ====================================================================
def _worker(histories, oracles, iterations: int) -> list[str]:
    """Return list of failure descriptions (empty if all correct)."""
    errors: list[str] = []
    rng = random.Random(threading.get_ident())
    for _ in range(iterations):
        i = rng.randrange(len(histories))
        hist = histories[i]
        ora = oracles[i]
        ctx = _query_ctx(hist, f"A-{i}", f"C-{i}")
        for name, expected in ora.items():
            got = resolve_fact(name, ctx)
            if got != expected:
                errors.append(f"hist#{i} {name}: expected {expected}, got {got}")
    return errors


def _make_many(n: int) -> tuple[list[tuple], list[dict]]:
    """n histories with identical timestamps but different per-session accounts
    so their oracle values diverge."""
    histories: list[tuple] = []
    oracles: list[dict] = []
    t0 = datetime(2026, 12, 10, 22, 30, tzinfo=DHAKA)
    stamps = [t0 + timedelta(minutes=i) for i in range(30)]
    at = stamps[-1] + timedelta(minutes=1)
    for i in range(n):
        account = f"A-{i}"
        # Alternate TRANSFERs and failed LOGINs; amount depends on i so each
        # session gets a unique sum.
        hist = tuple(
            _transfer(_ts(s), account=account, amount=(i + 1) * 10 + k, payee="P")
            if k % 2 == 0
            else _login(_ts(s), cust=f"C-{i}", success=False)
            for k, s in enumerate(stamps)
        )
        # Compute expected sum (OUT, past-only, 60m) and failed logins (60m).
        total = 0
        fails = 0
        for e in hist:
            et = datetime.fromisoformat(e["ts"])
            if at - timedelta(minutes=60) <= et <= at:
                if e["type"] == "TRANSFER" and e["account_id"] == account:
                    total += e["amount"]
                if e["type"] == "LOGIN" and e["customer"]["id"] == f"C-{i}" and e["success"] is False:
                    fails += 1
        histories.append(hist)
        oracles.append({"f.out_sum_60m": total, "f.failed_logins_60m": fails})
    # Sanity: every session's oracle must differ from every other's
    seen = {tuple(sorted(o.items())) for o in oracles}
    assert len(seen) == n, "oracle values are not unique per session"
    return histories, oracles


def test_concurrent_threads_many_sessions() -> None:
    _clear_index_cache()
    histories, oracles = _make_many(20)
    with ThreadPoolExecutor(max_workers=16) as pool:
        futs = [pool.submit(_worker, histories, oracles, 200) for _ in range(16)]
        errors = [err for f in futs for err in f.result()]
    assert errors == [], errors[:5]


# ====================================================================
# asyncio alternation (same event loop, same thread)
# ====================================================================
def test_asyncio_alternation_two_sessions() -> None:
    _clear_index_cache()
    hist_a, hist_b, ora_a, ora_b = _make_pair(seed=99)
    ctx_a = _query_ctx(hist_a, "A-A", "C-A")
    ctx_b = _query_ctx(hist_b, "A-B", "C-B")

    async def session(ctx, ora, n):
        for _ in range(n):
            for name, expected in ora.items():
                assert resolve_fact(name, ctx) == expected
                await asyncio.sleep(0)  # yield to the other task

    async def main():
        await asyncio.gather(
            session(ctx_a, ora_a, 100),
            session(ctx_b, ora_b, 100),
        )

    asyncio.run(main())


# ====================================================================
# Cache size: LRU is bounded (no unbounded memory growth)
# ====================================================================
def test_cache_bounded() -> None:
    _clear_index_cache()
    histories, _ = _make_many(200)
    ctxs = [_query_ctx(h, f"A-{i}", f"C-{i}") for i, h in enumerate(histories)]
    for ctx in ctxs:
        resolve_fact("f.out_sum_60m", ctx)
    from app.features.aggregations import _MAX_CACHE
    assert len(_INDEX_CACHE) <= _MAX_CACHE
