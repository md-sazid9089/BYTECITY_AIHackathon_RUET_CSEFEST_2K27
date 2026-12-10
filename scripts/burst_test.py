"""Concurrency / burst test against a live Night Watch service.

Fresh synthetic session (unique session_id). Config: one account at
balance 100000, simple ruleset (one always-matching APPROVE rule + a
default APPROVE), then 30 concurrent TRANSFER events (seq 2..31,
amount 5000 each). Finish with SESSION_END.

Asserts:
  * every response completes in less than 8 s;
  * balance_after is never negative;
  * exactly 20 approvals followed by 10 declines
    (reason INSUFFICIENT_FUNDS) once the balance hits 0;
  * the approval sequence shows balance_after decreasing by 5000 each
    time (100000, 95000, ..., 5000, 0).

Usage:
    python scripts/burst_test.py <BASE_URL>
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import time
import uuid
from typing import Any

import httpx

REQUEST_TIMEOUT_S = 10.0
EIGHT_SECONDS_MS = 8000.0
N_TRANSFERS = 30
AMOUNT_EACH = 5000
START_BALANCE = 100000
APPROVE_COUNT = START_BALANCE // AMOUNT_EACH  # 20


def _mk_session_start(session_id: str, account_id: str, customer_id: str) -> dict[str, Any]:
    return {
        "session_id": session_id, "seq": 1,
        "received_at": "2026-12-10T22:30:00+06:00",
        "ts": "2026-12-10T22:30:00+06:00",
        "type": "SESSION_START",
        "config": {
            "night_start": "2026-12-10T22:30:00+06:00",
            "night_end": "2026-12-11T04:00:00+06:00",
            "hold_capacity_per_hour": 5,
            "gap_timeout_ms": 1500,
            "accounts": [{"account_id": account_id, "customer_id": customer_id, "balance": START_BALANCE}],
            "rules": {
                "version": "R-burst",
                "default": {"decision": "APPROVE", "reason": "NONE"},
                "rules": [
                    {
                        "id": "R-BURST-APPROVE",
                        "priority": 10,
                        "enabled": True,
                        "text": (
                            "If event.amount is 0 or more, approve it "
                            "with no fraud reason and keep checking the rest."
                        ),
                    }
                ],
            },
        },
    }


def _mk_transfer(session_id: str, seq: int, account_id: str, customer_id: str) -> dict[str, Any]:
    return {
        "session_id": session_id, "seq": seq,
        "received_at": "2026-12-10T22:35:00+06:00",
        "ts": "2026-12-10T22:35:00+06:00",
        "type": "TRANSFER",
        "account_id": account_id,
        "customer": {
            "id": customer_id, "segment": "SALARIED", "age_band": "26-35",
            "account_age_days": 1000, "last_active_days": 1,
            "avg_monthly_out": 30000, "home_geo": "Dhaka",
        },
        "rail": "NPSB",
        "device_id": "D-burst",
        "geo": "Dhaka",
        "counterparty": {
            "account_id": f"P-{seq}", "bank": "EBL", "name": f"Payee {seq}",
            "first_seen": "2026-01-01",
        },
        "amount": AMOUNT_EACH,
        "memo": f"burst #{seq}",
    }


def _mk_session_end(session_id: str) -> dict[str, Any]:
    return {
        "session_id": session_id, "seq": N_TRANSFERS + 2,
        "received_at": "2026-12-10T22:40:00+06:00",
        "ts": "2026-12-10T22:40:00+06:00",
        "type": "SESSION_END",
    }


async def _post(client: httpx.AsyncClient, url: str, event: dict[str, Any]) -> tuple[int, dict[str, Any] | None, float, str | None]:
    t0 = time.perf_counter()
    try:
        r = await client.post(url, json=event, timeout=REQUEST_TIMEOUT_S)
    except Exception as e:
        return (0, None, (time.perf_counter() - t0) * 1000.0, f"transport error: {e!r}")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    try:
        body = r.json()
    except Exception:
        body = None
    return (r.status_code, body, elapsed_ms, None)


async def main_async(base_url: str) -> int:
    url = base_url.rstrip("/") + "/decide"
    session_id = f"T3-BURST-{uuid.uuid4().hex[:10]}"
    account_id = "A-burst"
    customer_id = "C-burst"

    async with httpx.AsyncClient() as client:
        # 1) SESSION_START — synchronous, await.
        status, body, ms, err = await _post(client, url, _mk_session_start(session_id, account_id, customer_id))
        if err or status != 200:
            print(f"SESSION_START FAILED: status={status} err={err} body={body!r}")
            return 1
        print(f"SESSION_START ok ({ms:.1f} ms)")

        # 2) 30 concurrent TRANSFERs (seq 2..31). Fire them all at once; do
        #    NOT await in between (that's the whole point of a burst test).
        transfers = [_mk_transfer(session_id, seq, account_id, customer_id) for seq in range(2, 2 + N_TRANSFERS)]
        t0 = time.perf_counter()
        results = await asyncio.gather(*(_post(client, url, e) for e in transfers))
        total_ms = (time.perf_counter() - t0) * 1000.0
        print(f"30 concurrent TRANSFERs sent; total wall time {total_ms:.1f} ms")

        # 3) SESSION_END.
        status_end, body_end, ms_end, err_end = await _post(client, url, _mk_session_end(session_id))
        if err_end or status_end != 200:
            print(f"SESSION_END FAILED: status={status_end} err={err_end} body={body_end!r}")

        # ---- Analyze ----
        fail = False
        max_ms = 0.0
        for seq, (status, body, ms, err) in zip(range(2, 2 + N_TRANSFERS), results):
            max_ms = max(max_ms, ms)
            if err:
                print(f"seq {seq:>2}: transport error: {err}")
                fail = True
                continue
            if status != 200:
                print(f"seq {seq:>2}: HTTP {status} body={body!r}")
                fail = True
                continue
            if body is None or not isinstance(body, dict):
                print(f"seq {seq:>2}: no JSON body ({body!r})")
                fail = True
                continue
            ba = body.get("balance_after")
            if ba is not None and ba < 0:
                print(f"seq {seq:>2}: NEGATIVE balance_after {ba}")
                fail = True

        if max_ms > EIGHT_SECONDS_MS:
            print(f"FAIL: slowest response {max_ms:.1f} ms exceeds 8 s")
            fail = True
        else:
            print(f"Slowest response: {max_ms:.1f} ms (< 8 s budget)")

        # Group by decision in SEQ order using the returned body (ordering
        # within the 30 concurrent requests reflects the server's sequencer
        # since each response is tied to its request's seq).
        by_seq = {seq: (status, body) for seq, (status, body, _, _) in zip(range(2, 2 + N_TRANSFERS), results)}
        approves: list[tuple[int, int]] = []
        declines: list[tuple[int, str]] = []
        for seq in sorted(by_seq.keys()):
            status, body = by_seq[seq]
            if not isinstance(body, dict):
                continue
            dec = body.get("decision")
            if dec == "APPROVE":
                approves.append((seq, body.get("balance_after", -1)))
            elif dec == "DECLINE":
                declines.append((seq, (body.get("reason_codes") or ["?"])[0]))
            else:
                print(f"seq {seq:>2}: unexpected decision {dec!r}")
                fail = True

        # Expected: first 20 approvals (balance_after 95000, 90000, ..., 0),
        # next 10 declines with INSUFFICIENT_FUNDS.
        if len(approves) != APPROVE_COUNT:
            print(f"FAIL: expected {APPROVE_COUNT} APPROVEs, got {len(approves)}")
            fail = True
        if len(declines) != N_TRANSFERS - APPROVE_COUNT:
            print(f"FAIL: expected {N_TRANSFERS - APPROVE_COUNT} DECLINEs, got {len(declines)}")
            fail = True
        for i, (seq, ba) in enumerate(approves):
            expected = START_BALANCE - (i + 1) * AMOUNT_EACH
            if ba != expected:
                print(f"seq {seq}: approve #{i+1} balance_after {ba} != expected {expected}")
                fail = True
        for seq, reason in declines:
            if reason != "INSUFFICIENT_FUNDS":
                print(f"seq {seq}: decline reason {reason!r} != INSUFFICIENT_FUNDS")
                fail = True

        print()
        if fail:
            print("BURST: FAIL")
            return 1
        print(f"BURST: PASS  (approves={len(approves)} declines={len(declines)} slowest={max_ms:.1f} ms)")
        return 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("base_url", help="e.g. http://localhost:8000")
    args = ap.parse_args()
    sys.exit(asyncio.run(main_async(args.base_url)))


if __name__ == "__main__":
    main()
