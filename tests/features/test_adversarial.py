"""Adversarial feature-engine tests.

Each expected value is derived by hand from the PDF semantics, not by
calling our implementation. Covers: INC features where current doesn't
qualify, mixed-type distinct, other-entity history sharing timestamps,
declined/held/frozen/insufficient events in history, non-money events
in history, night-start window edge, midnight first_seen_days, >2**63
ints, and a no-raise fuzz across 1000 random keywords × 15 event types.
"""
from __future__ import annotations

import random
import string
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from app.contracts import FactContext
from app.features import KEYWORDS, is_known_fact, resolve_fact
from app.features.registry import REGISTRY

DHAKA = timezone(timedelta(hours=6))


def ts(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S") + "+06:00"


def dt(h: int, m: int = 0, s: int = 0, day: int = 10) -> datetime:
    return datetime(2026, 12, day, h, m, s, tzinfo=DHAKA)


def ctx(event: dict[str, Any], history: list[dict[str, Any]] | None = None,
        balance: int | None = None, fraud: frozenset[str] = frozenset()) -> FactContext:
    return FactContext(event, tuple(history or ()), balance, fraud)


# ====================================================================
# 1. INC features where the current event does NOT qualify
# ====================================================================
# INC features from PDF: f.agents_90m (MFS), f.card_max_120m (CARD),
#   f.cp_senders_30m / f.senders_15m / f.senders_to_cp_60m (TRANSFER),
#   f.out_sum_30m_inc (OUT).

def _transfer(ts_str: str, **overrides) -> dict[str, Any]:
    e = {
        "type": "TRANSFER", "ts": ts_str,
        "account_id": "A", "customer": {"id": "C", "home_geo": "Dhaka", "avg_monthly_out": 100},
        "amount": 10, "rail": "NPSB", "device_id": "D",
        "counterparty": {"account_id": "P", "bank": "B", "name": "N", "first_seen": None},
    }
    e.update(overrides)
    return e


def _card(ts_str: str, **overrides) -> dict[str, Any]:
    e = {
        "type": "CARD_TXN", "ts": ts_str,
        "account_id": "A", "customer": {"id": "C", "home_geo": "Dhaka", "avg_monthly_out": 100},
        "amount": 10, "card_id": "K",
        "merchant": {"id": "m", "category": "c", "country": "BD"},
        "entry_mode": "ONLINE",
    }
    e.update(overrides)
    return e


def _mfs(ts_str: str, **overrides) -> dict[str, Any]:
    e = {
        "type": "MFS_CASHOUT", "ts": ts_str,
        "account_id": "A", "customer": {"id": "C", "home_geo": "Dhaka", "avg_monthly_out": 100},
        "amount": 10, "agent_id": "AG", "geo": "Dhaka",
    }
    e.update(overrides)
    return e


def _login(ts_str: str, **overrides) -> dict[str, Any]:
    e = {
        "type": "LOGIN", "ts": ts_str,
        "customer": {"id": "C", "home_geo": "Dhaka", "avg_monthly_out": 100},
        "device_id": "D", "geo": "Dhaka", "success": True,
    }
    e.update(overrides)
    return e


def test_inc_agents_90m_current_wrong_type() -> None:
    # Current is TRANSFER (not MFS_CASHOUT); INC doesn't apply -> 0 from empty past.
    cur = _transfer(ts(dt(22)), account_id="A")
    assert resolve_fact("f.agents_90m", ctx(cur)) == 0


def test_inc_card_max_120m_current_wrong_type() -> None:
    # Current is TRANSFER (has no card_id) -> missing current key -> None.
    cur = _transfer(ts(dt(22)))
    assert resolve_fact("f.card_max_120m", ctx(cur)) is None
    # Current is MFS_CASHOUT (wrong type, has no card_id either) -> None.
    cur2 = _mfs(ts(dt(22)))
    assert resolve_fact("f.card_max_120m", ctx(cur2)) is None


def test_inc_cp_senders_30m_current_wrong_type() -> None:
    # Current is CARD_TXN -> has no counterparty.account_id -> None.
    cur = _card(ts(dt(22)))
    assert resolve_fact("f.cp_senders_30m", ctx(cur)) is None


def test_inc_out_sum_30m_inc_current_wrong_type() -> None:
    # Current LOGIN is not in OUT; LOGIN has no account_id -> None.
    cur = _login(ts(dt(22)))
    assert resolve_fact("f.out_sum_30m_inc", ctx(cur)) is None


def test_inc_senders_15m_current_qualifies_vs_not() -> None:
    cur_tr = _transfer(ts(dt(22)), account_id="A1")
    # No history, current qualifies as a TRANSFER to payee P -> distinct {A1} = 1.
    assert resolve_fact("f.senders_15m", ctx(cur_tr)) == 1
    # If we make current not a TRANSFER (BILL_PAY has no counterparty): None.
    cur_bill = {"type": "BILL_PAY", "ts": ts(dt(22)), "account_id": "A1",
                "customer": {"id": "C", "home_geo": "Dhaka", "avg_monthly_out": 100},
                "amount": 10, "biller_category": "water"}
    assert resolve_fact("f.senders_15m", ctx(cur_bill)) is None


# ====================================================================
# 2. Distinct with mixed types: "1" vs 1 vs True should all differ
# ====================================================================
def test_distinct_mixed_types() -> None:
    t = dt(22)
    # Three TRANSFERs to the same payee P from account_ids of different
    # Python types. The current event is also a TRANSFER to P.
    h = [
        _transfer(ts(t - timedelta(minutes=1)), account_id="1", counterparty={"account_id": "P", "bank": "B", "name": "N", "first_seen": None}),
        _transfer(ts(t - timedelta(minutes=2)), account_id=1,   counterparty={"account_id": "P", "bank": "B", "name": "N", "first_seen": None}),
        _transfer(ts(t - timedelta(minutes=3)), account_id=True, counterparty={"account_id": "P", "bank": "B", "name": "N", "first_seen": None}),
    ]
    cur = _transfer(ts(t), account_id="A", counterparty={"account_id": "P", "bank": "B", "name": "N", "first_seen": None})
    # payers_60m is past-only; expected distinct count across ("1" str, 1 int, True bool, "A" str) = 4.
    # Wait: current is excluded for payers_60m; past = {"1","1-int",True} = 3 distinct.
    assert resolve_fact("f.payers_60m", ctx(cur, h)) == 3

    # senders_15m is INC: includes current sender "A" -> 4 distinct.
    assert resolve_fact("f.senders_15m", ctx(cur, h)) == 4


# ====================================================================
# 3. Other-entity history sharing timestamps must not leak across keys
# ====================================================================
def test_other_entities_sharing_timestamp() -> None:
    t = dt(22)
    # Three TRANSFERs at the same ts, same payee, different senders.
    tsx = ts(t - timedelta(minutes=5))
    h = [
        _transfer(tsx, account_id="SENDER1", counterparty={"account_id": "P", "bank": "B", "name": "N", "first_seen": None}),
        _transfer(tsx, account_id="SENDER2", counterparty={"account_id": "P", "bank": "B", "name": "N", "first_seen": None}),
        _transfer(tsx, account_id="SENDER3", counterparty={"account_id": "DIFFERENT", "bank": "B", "name": "N", "first_seen": None}),
    ]
    cur = _transfer(ts(t), account_id="A", counterparty={"account_id": "P", "bank": "B", "name": "N", "first_seen": None})
    # payers_60m counts distinct senders to payee "P" only -> 2 (SENDER1, SENDER2).
    assert resolve_fact("f.payers_60m", ctx(cur, h)) == 2

    # out_sum_60m sums OUT on account "A" only -> history senders have
    # account_id != "A" -> sum 0.
    assert resolve_fact("f.out_sum_60m", ctx(cur, h)) == 0


# ====================================================================
# 4. Decision/outcome of past events is NOT a filter: declined, held,
#    frozen or insufficient-funds attempts must still count.
# ====================================================================
def test_history_decisions_do_not_filter() -> None:
    t = dt(22)
    # Earlier TRANSFERs that would have been declined/held/frozen in prod.
    # Our aggregator doesn't look at decision; these dicts are opaque.
    h = [
        _transfer(ts(t - timedelta(minutes=5)), account_id="A", amount=10, _decision="DECLINE"),
        _transfer(ts(t - timedelta(minutes=4)), account_id="A", amount=20, _decision="HOLD"),
        _transfer(ts(t - timedelta(minutes=3)), account_id="A", amount=30, _decision="DECLINE_INSUFFICIENT"),
        _transfer(ts(t - timedelta(minutes=2)), account_id="A", amount=40, _frozen=True),
    ]
    cur = _transfer(ts(t), account_id="A")
    assert resolve_fact("f.out_count_30m", ctx(cur, h)) == 4
    assert resolve_fact("f.out_sum_60m", ctx(cur, h)) == 100


# ====================================================================
# 5. Non-money / lifecycle events in history must never cause errors
#    and never leak into type-filtered features.
# ====================================================================
def test_non_money_events_in_history_are_benign() -> None:
    t = dt(22)
    h = [
        {"type": "SESSION_START", "ts": ts(t - timedelta(minutes=30)), "config": {}},
        {"type": "RULES_UPDATE",  "ts": ts(t - timedelta(minutes=29)), "rules": {}},
        {"type": "ANALYST_VERDICT", "ts": ts(t - timedelta(minutes=28)), "ref_seq": 1, "verdict": "LEGIT"},
        {"type": "SESSION_END", "ts": ts(t - timedelta(minutes=1))},
    ]
    cur = _transfer(ts(t), account_id="A")
    # All features that iterate history must return their empty value.
    assert resolve_fact("f.out_count_30m", ctx(cur, h)) == 0
    assert resolve_fact("f.failed_logins_45m", ctx(cur, h)) == 0
    assert resolve_fact("f.last_memo", ctx(cur, h)) is None
    assert resolve_fact("f.mins_since_sim_swap", ctx(cur, h)) is None


# ====================================================================
# 6. Window exactly at night_start: past.ts == t - W*60s is INCLUDED
# ====================================================================
def test_window_boundary_at_night_start() -> None:
    # PDF: "both ends of the window included". The past event is at exactly
    # the lower edge of the 30-minute window.
    night_start = dt(22, 30)
    cur_time = night_start + timedelta(minutes=30)
    past = _transfer(ts(night_start), account_id="A", amount=100)
    cur = _transfer(ts(cur_time), account_id="A")
    assert resolve_fact("f.out_sum_30m", ctx(cur, [past])) == 100
    # One second before night_start -> outside.
    past2 = _transfer(ts(night_start - timedelta(seconds=1)), account_id="A", amount=100)
    assert resolve_fact("f.out_sum_30m", ctx(cur, [past2])) == 0


# ====================================================================
# 7. counterparty.first_seen_days across midnight
# ====================================================================
def test_first_seen_days_across_midnight() -> None:
    # Current event at 00:10 on Dec 11; first_seen is Dec 10.
    cur = _transfer(ts(datetime(2026, 12, 11, 0, 10, tzinfo=DHAKA)),
                    counterparty={"account_id": "P", "bank": "B", "name": "N",
                                  "first_seen": "2026-12-10"})
    assert resolve_fact("counterparty.first_seen_days", ctx(cur)) == 1
    # Same calendar day -> 0.
    cur_same = _transfer(ts(datetime(2026, 12, 11, 23, 0, tzinfo=DHAKA)),
                         counterparty={"account_id": "P", "bank": "B", "name": "N",
                                       "first_seen": "2026-12-11"})
    assert resolve_fact("counterparty.first_seen_days", ctx(cur_same)) == 0


# ====================================================================
# 8. Arbitrary-precision integers (> 2**63)
# ====================================================================
def test_large_ints_above_2_to_63() -> None:
    big = (1 << 70) + 123        # ~ 1.18e21
    bigger = (1 << 80) - 7
    t = dt(22)
    h = [
        _transfer(ts(t - timedelta(minutes=1)), account_id="A", amount=big),
        _transfer(ts(t - timedelta(minutes=2)), account_id="A", amount=bigger),
    ]
    cur = _transfer(ts(t), account_id="A", amount=big)
    assert resolve_fact("f.out_sum_30m", ctx(cur, h)) == big + bigger
    assert resolve_fact("f.tr_max_60m", ctx(cur, h)) == bigger
    # INC sum includes current.
    assert resolve_fact("f.out_sum_30m_inc", ctx(cur, h)) == big + bigger + big
    # amount_pct_of_monthly_avg with huge amount, avg=0:
    cur_pct = _transfer(ts(t), amount=big)
    cur_pct["customer"]["avg_monthly_out"] = 0
    assert resolve_fact("txn.amount_pct_of_monthly_avg", ctx(cur_pct)) == big * 100


# ====================================================================
# 9. Fuzz: resolve_fact never raises on any keyword, across all 15 types
# ====================================================================
EVENT_TYPES = (
    "LOGIN", "DEVICE_CHANGE", "SIM_SWAP", "PASSWORD_RESET",
    "BENEFICIARY_ADD", "TRANSFER", "MFS_CASHOUT", "CARD_TXN",
    "BILL_PAY", "SALARY_CREDIT", "REMITTANCE_IN", "ANALYST_VERDICT",
    "SESSION_START", "SESSION_END", "RULES_UPDATE",
)


def _event_of_type(t: str, ts_str: str) -> dict[str, Any]:
    base = {"type": t, "ts": ts_str,
            "customer": {"id": "C", "home_geo": "Dhaka", "avg_monthly_out": 100}}
    # Give every potentially-useful key so missing-current-key path is
    # not the dominant outcome; resolver must still not raise.
    base.update({
        "account_id": "A", "device_id": "D", "card_id": "K",
        "agent_id": "AG", "geo": "Dhaka", "rail": "NPSB",
        "memo": None, "amount": 1, "success": False,
        "merchant": {"id": "m", "category": "c", "country": "BD"},
        "entry_mode": "ONLINE", "biller_category": "water",
        "source": "X", "source_country": "AE",
        "old_device_id": "old", "new_device_id": "new", "method": "SMS_OTP",
        "counterparty": {"account_id": "P", "bank": "B", "name": "N", "first_seen": None},
        "beneficiary": {"account_id": "P", "bank": "B", "name": "N"},
        "ref_seq": 1, "verdict": "LEGIT",
    })
    return base


def _random_keyword(rng: random.Random) -> str:
    # Mix: junk strings, close-to-real, weird unicode, empty, overlong.
    kinds = ["junk", "near", "unicode", "empty", "long", "dotted"]
    k = rng.choice(kinds)
    if k == "empty":
        return ""
    if k == "unicode":
        return rng.choice(["হিসাব", "رصيد", "計算", "💥"]) + "." + rng.choice(["x", "y", "amount"])
    if k == "long":
        return "f." + "".join(rng.choices(string.ascii_letters, k=200))
    if k == "near":
        base = rng.choice([
            "f.out_count_60m", "event.Amount", "event.customer.Id",
            "counterparty.is_New", "f.OUT_SUM_30M", "txn.HOUR",
        ])
        return base
    if k == "dotted":
        n = rng.randint(1, 6)
        parts = [''.join(rng.choices(string.ascii_lowercase, k=rng.randint(1, 8))) for _ in range(n)]
        return ".".join(parts)
    # junk
    return ''.join(rng.choices(string.ascii_letters + string.digits + "._-", k=rng.randint(1, 40)))


def test_resolve_fact_never_raises_fuzz() -> None:
    rng = random.Random(42)
    keywords = list(KEYWORDS.keys()) + [_random_keyword(rng) for _ in range(1000)]
    for et in EVENT_TYPES:
        cur = _event_of_type(et, ts(dt(22)))
        c = ctx(cur)
        for kw in keywords:
            # Must not raise and must return a valid JSON-ish scalar / None.
            v = resolve_fact(kw, c)
            assert v is None or isinstance(v, (int, bool, str))


def test_is_known_fact_never_raises_fuzz() -> None:
    rng = random.Random(7)
    for _ in range(1000):
        kw = _random_keyword(rng)
        v = is_known_fact(kw)
        assert isinstance(v, bool)
