"""Replay the official Night 0 fixture against a live Night Watch service.

Usage:
    python scripts/replay_night0.py <BASE_URL> docs/Night_Watch_Night_0.json [--runs N] [--health]

Each run uses a fresh unique session_id (substituted into every event).
Deliveries follow fixture order. For "seq" waves we send one and await
its response before moving on. For "ooo" waves we send the seqs listed
in waves[].order concurrently with a ~30 ms stagger (without awaiting
the previous response).

Compares: HTTP status, and for a 200 response: decision, reason_codes,
matched_rules, actions, every expected facts key/value (reports extra
facts keys), balance_after when expected. Ignores explanation wording
but flags its absence on money events. For error responses, compares
the `error` string.

Exit code 1 on any failure.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import uuid
from pathlib import Path
from typing import Any

import httpx

MONEY_EVENT_TYPES = {"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY", "SALARY_CREDIT", "REMITTANCE_IN"}
REQUEST_TIMEOUT_S = 10.0  # grader deadline is 8s; we give a small margin to catch slow responses


def _green(s: str) -> str:
    return f"\033[32m{s}\033[0m"


def _red(s: str) -> str:
    return f"\033[31m{s}\033[0m"


def _yellow(s: str) -> str:
    return f"\033[33m{s}\033[0m"


def _substitute_session_id(event: dict[str, Any], session_id: str) -> dict[str, Any]:
    # Shallow copy, replace session_id. (Config/rules objects aren't rewritten.)
    e = dict(event)
    e["session_id"] = session_id
    return e


def _diff_body(expected: dict[str, Any], actual: dict[str, Any], is_money: bool) -> list[str]:
    diffs: list[str] = []

    # Error response short-circuit.
    if "error" in expected:
        if actual.get("error") != expected["error"]:
            diffs.append(f"error: expected {expected['error']!r}, got {actual.get('error')!r}")
        return diffs

    for field in ("decision", "reason_codes", "matched_rules", "actions"):
        if field in expected and actual.get(field) != expected[field]:
            diffs.append(f"{field}: expected {expected[field]!r}, got {actual.get(field)!r}")

    if "balance_after" in expected:
        if actual.get("balance_after") != expected["balance_after"]:
            diffs.append(
                f"balance_after: expected {expected['balance_after']!r}, got {actual.get('balance_after')!r}"
            )

    if "facts" in expected:
        got_facts = actual.get("facts") or {}
        if not isinstance(got_facts, dict):
            diffs.append(f"facts: expected dict, got {type(got_facts).__name__}")
        else:
            for k, v in expected["facts"].items():
                if k not in got_facts:
                    diffs.append(f"facts.{k}: missing (expected {v!r})")
                elif got_facts[k] != v:
                    diffs.append(f"facts.{k}: expected {v!r}, got {got_facts[k]!r}")
            extras = set(got_facts.keys()) - set(expected["facts"].keys())
            # Extra event.* paths in facts output are ALWAYS wrong per the PDF
            # (facts contain only f.* and built-ins). Flag them separately.
            bad_extras = {k for k in extras if k.startswith("event.")}
            info_extras = extras - bad_extras
            if bad_extras:
                diffs.append(f"facts: event.* keys returned (always wrong): {sorted(bad_extras)}")
            if info_extras:
                diffs.append(f"facts: extra keys (grader ignores unless scored): {sorted(info_extras)}")

    if is_money:
        if not actual.get("explanation"):
            diffs.append("explanation: missing on money event (required by PDF, wording unscored)")

    return diffs


async def _send(client: httpx.AsyncClient, base_url: str, event: dict[str, Any]) -> tuple[int, dict[str, Any] | None, float, str | None]:
    url = base_url.rstrip("/") + "/decide"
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


async def _run_once(client: httpx.AsyncClient, base_url: str, fixture: dict[str, Any], run_index: int) -> bool:
    deliveries: list[dict[str, Any]] = fixture["deliveries"]
    waves: list[dict[str, Any]] = fixture.get("waves", [])
    session_id = f"T3-N0-{uuid.uuid4().hex[:10]}"

    # Group deliveries into blocks: consecutive "ooo" deliveries sharing a
    # block number form one group; everything else is a 1-element block.
    blocks: list[list[dict[str, Any]]] = []
    i = 0
    while i < len(deliveries):
        d = deliveries[i]
        if d.get("wave") == "ooo":
            block_id = d.get("block", 0)
            grp = [d]
            j = i + 1
            while j < len(deliveries) and deliveries[j].get("wave") == "ooo" and deliveries[j].get("block") == block_id:
                grp.append(deliveries[j])
                j += 1
            blocks.append(grp)
            i = j
        else:
            blocks.append([d])
            i += 1

    all_pass = True
    ooo_cursor = 0  # index into waves[]

    for block in blocks:
        if len(block) == 1:
            d = block[0]
            event = _substitute_session_id(d["event"], session_id)
            exp_status = d["status"]
            exp_body = d["body"]
            seq = event["seq"]
            etype = event.get("type", "?")
            is_money = etype in MONEY_EVENT_TYPES
            status, body, ms, err = await _send(client, base_url, event)
            ok = True
            diffs: list[str] = []
            if err is not None:
                ok = False; diffs = [err]
            elif status != exp_status:
                ok = False; diffs = [f"HTTP: expected {exp_status}, got {status}; body={body!r}"]
            else:
                diffs = _diff_body(exp_body, body or {}, is_money)
                ok = not diffs
            tag = _green("PASS") if ok else _red("FAIL")
            print(f"  [run {run_index}] seq {seq:>2} {etype:<16} {tag} ({ms:6.1f} ms)")
            for d_ in diffs:
                print(f"      - {d_}")
            if not ok:
                all_pass = False
        else:
            # OOO block: use waves[ooo_cursor].order to send in the fixture's
            # intended real arrival order.
            order = waves[ooo_cursor].get("order") if ooo_cursor < len(waves) else None
            ooo_cursor += 1
            by_seq = {d["event"]["seq"]: d for d in block}
            send_sequence = order if order else [d["event"]["seq"] for d in block]
            print(f"  [run {run_index}] OOO wave: sending seqs {send_sequence} concurrently")

            # Launch all sends with ~30ms stagger; do NOT await before next one.
            async def _launch(d: dict[str, Any]) -> tuple[dict[str, Any], tuple[int, dict | None, float, str | None]]:
                event = _substitute_session_id(d["event"], session_id)
                result = await _send(client, base_url, event)
                return d, result

            tasks = []
            for idx, seq in enumerate(send_sequence):
                d = by_seq[seq]
                if idx > 0:
                    await asyncio.sleep(0.030)   # ~30 ms stagger
                tasks.append(asyncio.create_task(_launch(d)))
            results = await asyncio.gather(*tasks)

            for d, (status, body, ms, err) in results:
                event = d["event"]
                seq = event["seq"]
                etype = event.get("type", "?")
                is_money = etype in MONEY_EVENT_TYPES
                exp_status = d["status"]
                exp_body = d["body"]
                ok = True
                diffs: list[str] = []
                if err is not None:
                    ok = False; diffs = [err]
                elif status != exp_status:
                    ok = False; diffs = [f"HTTP: expected {exp_status}, got {status}; body={body!r}"]
                else:
                    diffs = _diff_body(exp_body, body or {}, is_money)
                    ok = not diffs
                tag = _green("PASS") if ok else _red("FAIL")
                print(f"  [run {run_index}] seq {seq:>2} {etype:<16} {tag} ({ms:6.1f} ms)")
                for d_ in diffs:
                    print(f"      - {d_}")
                if not ok:
                    all_pass = False

    return all_pass


async def _health(client: httpx.AsyncClient, base_url: str) -> bool:
    url = base_url.rstrip("/") + "/health"
    try:
        r = await client.get(url, timeout=5.0)
    except Exception as e:
        print(_red(f"HEALTH FAIL: {e!r}"))
        return False
    ok = r.status_code == 200 and r.json() == {"status": "ok"}
    print(_green("HEALTH PASS") if ok else _red(f"HEALTH FAIL: status={r.status_code} body={r.text!r}"))
    return ok


async def main_async(base_url: str, fixture_path: Path, runs: int, do_health: bool) -> int:
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    async with httpx.AsyncClient() as client:
        if do_health and not await _health(client, base_url):
            return 1
        overall_pass = True
        for r in range(1, runs + 1):
            print(f"\n=== Night 0 replay {r}/{runs} ===")
            ok = await _run_once(client, base_url, fixture, r)
            if not ok:
                overall_pass = False
    print()
    if overall_pass:
        print(_green(f"SUMMARY: all {runs} run(s) PASSED"))
        return 0
    else:
        print(_red(f"SUMMARY: at least one run FAILED"))
        return 1


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("base_url", help="e.g. http://localhost:8000")
    ap.add_argument("fixture", type=Path, help="docs/Night_Watch_Night_0.json")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--health", action="store_true", help="also test GET /health")
    args = ap.parse_args()
    sys.exit(asyncio.run(main_async(args.base_url, args.fixture, args.runs, args.health)))


if __name__ == "__main__":
    main()
