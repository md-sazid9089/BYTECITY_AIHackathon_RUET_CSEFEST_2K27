"""T3 feature-engine tests. Public-interface only: resolve_fact, is_known_fact, KEYWORDS."""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from app.contracts import FactContext
from app.features import KEYWORDS, is_known_fact, resolve_fact
from app.features.registry import BUILTIN_NAMES, EVENT_PATHS, REGISTRY

DHAKA = timezone(timedelta(hours=6))


# ---------- helpers ----------
def ts(dt: datetime) -> str:
    """Format tz-aware datetime as Night-Watch ts string."""
    return dt.strftime("%Y-%m-%dT%H:%M:%S") + "+06:00"


def dt(h: int, m: int = 0, s: int = 0, day: int = 10) -> datetime:
    return datetime(2026, 12, day, h, m, s, tzinfo=DHAKA)


def ctx(event: dict[str, Any],
        history: list[dict[str, Any]] | None = None,
        balance: int | None = None,
        fraud: frozenset[str] = frozenset()) -> FactContext:
    return FactContext(
        event=event,
        history=tuple(history or ()),
        available_balance=balance,
        confirmed_fraud_payees=fraud,
    )


def transfer(ts_str: str, account="A", cust="C", amount=100, payee="P",
             first_seen=None, memo=None, device="D1", geo="Dhaka",
             home_geo="Dhaka") -> dict[str, Any]:
    e: dict[str, Any] = {
        "type": "TRANSFER",
        "ts": ts_str,
        "account_id": account,
        "customer": {"id": cust, "home_geo": home_geo, "avg_monthly_out": 30000},
        "amount": amount,
        "rail": "NPSB",
        "device_id": device,
        "geo": geo,
        "counterparty": {"account_id": payee, "bank": "EBL", "name": "N",
                         "first_seen": first_seen},
    }
    if memo is not None:
        e["memo"] = memo
    return e


def card(ts_str: str, cust="C", account="A", card_id="K", amount=50) -> dict[str, Any]:
    return {
        "type": "CARD_TXN",
        "ts": ts_str,
        "account_id": account,
        "customer": {"id": cust, "home_geo": "Dhaka", "avg_monthly_out": 10000},
        "amount": amount,
        "card_id": card_id,
        "merchant": {"id": "m", "category": "c", "country": "BD"},
        "entry_mode": "ONLINE",
    }


def mfs(ts_str: str, cust="C", account="A", amount=100, agent="AG") -> dict[str, Any]:
    return {
        "type": "MFS_CASHOUT",
        "ts": ts_str,
        "account_id": account,
        "customer": {"id": cust, "home_geo": "Dhaka", "avg_monthly_out": 10000},
        "amount": amount,
        "agent_id": agent,
        "geo": "Dhaka",
    }


def login(ts_str: str, cust="C", device="D1", success: bool = True) -> dict[str, Any]:
    return {
        "type": "LOGIN",
        "ts": ts_str,
        "customer": {"id": cust, "home_geo": "Dhaka", "avg_monthly_out": 30000},
        "device_id": device,
        "geo": "Dhaka",
        "success": success,
    }


def sim_swap(ts_str: str, cust="C") -> dict[str, Any]:
    return {"type": "SIM_SWAP", "ts": ts_str,
            "customer": {"id": cust, "home_geo": "Dhaka", "avg_monthly_out": 30000}}


# ====================================================================
# Shape assertions
# ====================================================================
def test_counts() -> None:
    assert len(REGISTRY) == 49
    assert len(BUILTIN_NAMES) == 8
    assert len(EVENT_PATHS) == 36


def test_keywords_cover_everything() -> None:
    # KEYWORDS should name every known fact (useful for T2's compiler).
    for p in EVENT_PATHS:
        assert p in KEYWORDS, p
    for b in BUILTIN_NAMES:
        assert b in KEYWORDS, b
    for f in REGISTRY:
        assert f in KEYWORDS, f


def test_unknown_keyword_returns_none_and_is_not_known() -> None:
    c = ctx({"type": "TRANSFER", "ts": ts(dt(23))})
    assert is_known_fact("f.out_count_60m") is False
    assert resolve_fact("f.out_count_60m", c) is None
    assert is_known_fact("totally.bogus") is False
    assert resolve_fact("totally.bogus", c) is None


