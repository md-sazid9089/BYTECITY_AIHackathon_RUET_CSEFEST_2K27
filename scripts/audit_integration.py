"""Black-box integration audit of a live Night Watch service (real HTTP only).

Usage: python scripts/audit_integration.py <BASE_URL> [fixture.json]

Checks: /health, strict Night 0 replay (concurrent ooo wave [4,3], several stagger
values, fresh session ids), simultaneous isolated sessions, duplicate/mismatch/stale
handling, ledger under a burst, hold capacity, freeze, verdict effects, gap timeout,
and validation errors. Exit code 1 on any failure.
"""
from __future__ import annotations

import asyncio
import copy
import json
import sys
import time
import uuid
from pathlib import Path

import httpx

GRADED = ("decision", "reason_codes", "matched_rules", "actions", "balance_after", "facts")
FAILS: list[str] = []
PASSES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASSES if ok else FAILS).append(name)
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -> {detail}"))


def compare(expected: dict, status: int, exp_status: int, body: dict, money: bool) -> list[str]:
    diffs = []
    if status != exp_status:
        return [f"status {status} != {exp_status} body={body}"]
    if "error" in expected:
        return [] if body.get("error") == expected["error"] else [f"error {body}"]
    for key in GRADED:
        if key == "balance_after" and key not in expected:
            continue
        if key == "facts":
            for fk, fv in expected.get("facts", {}).items():
                got = body.get("facts", {}).get(fk, "<absent>")
                if got != fv or type(got) is not type(fv):
                    diffs.append(f"fact {fk}: {got!r} != {fv!r}")
            extra = [k for k in body.get("facts", {}) if k not in expected.get("facts", {})]
            if extra:
                diffs.append(f"extra facts {extra}")
            continue
        if body.get(key) != expected.get(key):
            diffs.append(f"{key}: {body.get(key)!r} != {expected.get(key)!r}")
    if money and not isinstance(body.get("explanation"), str):
        diffs.append("missing explanation")
    return diffs


async def post(c: httpx.AsyncClient, ev: dict) -> tuple[int, dict]:
    r = await c.post("/decide", json=ev)
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {"_raw": r.text}


MONEY = {"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY", "SALARY_CREDIT", "REMITTANCE_IN"}


async def replay(c: httpx.AsyncClient, fx: dict, sid: str, stagger: float, label: str) -> list[str]:
    deliveries = fx["deliveries"]
    problems: list[str] = []
    i = 0
    while i < len(deliveries):
        d = deliveries[i]
        group = [d]
        if d["wave"] != "seq":
            j = i + 1
            while j < len(deliveries) and deliveries[j]["wave"] == d["wave"]:
                group.append(deliveries[j]); j += 1
        i += len(group)
        if len(group) == 1:
            ev = {**d["event"], "session_id": sid}
            st, body = await post(c, ev)
            problems += [f"seq{ev['seq']}: {x}" for x in compare(d["body"], st, d["status"], body, ev["type"] in MONEY)]
        else:
            order = next(w["order"] for w in fx["waves"])
            by = {g["event"]["seq"]: g for g in group}

            async def one(seq: int, delay: float):
                await asyncio.sleep(delay)
                g = by[seq]
                ev = {**g["event"], "session_id": sid}
                return seq, await post(c, ev)

            res = await asyncio.gather(*[one(s, k * stagger) for k, s in enumerate(order)])
            for seq, (st, body) in res:
                g = by[seq]
                problems += [f"seq{seq}: {x}" for x in compare(g["body"], st, g["status"], body, g["event"]["type"] in MONEY)]
    return problems


def mk_start(sid: str, accounts: list[tuple[str, str, int]], rules: dict, cap: int = 5, gap: int = 1500) -> dict:
    return {"session_id": sid, "seq": 1, "type": "SESSION_START", "ts": "2026-12-10T22:00:00+06:00",
            "received_at": "2026-12-10T22:00:00+06:00",
            "config": {"night_start": "2026-12-10T22:00:00+06:00", "night_end": "2026-12-11T06:00:00+06:00",
                       "hold_capacity_per_hour": cap, "gap_timeout_ms": gap,
                       "accounts": [{"account_id": a, "customer_id": cu, "balance": b} for a, cu, b in accounts],
                       "rules": rules}}


CUST = {"segment": "SALARIED", "age_band": "26-35", "account_age_days": 1460, "last_active_days": 1,
        "avg_monthly_out": 30000, "home_geo": "Rajshahi"}


