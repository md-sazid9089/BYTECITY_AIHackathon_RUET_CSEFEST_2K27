"""Benchmark resolve_fact for all 49 features on a 2000-event history.

Usage:
    python scripts/bench_features.py          # default: 2000 events, 50 accounts
    python scripts/bench_features.py 5000 100

Prints per-feature mean/median microseconds plus total per-event time.
"""
from __future__ import annotations

import random
import statistics
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.contracts import FactContext
from app.features import resolve_fact
from app.features.registry import REGISTRY

DHAKA = timezone(timedelta(hours=6))


def ts(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%S") + "+06:00"


def make_history(n_events: int, n_accounts: int, seed: int = 0) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    t0 = datetime(2026, 12, 10, 22, 30, tzinfo=DHAKA)
    accounts = [f"A-{i}" for i in range(n_accounts)]
    customers = [f"C-{i}" for i in range(n_accounts)]
    devices = [f"D-{i}" for i in range(n_accounts // 2 or 1)]
    cards = [f"K-{i}" for i in range(n_accounts // 2 or 1)]
    payees = [f"P-{i}" for i in range(n_accounts * 2)]
    agents = [f"AG-{i}" for i in range(10)]
    kinds = ("TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY",
             "LOGIN", "SIM_SWAP", "DEVICE_CHANGE", "PASSWORD_RESET", "BENEFICIARY_ADD")
    h: list[dict[str, Any]] = []
    cur = t0
    for _ in range(n_events):
        cur += timedelta(seconds=rng.randint(1, 20))
        k = rng.choice(kinds)
        acc = rng.choice(accounts)
        cust = rng.choice(customers)
        base: dict[str, Any] = {
            "type": k, "ts": ts(cur),
            "customer": {"id": cust, "home_geo": "Dhaka", "avg_monthly_out": 30000},
        }
        if k == "TRANSFER":
            base.update({"account_id": acc, "amount": rng.randint(1, 20000),
                         "rail": "NPSB", "device_id": rng.choice(devices), "geo": "Dhaka",
                         "memo": rng.choice([None, "x", "y"]),
                         "counterparty": {"account_id": rng.choice(payees), "bank": "B", "name": "N",
                                          "first_seen": rng.choice([None, "2026-12-01"])}})
        elif k == "MFS_CASHOUT":
            base.update({"account_id": acc, "amount": rng.randint(1, 20000),
                         "agent_id": rng.choice(agents), "geo": "Dhaka",
                         "memo": rng.choice([None, "cash"])})
        elif k == "CARD_TXN":
            base.update({"account_id": acc, "amount": rng.randint(1, 500),
                         "card_id": rng.choice(cards),
                         "merchant": {"id": "m", "category": "c", "country": "BD"},
                         "entry_mode": "ONLINE"})
        elif k == "BILL_PAY":
            base.update({"account_id": acc, "amount": rng.randint(1, 5000),
                         "biller_category": "water"})
        elif k == "LOGIN":
            base.update({"device_id": rng.choice(devices), "geo": "Dhaka",
                         "success": rng.random() < 0.7})
        elif k == "DEVICE_CHANGE":
            base.update({"old_device_id": rng.choice(devices), "new_device_id": rng.choice(devices)})
        elif k == "PASSWORD_RESET":
            base.update({"device_id": rng.choice(devices), "method": "SMS_OTP"})
        elif k == "BENEFICIARY_ADD":
            base.update({"beneficiary": {"account_id": rng.choice(payees), "bank": "B", "name": "N"}})
        h.append(base)
    return h


def make_current(history: list[dict[str, Any]]) -> dict[str, Any]:
    # Build a TRANSFER current so all TRANSFER-only features apply.
    last = history[-1]
    cur_t = datetime.fromisoformat(last["ts"]) + timedelta(seconds=5)
    return {
        "type": "TRANSFER", "ts": ts(cur_t),
        "account_id": "A-0",
        "customer": {"id": "C-0", "home_geo": "Dhaka", "avg_monthly_out": 30000},
        "amount": 1000, "rail": "NPSB", "device_id": "D-0", "geo": "Dhaka",
        "card_id": "K-0",            # extra keys so card-keyed features have cur_key
        "counterparty": {"account_id": "P-0", "bank": "B", "name": "N", "first_seen": None},
    }


def benchmark(n_events: int, n_accounts: int, n_reps: int = 5) -> None:
    history = make_history(n_events, n_accounts)
    cur = make_current(history)
    c = FactContext(cur, tuple(history), None, frozenset())

    print(f"History size: {len(history)} events; accounts: {n_accounts}; reps: {n_reps}")
    print(f"{'feature':30} {'mean µs':>10} {'median µs':>10} {'result':>14}")
    print("-" * 68)

    totals: list[int] = []
    per_feature = []
    for name in REGISTRY:
        times = []
        v = None
        for _ in range(n_reps):
            t0 = time.perf_counter_ns()
            v = resolve_fact(name, c)
            t1 = time.perf_counter_ns()
            times.append(t1 - t0)
        mean_us = statistics.mean(times) / 1000.0
        median_us = statistics.median(times) / 1000.0
        per_feature.append((name, mean_us, median_us, v))

    per_feature.sort(key=lambda r: -r[1])
    for name, mean_us, median_us, v in per_feature:
        s = repr(v)
        if len(s) > 14:
            s = s[:12] + ".."
        print(f"{name:30} {mean_us:10.1f} {median_us:10.1f} {s:>14}")

    # Total: one of each feature, averaged across reps.
    total_per_event_us = sum(mean for _, mean, _, _ in per_feature)
    print("-" * 68)
    print(f"Per-event total (sum of 49 feature calls): {total_per_event_us:.1f} µs "
          f"= {total_per_event_us / 1000:.2f} ms")
    if total_per_event_us / 1000 > 20:
        print("WARN: >20 ms per event — consider indexing.")
    else:
        print("OK: within 20 ms per event.")


if __name__ == "__main__":
    n_events = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
    n_accounts = int(sys.argv[2]) if len(sys.argv) > 2 else 50
    benchmark(n_events, n_accounts)