# ====================================================================
# Test 1: Night 0 seq 6 — four grader-visible facts
# ====================================================================
def test_night0_seq6_facts() -> None:
    current = transfer(
        ts(dt(23, 20)), account="A-113", cust="C-113", amount=15000,
        payee="X-771", first_seen=None, memo="invest bonus",
        device="D-ff02", geo="Dhaka", home_geo="Rajshahi",
    )
    history = [
        # SESSION_START / RULES_UPDATE are present in real history but
        # contribute to no feature in this scenario; omit for brevity.
        login(ts(dt(22, 40)), cust="C-113", device="D-ff02", success=False),
        login(ts(dt(23, 3)), cust="C-113", device="D-ff02", success=False),
        sim_swap(ts(dt(23, 5)), cust="C-113"),
    ]
    c = ctx(current, history, balance=80000)
    assert resolve_fact("f.mins_since_sim_swap", c) == 15
    assert resolve_fact("counterparty.is_new", c) is True
    assert resolve_fact("f.out_count_10m", c) == 0
    assert resolve_fact("f.failed_logins_45m", c) == 2


# ====================================================================
# Test 2: window edge (inclusive at W*60s; +1s excluded)
# ====================================================================
def test_window_edge_inclusive() -> None:
    t = dt(23, 0)
    past_30m0s = transfer(ts(t - timedelta(minutes=30)), account="A", amount=10)
    past_30m1s = transfer(ts(t - timedelta(minutes=30, seconds=1)), account="A", amount=10)
    cur = transfer(ts(t), account="A", amount=1)
    assert resolve_fact("f.out_count_30m", ctx(cur, [past_30m0s])) == 1
    assert resolve_fact("f.out_count_30m", ctx(cur, [past_30m1s])) == 0


# ====================================================================
# Test 3: mins_since floor minutes (59/60/61 -> 0/1/1)
# ====================================================================
@pytest.mark.parametrize("secs,expected", [(59, 0), (60, 1), (61, 1)])
def test_mins_since_floor(secs: int, expected: int) -> None:
    t = dt(23, 0)
    swap = sim_swap(ts(t - timedelta(seconds=secs)))
    cur = transfer(ts(t))
    assert resolve_fact("f.mins_since_sim_swap", ctx(cur, [swap])) == expected


# ====================================================================
# Test 4: inc vs non-inc sum
# ====================================================================
def test_out_sum_30m_inc_vs_non_inc() -> None:
    t = dt(23, 0)
    a = transfer(ts(t - timedelta(minutes=30)), account="A", amount=100)       # in window
    b = transfer(ts(t - timedelta(minutes=30, seconds=1)), account="A", amount=50)  # out
    cur = transfer(ts(t), account="A", amount=200)
    assert resolve_fact("f.out_sum_30m", ctx(cur, [b, a])) == 100
    assert resolve_fact("f.out_sum_30m_inc", ctx(cur, [b, a])) == 300


# ====================================================================
# Test 5: distinct senders; repeats stay 1; INC adds current
# ====================================================================
def test_payers_and_senders_to_cp() -> None:
    t = dt(23, 0)
    earlier = transfer(ts(t - timedelta(minutes=5)), account="A1", payee="P")
    cur = transfer(ts(t), account="A2", payee="P")
    c = ctx(cur, [earlier])
    assert resolve_fact("f.payers_60m", c) == 1
    assert resolve_fact("f.senders_to_cp_60m", c) == 2

    # Repeated A1 earlier stays 1.
    earlier_dup = transfer(ts(t - timedelta(minutes=3)), account="A1", payee="P")
    c2 = ctx(cur, [earlier, earlier_dup])
    assert resolve_fact("f.payers_60m", c2) == 1
    assert resolve_fact("f.senders_to_cp_60m", c2) == 2


# ====================================================================
# Test 6: first card payment on K
# ====================================================================
def test_first_card_on_card() -> None:
    cur = card(ts(dt(23)), card_id="K", amount=777)
    c = ctx(cur, [])
    assert resolve_fact("f.card_max_120m", c) == 777   # INC => current included
    assert resolve_fact("f.card_max_30m", c) is None   # past only => empty


