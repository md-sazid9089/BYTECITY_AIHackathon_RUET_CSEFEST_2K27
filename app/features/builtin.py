"""The 8 built-in facts.

All functions are pure and never mutate ctx. Each returns None when the
built-in is not applicable to the current event type.
"""
from __future__ import annotations

from datetime import date

from app.contracts import FactContext
from app.features.aggregations import (
    OUT_TYPES,
    _int_amount,
    get_path,
    parse_ts,
    ts_seconds,
)


_GEO_CARRYING_OUT = frozenset({"TRANSFER", "MFS_CASHOUT"})


def account_balance(ctx: FactContext) -> int | None:
    if ctx.event.get("type") in OUT_TYPES:
        return ctx.available_balance
    return None


def txn_hour(ctx: FactContext) -> int | None:
    if ctx.event.get("type") not in OUT_TYPES:
        return None
    ts = ctx.event.get("ts")
    if not isinstance(ts, str):
        return None
    return parse_ts(ts).hour


def txn_geo_is_home(ctx: FactContext) -> bool | None:
    if ctx.event.get("type") not in _GEO_CARRYING_OUT:
        return None
    geo = ctx.event.get("geo")
    home = get_path(ctx.event, "customer.home_geo")
    if geo is None or home is None:
        return None
    # Exact string equality; no trim/normalize.
    return geo == home


def txn_amount_pct_of_monthly_avg(ctx: FactContext) -> int | None:
    if ctx.event.get("type") not in OUT_TYPES:
        return None
    amt = _int_amount(ctx.event)
    if amt is None:
        return None
    avg = get_path(ctx.event, "customer.avg_monthly_out")
    if isinstance(avg, bool) or not isinstance(avg, int):
        avg = 0
    return amt * 100 // max(1, avg)


def counterparty_is_new(ctx: FactContext) -> bool | None:
    if ctx.event.get("type") != "TRANSFER":
        return None
    return get_path(ctx.event, "counterparty.first_seen") is None


def counterparty_first_seen_days(ctx: FactContext) -> int | None:
    if ctx.event.get("type") != "TRANSFER":
        return None
    fs = get_path(ctx.event, "counterparty.first_seen")
    if fs is None or not isinstance(fs, str):
        return None
    ts = ctx.event.get("ts")
    if not isinstance(ts, str):
        return None
    try:
        fs_date = date.fromisoformat(fs)
    except ValueError:
        return None
    event_date = parse_ts(ts).date()
    return (event_date - fs_date).days


def counterparty_confirmed_fraud(ctx: FactContext) -> bool | None:
    if ctx.event.get("type") != "TRANSFER":
        return None
    cp = get_path(ctx.event, "counterparty.account_id")
    if cp is None:
        return False
    return cp in ctx.confirmed_fraud_payees


def counterparty_mins_since_beneficiary_add(ctx: FactContext) -> int | None:
    if ctx.event.get("type") != "TRANSFER":
        return None
    cust = get_path(ctx.event, "customer.id")
    cp = get_path(ctx.event, "counterparty.account_id")
    if cust is None or cp is None:
        return None
    ts = ctx.event.get("ts")
    if not isinstance(ts, str):
        return None
    cur_sec = ts_seconds(ts)
    # Latest earlier BENEFICIARY_ADD, same customer.id, matching beneficiary.account_id.
    latest_sec: int | None = None
    for past in ctx.history:
        if past.get("type") != "BENEFICIARY_ADD":
            continue
        if get_path(past, "customer.id") != cust:
            continue
        if get_path(past, "beneficiary.account_id") != cp:
            continue
        pts = past.get("ts")
        if not isinstance(pts, str):
            continue
        # history is seq-ordered; take the last one, no earlier search needed.
        latest_sec = ts_seconds(pts)
    if latest_sec is None:
        return None
    return (cur_sec - latest_sec) // 60


BUILTIN_FNS = {
    "account.balance": account_balance,
    "txn.hour": txn_hour,
    "txn.geo_is_home": txn_geo_is_home,
    "txn.amount_pct_of_monthly_avg": txn_amount_pct_of_monthly_avg,
    "counterparty.is_new": counterparty_is_new,
    "counterparty.first_seen_days": counterparty_first_seen_days,
    "counterparty.confirmed_fraud": counterparty_confirmed_fraud,
    "counterparty.mins_since_beneficiary_add": counterparty_mins_since_beneficiary_add,
}