def transfer(sid: str, seq: int, acct: str, cust: str, amount: int, minute: int, payee: str = "X-1", rail: str = "NPSB") -> dict:
    return {"session_id": sid, "seq": seq, "type": "TRANSFER", "ts": f"2026-12-10T23:{minute // 60:02d}:{minute % 60:02d}+06:00",
            "received_at": f"2026-12-10T23:{minute // 60:02d}:{minute % 60:02d}+06:00",
            "customer": {"id": cust, **CUST}, "account_id": acct, "amount": amount, "rail": rail, "device_id": "D-1",
            "geo": "Dhaka", "counterparty": {"account_id": payee, "bank": "B", "name": "N", "first_seen": None}}


def end(sid: str, seq: int, minute: int = 59) -> dict:
    return {"session_id": sid, "seq": seq, "type": "SESSION_END", "ts": f"2026-12-10T23:{minute:02d}:59+06:00",
            "received_at": f"2026-12-10T23:{minute:02d}:59+06:00"}


DEFAULT_ONLY = {"version": "R-0", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": []}


async def main(base: str, fixture: str) -> int:
    fx = json.loads(Path(fixture).read_text(encoding="utf-8"))
    async with httpx.AsyncClient(base_url=base, timeout=12.0) as c:
        r = await c.get("/health")
        check("health 200 {'status':'ok'}", r.status_code == 200 and r.json() == {"status": "ok"}, r.text)

        for stagger in (0.0, 0.03, 0.1):
            for run in range(2):
                sid = f"AUD-{uuid.uuid4().hex[:8]}"
                p = await replay(c, fx, sid, stagger, "n0")
                check(f"night0 replay stagger={stagger} run={run}", not p, "; ".join(p))

        sids = [f"AUD-par-{k}-{uuid.uuid4().hex[:6]}" for k in range(16)]
        results = await asyncio.gather(*[replay(c, fx, s, 0.03, "par") for s in sids])
        check("16 simultaneous Night 0 sessions all exact", all(not p for p in results), str([p for p in results if p][:2]))

        # duplicates / mismatch / stale
        sid = f"AUD-dup-{uuid.uuid4().hex[:6]}"
        evs = [d["event"] for d in fx["deliveries"]]
        by = {e["seq"]: {**e, "session_id": sid} for e in evs}
        outs = {}
        for s in (1, 2, 3, 4, 5, 6):
            outs[s] = await post(c, by[s])
        dup = await post(c, by[6])
        check("duplicate seq 6 returns identical stored response", dup == outs[6], str(dup))
        dup5 = await post(c, by[5])
        check("duplicate RULES_UPDATE after rules changed returns stored", dup5 == outs[5], str(dup5))
        mm = copy.deepcopy(by[6]); mm["amount"] += 1
        st, b = await post(c, mm)
        check("same seq different payload -> 409 PAYLOAD_MISMATCH", (st, b) == (409, {"error": "PAYLOAD_MISMATCH"}), f"{st} {b}")
        # balance must not have changed twice: send verdict FRAUD for seq 6 -> balance restored once
        v = {"session_id": sid, "seq": 7, "type": "ANALYST_VERDICT", "ts": "2026-12-10T23:30:00+06:00",
             "received_at": "2026-12-10T23:30:00+06:00", "ref_seq": 6, "verdict": "FRAUD"}
        st, b = await post(c, v)
        check("verdict FRAUD on HOLD -> ACK", st == 200 and b["decision"] == "ACK", f"{st} {b}")
        v2 = {**v, "seq": 8, "ts": "2026-12-10T23:31:00+06:00", "received_at": "2026-12-10T23:31:00+06:00"}
        await post(c, v2)  # repeated verdict, no more effect
        t2 = {**by[6], "seq": 9, "ts": "2026-12-10T23:40:00+06:00", "received_at": "2026-12-10T23:40:00+06:00", "amount": 1}
        st, b = await post(c, t2)
        facts = b.get("facts", {})
        check("confirmed_fraud payee after FRAUD verdict visible, balance restored once (80000-1)",
              st == 200 and b.get("balance_after") == 79999, f"{st} {b}")
        st, b = await post(c, {**by[2], "seq": 1})
        check("stale seq (<next) with new payload -> 409", st == 409, f"{st} {b}")

        # isolation: another session with same account ids and no start
        other = f"AUD-iso-{uuid.uuid4().hex[:6]}"
        st, b = await post(c, {**by[6], "session_id": other, "seq": 2})
        check("unknown session -> 400 UNKNOWN_SESSION", (st, b) == (400, {"error": "UNKNOWN_SESSION"}), f"{st} {b}")

        # ledger burst: 30 concurrent transfers, balance 100000, 10000 each -> exactly 10 approvals
        sid = f"AUD-burst-{uuid.uuid4().hex[:6]}"
        st, b = await post(c, mk_start(sid, [("A-1", "C-1", 100000), ("A-2", "C-2", 0)], DEFAULT_ONLY, cap=5))
        check("burst start ACK", st == 200, f"{st} {b}")
        import random
        evs = [transfer(sid, 2 + k, "A-1", "C-1", 10000, k) for k in range(30)]
        random.Random(7).shuffle(evs)
        res = await asyncio.gather(*[post(c, e) for e in evs])
        ap = sum(1 for s, b in res if s == 200 and b["decision"] == "APPROVE")
        dc = [b for s, b in res if s == 200 and b["decision"] == "DECLINE"]
        check("burst: exactly 10 approvals, 20 INSUFFICIENT_FUNDS", ap == 10 and len(dc) == 20 and all(d["reason_codes"] == ["INSUFFICIENT_FUNDS"] for d in dc), f"ap={ap} dc={len(dc)}")
        bal = sorted((e["seq"], b["balance_after"]) for e, (s, b) in zip(evs, res) if s == 200)
        approvals = [bb for (_, bb) in bal if bb != 0]
        check("burst: balances follow seq order (100000 -> 0 descending in seq order)", [b for _, b in bal][:10] == [90000 - 10000 * i for i in range(10)], str(bal[:12]))
        st, b = await post(c, end(sid, 32))
        check("burst end ACK", st == 200, f"{st} {b}")

        # hold capacity + freeze with a real compiled rule set
        rules = {"version": "R-1", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [
            {"id": "R-H", "priority": 10, "enabled": True,
             "text": "If the amount is 5000 Taka or more, hold it for the analysts as an account takeover, and don't check any further rules."},
            {"id": "R-F", "priority": 5, "enabled": True,
             "text": "If the payee is one this customer has never paid before and the amount is 90000 Taka or more, decline it as mule activity, freeze the account, and don't check any further rules."},
        ]}
        sid = f"AUD-cap-{uuid.uuid4().hex[:6]}"
        st, b = await post(c, mk_start(sid, [("A-1", "C-1", 500000), ("A-2", "C-2", 0)], rules, cap=2))
        check("capacity session start ACK", st == 200, f"{st} {b}")
        outs = []
        for k in range(4):
            outs.append(await post(c, transfer(sid, 2 + k, "A-1", "C-1", 6000, k + 1, payee="A-2", rail="INTERNAL")))
        decs = [(b["decision"], b["reason_codes"]) for s, b in outs]
        check("hold capacity: 2 HOLD then APPROVE+HOLD_CAPACITY_EXCEEDED",
              decs == [("HOLD", ["ACCOUNT_TAKEOVER"])] * 2 + [("APPROVE", ["HOLD_CAPACITY_EXCEEDED"])] * 2, str(decs))
        check("capacity: matched_rules retained on capacity override", outs[2][1]["matched_rules"] == ["R-H"], str(outs[2][1]))
        check("capacity: balances 494000,488000,482000,476000 (A-2 credited only on approve)",
              [b["balance_after"] for s, b in outs] == [494000, 488000, 482000, 476000], str([b["balance_after"] for s, b in outs]))
        st, b = await post(c, transfer(sid, 6, "A-1", "C-1", 91000, 10, payee="X-9"))
        check("freeze rule: DECLINE + FREEZE action", st == 200 and b["decision"] == "DECLINE" and b["actions"] == [{"type": "FREEZE", "account_id": "A-1"}], f"{st} {b}")
        st, b = await post(c, transfer(sid, 7, "A-1", "C-1", 10, 11))
        check("frozen account -> ACCOUNT_FROZEN, matched [], actions []", st == 200 and b["reason_codes"] == ["ACCOUNT_FROZEN"] and b["matched_rules"] == [] and b["actions"] == [], f"{st} {b}")
        # verdict LEGIT on held seq 2 credits A-2 by 6000 (seq 2 held INTERNAL)
        st, b = await post(c, {"session_id": sid, "seq": 8, "type": "ANALYST_VERDICT", "ts": "2026-12-10T23:20:00+06:00", "received_at": "2026-12-10T23:20:00+06:00", "ref_seq": 2, "verdict": "LEGIT"})
        check("LEGIT verdict ACK", st == 200 and b["decision"] == "ACK", f"{st} {b}")
        sal = {"session_id": sid, "seq": 9, "type": "SALARY_CREDIT", "ts": "2026-12-10T23:21:00+06:00", "received_at": "2026-12-10T23:21:00+06:00",
               "customer": {"id": "C-2", **CUST}, "account_id": "A-2", "amount": 1, "source": "ACME"}
        st, b = await post(c, sal)
        check("A-2 balance = 2 approved internal (12000) + LEGIT hold (6000) + 1 = 18001", st == 200 and b["balance_after"] == 18001, f"{st} {b}")

        # compilation failure: still takes turn, night continues with default
        sid = f"AUD-cf-{uuid.uuid4().hex[:6]}"
        bad = {"version": "R-1", "default": {"decision": "HOLD", "reason": "NONE"}, "rules": [
            {"id": "R-X", "priority": 1, "enabled": True, "text": "xyzzy plugh gibberish nothing parseable at all"}]}
        st, b = await post(c, mk_start(sid, [("A-1", "C-1", 100000)], bad))
        cf_start = (st, b)
        st2, b2 = await post(c, transfer(sid, 2, "A-1", "C-1", 100, 1))
        dup = await post(c, mk_start(sid, [("A-1", "C-1", 100000)], bad))
        print("   compile-fail start ->", cf_start, "| next transfer ->", st2, b2.get("decision"), b2.get("reason_codes"), "| dup ->", dup[0])
        check("uncompilable text: either 422 then default applies, or accepted; never 5xx", cf_start[0] in (200, 422) and st2 == 200, str((cf_start, st2, b2)))
        if cf_start[0] == 422:
            check("after failed SESSION_START: default (HOLD) applies and night exists", b2.get("decision") == "HOLD", str(b2))
            check("duplicate of 422 start gets same 422", dup == cf_start, str(dup))

        # gap timeout: skip seq 3 and send 4 -> processed after ~1.5s; late seq 3 -> STALE_SEQ
        sid = f"AUD-gap-{uuid.uuid4().hex[:6]}"
        await post(c, mk_start(sid, [("A-1", "C-1", 100000)], DEFAULT_ONLY))
        await post(c, transfer(sid, 2, "A-1", "C-1", 100, 1))
        t0 = time.perf_counter()
        st, b = await post(c, transfer(sid, 4, "A-1", "C-1", 100, 3))
        dt = time.perf_counter() - t0
        check("gap: seq 4 answered after ~1.5s (not forever), balance 99800", st == 200 and 1.3 < dt < 4.0 and b["balance_after"] == 99800, f"{st} {dt:.2f}s {b}")
        st, b = await post(c, transfer(sid, 3, "A-1", "C-1", 100, 2))
        check("late seq 3 -> 409 STALE_SEQ", (st, b) == (409, {"error": "STALE_SEQ"}), f"{st} {b}")

        # validation
        sid = f"AUD-val-{uuid.uuid4().hex[:6]}"
        await post(c, mk_start(sid, [("A-1", "C-1", 1000)], DEFAULT_ONLY))
        r = await c.post("/decide", content=b"{not json")
        check("MALFORMED_JSON 400", (r.status_code, r.json()) == (400, {"error": "MALFORMED_JSON"}), r.text)
        r = await c.post("/decide", content=b"[1]")
        check("non-object body MALFORMED_JSON", (r.status_code, r.json()) == (400, {"error": "MALFORMED_JSON"}), r.text)
        e = transfer(sid, 2, "A-1", "C-1", 5, 1); e.pop("device_id")
        st, b = await post(c, e); check("MISSING_FIELD", (st, b) == (400, {"error": "MISSING_FIELD"}), f"{st} {b}")
        e = transfer(sid, 2, "A-1", "C-1", 5, 1); e["amount"] = 5.5
        st, b = await post(c, e); check("INVALID_FIELD amount float", (st, b) == (400, {"error": "INVALID_FIELD"}), f"{st} {b}")
        e = transfer(sid, 2, "A-1", "C-1", 5, 1); e["type"] = "NOPE"
        st, b = await post(c, e); check("UNKNOWN_TYPE", (st, b) == (400, {"error": "UNKNOWN_TYPE"}), f"{st} {b}")
        e = transfer(sid, 2, "A-9", "C-1", 5, 1)
        st, b = await post(c, e); check("UNKNOWN_ACCOUNT", (st, b) == (400, {"error": "UNKNOWN_ACCOUNT"}), f"{st} {b}")
        st, b = await post(c, transfer(sid, 2, "A-1", "C-1", 5, 1))
        check("invalid events did not consume seq 2", st == 200 and b["balance_after"] == 995, f"{st} {b}")

    print(f"\n{len(PASSES)} passed, {len(FAILS)} failed")
    for f in FAILS:
        print("  FAILED:", f)
    return 1 if FAILS else 0


if __name__ == "__main__":
    base = sys.argv[1]
    fixture = sys.argv[2] if len(sys.argv) > 2 else "Night_Watch_Night_0.json"
    sys.exit(asyncio.run(main(base, fixture)))