# ====================================================================
# Test 7: small_card and dev_big thresholds
# ====================================================================
def test_small_card_and_dev_big_thresholds() -> None:
    t = dt(23)
    cur_c = card(ts(t), card_id="K", amount=10)
    hist = [card(ts(t - timedelta(minutes=1)), card_id="K", amount=a) for a in (99, 100, 101)]
    assert resolve_fact("f.small_card_10m", ctx(cur_c, hist)) == 2

    cur_t = transfer(ts(t), account="A", device="D1", amount=10)
    hist_t = [
        transfer(ts(t - timedelta(minutes=5)), account="A", device="D1", amount=9999),
        transfer(ts(t - timedelta(minutes=4)), account="A", device="D1", amount=10000),
        transfer(ts(t - timedelta(minutes=3)), account="A", device="D1", amount=10001),
    ]
    assert resolve_fact("f.dev_big_60m", ctx(cur_t, hist_t)) == 2


# ====================================================================
# Test 8: last_memo semantics — latest null stays None; "" is present
# ====================================================================
def test_last_memo_latest_null_no_fallback() -> None:
    t = dt(23)
    older = transfer(ts(t - timedelta(minutes=10)), account="A", memo="Cash")
    newer = transfer(ts(t - timedelta(minutes=1)), account="A", memo=None)  # explicit null
    cur = transfer(ts(t), account="A")
    assert resolve_fact("f.last_memo", ctx(cur, [older, newer])) is None


def test_last_memo_empty_string_is_present() -> None:
    t = dt(23)
    older = transfer(ts(t - timedelta(minutes=10)), account="A", memo="Cash")
    newer = transfer(ts(t - timedelta(minutes=1)), account="A", memo="")
    cur = transfer(ts(t), account="A")
    assert resolve_fact("f.last_memo", ctx(cur, [older, newer])) == ""


# ====================================================================
# Test 9: pct of monthly avg with zero divisor
# ====================================================================
def test_amount_pct_when_avg_zero() -> None:
    e = transfer(ts(dt(23)), amount=5)
    e["customer"]["avg_monthly_out"] = 0
    assert resolve_fact("txn.amount_pct_of_monthly_avg", ctx(e)) == 500


# ====================================================================
# Test 10: missing current key => None
# ====================================================================
def test_missing_current_key_returns_none() -> None:
    cur_t = transfer(ts(dt(23)))  # no card_id
    assert resolve_fact("f.card_30m", ctx(cur_t)) is None

    cur_c = card(ts(dt(23)))  # CARD_TXN has no device_id
    assert "device_id" not in cur_c
    assert resolve_fact("f.dev_big_60m", ctx(cur_c)) is None


# ====================================================================
# Test 11: strict typed equality — True != 1 in key matching
# ====================================================================
def test_strict_typed_key_matching() -> None:
    t = dt(23)
    # Current device_id = 1 (int); past = True (bool). Must NOT match.
    cur = transfer(ts(t), device=1, account="A")
    past = transfer(ts(t - timedelta(minutes=5)), device=True, account="A", amount=10000)
    # dev_big_60m is keyed by device_id.
    assert resolve_fact("f.dev_big_60m", ctx(cur, [past])) == 0


# ====================================================================
# Test 12: dev_people_60m counts distinct customers; other types ignored
# ====================================================================
def test_dev_people_distinct_customers() -> None:
    t = dt(23)
    h = [
        login(ts(t - timedelta(minutes=5)),  cust="C1", device="D1"),
        login(ts(t - timedelta(minutes=4)),  cust="C2", device="D1"),
        login(ts(t - timedelta(minutes=3)),  cust="C1", device="D1"),      # duplicate C1
        {  # irrelevant type sharing the device — must be ignored
            "type": "PASSWORD_RESET", "ts": ts(t - timedelta(minutes=2)),
            "customer": {"id": "C9", "home_geo": "Dhaka", "avg_monthly_out": 0},
            "device_id": "D1", "method": "SMS",
        },
    ]
    cur = transfer(ts(t), account="A", cust="C3", device="D1")
    # past-only, distinct customer.id across LOGIN/TRANSFER on D1
    assert resolve_fact("f.dev_people_60m", ctx(cur, h)) == 2


# ====================================================================
# Built-in geo + confirmed fraud + beneficiary_add
# ====================================================================
def test_txn_geo_is_home_and_only_for_geo_carrying_out() -> None:
    cur_tr = transfer(ts(dt(23)), geo="Dhaka", home_geo="Dhaka")
    assert resolve_fact("txn.geo_is_home", ctx(cur_tr)) is True
    cur_tr2 = transfer(ts(dt(23)), geo="Dhaka", home_geo="Rajshahi")
    assert resolve_fact("txn.geo_is_home", ctx(cur_tr2)) is False
    # BILL_PAY carries no geo => None
    cur_bill = {
        "type": "BILL_PAY", "ts": ts(dt(23)), "account_id": "A",
        "customer": {"id": "C", "home_geo": "Dhaka", "avg_monthly_out": 10000},
        "amount": 50, "biller_category": "water",
    }
    assert resolve_fact("txn.geo_is_home", ctx(cur_bill)) is None


def test_counterparty_confirmed_fraud() -> None:
    cur = transfer(ts(dt(23)), payee="P-bad")
    c = ctx(cur, [], fraud=frozenset({"P-bad"}))
    assert resolve_fact("counterparty.confirmed_fraud", c) is True
    cur2 = transfer(ts(dt(23)), payee="P-ok")
    assert resolve_fact("counterparty.confirmed_fraud", ctx(cur2, [], fraud=frozenset({"P-bad"}))) is False


def test_counterparty_mins_since_beneficiary_add() -> None:
    t = dt(23)
    ben_add = {
        "type": "BENEFICIARY_ADD", "ts": ts(t - timedelta(minutes=30)),
        "customer": {"id": "C", "home_geo": "Dhaka", "avg_monthly_out": 10000},
        "beneficiary": {"account_id": "P", "bank": "B", "name": "N"},
    }
    cur = transfer(ts(t), cust="C", payee="P")
    assert resolve_fact("counterparty.mins_since_beneficiary_add", ctx(cur, [ben_add])) == 30
    # No matching beneficiary add -> None
    cur2 = transfer(ts(t), cust="C", payee="OTHER")
    assert resolve_fact("counterparty.mins_since_beneficiary_add", ctx(cur2, [ben_add])) is None


def test_counterparty_first_seen_days() -> None:
    cur = transfer(ts(dt(23)), first_seen="2026-12-01")
    assert resolve_fact("counterparty.first_seen_days", ctx(cur)) == 9
    cur_new = transfer(ts(dt(23)), first_seen=None)
    assert resolve_fact("counterparty.first_seen_days", ctx(cur_new)) is None


def test_builtins_are_none_on_wrong_type() -> None:
    cur_login = login(ts(dt(23)))
    for b in BUILTIN_NAMES:
        assert resolve_fact(b, ctx(cur_login)) is None


# ====================================================================
# Event-path resolution
# ====================================================================
def test_event_paths_resolve() -> None:
    cur = transfer(ts(dt(23)), account="A-42", cust="C-9", memo="hi")
    c = ctx(cur)
    assert resolve_fact("event.type", c) == "TRANSFER"
    assert resolve_fact("event.account_id", c) == "A-42"
    assert resolve_fact("event.customer.id", c) == "C-9"
    assert resolve_fact("event.memo", c) == "hi"
    assert resolve_fact("event.counterparty.first_seen", c) is None
    # Missing optional field => None
    assert resolve_fact("event.card_id", c) is None


# ====================================================================
# Event path "" present (empty-string memo) distinct from missing
# ====================================================================
def test_event_memo_empty_string_present() -> None:
    cur = transfer(ts(dt(23)), memo="")
    assert resolve_fact("event.memo", ctx(cur)) == ""


# ====================================================================
# cust_amt_60m: TRANSFER or LOGIN, skip missing amount
# ====================================================================
def test_cust_amt_60m_skips_missing_amount() -> None:
    t = dt(23)
    hist = [
        transfer(ts(t - timedelta(minutes=10)), cust="C", amount=100),
        login(ts(t - timedelta(minutes=5)), cust="C"),   # no amount -> skipped
    ]
    cur = transfer(ts(t), cust="C", amount=5)  # not INC, so current not summed
    assert resolve_fact("f.cust_amt_60m", ctx(cur, hist)) == 100


# ====================================================================
# Reference implementation differential test on seeded random histories
# ====================================================================
TYPES_OUT = ("TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY")


def _ref_out_sum_30m(cur: dict[str, Any], hist: list[dict[str, Any]]) -> int:
    t = datetime.fromisoformat(cur["ts"])
    cutoff = t - timedelta(minutes=30)
    total = 0
    for e in hist:
        if e.get("type") not in TYPES_OUT:
            continue
        if e.get("account_id") != cur.get("account_id"):
            continue
        et = datetime.fromisoformat(e["ts"])
        if not (cutoff <= et <= t):
            continue
        a = e.get("amount")
        if isinstance(a, bool) or not isinstance(a, int):
            continue
        total += a
    return total


def _ref_failed_logins_45m(cur: dict[str, Any], hist: list[dict[str, Any]]) -> int:
    t = datetime.fromisoformat(cur["ts"])
    cutoff = t - timedelta(minutes=45)
    n = 0
    cust = cur["customer"]["id"]
    for e in hist:
        if e.get("type") != "LOGIN":
            continue
        if e.get("customer", {}).get("id") != cust:
            continue
        if e.get("success") is not False:
            continue
        et = datetime.fromisoformat(e["ts"])
        if cutoff <= et <= t:
            n += 1
    return n


def _ref_payers_60m(cur: dict[str, Any], hist: list[dict[str, Any]]) -> int:
    t = datetime.fromisoformat(cur["ts"])
    cutoff = t - timedelta(minutes=60)
    seen = set()
    cp = cur.get("counterparty", {}).get("account_id")
    for e in hist:
        if e.get("type") != "TRANSFER":
            continue
        if e.get("counterparty", {}).get("account_id") != cp:
            continue
        et = datetime.fromisoformat(e["ts"])
        if cutoff <= et <= t:
            v = e.get("account_id")
            if v is not None:
                seen.add((type(v), v))
    return len(seen)


def _random_history(rng: random.Random, t0: datetime, n: int,
                    customers=("C1", "C2", "C3"),
                    accounts=("A", "B"), payees=("P", "Q"),
                    devices=("D1", "D2")) -> list[dict[str, Any]]:
    hist: list[dict[str, Any]] = []
    cur_t = t0 - timedelta(minutes=120)
    for _ in range(n):
        cur_t += timedelta(seconds=rng.randint(10, 300))
        kind = rng.choice(["TRANSFER", "LOGIN", "CARD_TXN", "MFS_CASHOUT"])
        if kind == "TRANSFER":
            hist.append(transfer(ts(cur_t),
                                 account=rng.choice(accounts),
                                 cust=rng.choice(customers),
                                 amount=rng.randint(1, 20000),
                                 payee=rng.choice(payees),
                                 device=rng.choice(devices)))
        elif kind == "LOGIN":
            hist.append(login(ts(cur_t),
                              cust=rng.choice(customers),
                              device=rng.choice(devices),
                              success=rng.random() < 0.5))
        elif kind == "CARD_TXN":
            hist.append(card(ts(cur_t),
                             cust=rng.choice(customers),
                             account=rng.choice(accounts),
                             card_id=rng.choice(("K1", "K2")),
                             amount=rng.randint(1, 500)))
        else:
            hist.append(mfs(ts(cur_t),
                            cust=rng.choice(customers),
                            account=rng.choice(accounts),
                            amount=rng.randint(1, 20000),
                            agent=rng.choice(("AG1", "AG2"))))
    return hist


@pytest.mark.parametrize("seed", list(range(10)))
def test_differential_random(seed: int) -> None:
    rng = random.Random(seed)
    t = dt(23, 50)
    hist = _random_history(rng, t, n=80)
    cur = transfer(ts(t), account="A", cust="C1", amount=777, payee="P")
    c = ctx(cur, hist)
    assert resolve_fact("f.out_sum_30m", c) == _ref_out_sum_30m(cur, hist)
    assert resolve_fact("f.failed_logins_45m", c) == _ref_failed_logins_45m(cur, hist)
    assert resolve_fact("f.payers_60m", c) == _ref_payers_60m(cur, hist)
