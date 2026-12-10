"""Audit the feature registry against the Rule-Language PDF Section 2.

This script hand-transcribes the PDF's keyword table into Python data,
then compares each row against app/features/registry.py and prints a
MATCH/MISMATCH line. Run with:

    python scripts/audit_registry.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.features.registry import (
    BUILTIN_NAMES,
    EVENT_PATHS_SET,
    REGISTRY,
)


OUT = frozenset({"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"})


# ---------- PDF-derived expected values ----------
# agg: count|sum|max|distinct|latest|mins_since
# types: frozenset of event.type values the past event must belong to
# key: dotted path for strict-typed key matching on both current and past
# window_min: int minutes, or None for whole night
# field: distinct/latest field (None otherwise)
# include_current: whether current event counts if it qualifies
# empty_default: 0 for count/sum/distinct; None for max/latest/mins_since
# filter_desc: plain description (semantic only; cross-checked behaviorally)
SPEC: dict[str, dict] = {
    "f.agents_90m":        dict(agg="distinct", types=frozenset({"MFS_CASHOUT"}),           key="account_id",                window_min=90,  field="agent_id",      include_current=True,  empty_default=0,    filter_desc=None),
    "f.bills_20m":         dict(agg="count",    types=frozenset({"BILL_PAY"}),              key="account_id",                window_min=20,  field=None,            include_current=False, empty_default=0,    filter_desc=None),
    "f.card_30m":          dict(agg="count",    types=frozenset({"CARD_TXN"}),              key="card_id",                   window_min=30,  field=None,            include_current=False, empty_default=0,    filter_desc=None),
    "f.card_cnt_5m":       dict(agg="count",    types=frozenset({"CARD_TXN"}),              key="card_id",                   window_min=5,   field=None,            include_current=False, empty_default=0,    filter_desc=None),
    "f.card_count_10m":    dict(agg="count",    types=frozenset({"CARD_TXN"}),              key="card_id",                   window_min=10,  field=None,            include_current=False, empty_default=0,    filter_desc=None),
    "f.card_max_120m":     dict(agg="max",      types=frozenset({"CARD_TXN"}),              key="card_id",                   window_min=120, field=None,            include_current=True,  empty_default=None, filter_desc=None),
    "f.card_max_30m":      dict(agg="max",      types=frozenset({"CARD_TXN"}),              key="card_id",                   window_min=30,  field=None,            include_current=False, empty_default=None, filter_desc=None),
    "f.card_txn_15m":      dict(agg="count",    types=frozenset({"CARD_TXN"}),              key="card_id",                   window_min=15,  field=None,            include_current=False, empty_default=0,    filter_desc=None),
    "f.cash_count_60m":    dict(agg="count",    types=frozenset({"MFS_CASHOUT"}),           key="customer.id",               window_min=60,  field=None,            include_current=False, empty_default=0,    filter_desc=None),
    "f.cash_max_45m":      dict(agg="max",      types=frozenset({"MFS_CASHOUT"}),           key="account_id",                window_min=45,  field=None,            include_current=False, empty_default=None, filter_desc=None),
    "f.cashouts_10m":      dict(agg="count",    types=frozenset({"MFS_CASHOUT"}),           key="account_id",                window_min=10,  field=None,            include_current=False, empty_default=0,    filter_desc=None),
    "f.cp_senders_30m":    dict(agg="distinct", types=frozenset({"TRANSFER"}),              key="counterparty.account_id",   window_min=30,  field="account_id",    include_current=True,  empty_default=0,    filter_desc=None),
    "f.cust_amt_60m":      dict(agg="sum",      types=frozenset({"TRANSFER", "LOGIN"}),     key="customer.id",               window_min=60,  field=None,            include_current=False, empty_default=0,    filter_desc="skip missing amount"),
    "f.dev_big_60m":       dict(agg="count",    types=frozenset({"TRANSFER", "MFS_CASHOUT"}), key="device_id",               window_min=60,  field=None,            include_current=False, empty_default=0,    filter_desc="amount>=10000"),
    "f.dev_fail_30m":      dict(agg="count",    types=frozenset({"LOGIN"}),                 key="device_id",                 window_min=30,  field=None,            include_current=False, empty_default=0,    filter_desc="success=false"),
    "f.dev_people_60m":    dict(agg="distinct", types=frozenset({"LOGIN", "TRANSFER"}),     key="device_id",                 window_min=60,  field="customer.id",   include_current=False, empty_default=0,    filter_desc=None),
    "f.devices_60m":       dict(agg="distinct", types=frozenset({"LOGIN"}),                 key="customer.id",               window_min=60,  field="device_id",     include_current=False, empty_default=0,    filter_desc=None),
    "f.failed_25m":        dict(agg="count",    types=frozenset({"LOGIN"}),                 key="customer.id",               window_min=25,  field=None,            include_current=False, empty_default=0,    filter_desc="success=false"),
    "f.failed_logins_20m": dict(agg="count",    types=frozenset({"LOGIN"}),                 key="customer.id",               window_min=20,  field=None,            include_current=False, empty_default=0,    filter_desc="success=false"),
    "f.failed_logins_30m": dict(agg="count",    types=frozenset({"LOGIN"}),                 key="customer.id",               window_min=30,  field=None,            include_current=False, empty_default=0,    filter_desc="success=false"),
    "f.failed_logins_45m": dict(agg="count",    types=frozenset({"LOGIN"}),                 key="customer.id",               window_min=45,  field=None,            include_current=False, empty_default=0,    filter_desc="success=false"),
    "f.failed_logins_60m": dict(agg="count",    types=frozenset({"LOGIN"}),                 key="customer.id",               window_min=60,  field=None,            include_current=False, empty_default=0,    filter_desc="success=false"),
    "f.last_memo":         dict(agg="latest",   types=frozenset({"TRANSFER"}),              key="account_id",                window_min=None, field="memo",          include_current=False, empty_default=None, filter_desc=None),
    "f.last_out_memo":     dict(agg="latest",   types=frozenset({"TRANSFER", "MFS_CASHOUT"}), key="account_id",              window_min=None, field="memo",          include_current=False, empty_default=None, filter_desc=None),
    "f.last_reset_method": dict(agg="latest",   types=frozenset({"PASSWORD_RESET"}),        key="customer.id",               window_min=None, field="method",        include_current=False, empty_default=None, filter_desc=None),
    "f.mins_since_device_change": dict(agg="mins_since", types=frozenset({"DEVICE_CHANGE"}),       key="customer.id",         window_min=None, field=None,            include_current=False, empty_default=None, filter_desc=None),
    "f.mins_since_fail":   dict(agg="mins_since", types=frozenset({"LOGIN"}),              key="customer.id",               window_min=None, field=None,            include_current=False, empty_default=None, filter_desc="success=false"),
    "f.mins_since_login":  dict(agg="mins_since", types=frozenset({"LOGIN"}),              key="customer.id",               window_min=None, field=None,            include_current=False, empty_default=None, filter_desc="success=true"),
    "f.mins_since_out":    dict(agg="mins_since", types=OUT,                                key="account_id",                window_min=None, field=None,            include_current=False, empty_default=None, filter_desc=None),
    "f.mins_since_reset":  dict(agg="mins_since", types=frozenset({"PASSWORD_RESET"}),     key="customer.id",               window_min=None, field=None,            include_current=False, empty_default=None, filter_desc=None),
    "f.mins_since_sim_swap": dict(agg="mins_since", types=frozenset({"SIM_SWAP"}),         key="customer.id",               window_min=None, field=None,            include_current=False, empty_default=None, filter_desc=None),
    "f.new_device":        dict(agg="latest",   types=frozenset({"DEVICE_CHANGE"}),         key="customer.id",               window_min=None, field="new_device_id", include_current=False, empty_default=None, filter_desc=None),
    "f.out_cnt_60m":       dict(agg="count",    types=OUT,                                  key="account_id",                window_min=60,  field=None,            include_current=False, empty_default=0,    filter_desc=None),
    "f.out_count_10m":     dict(agg="count",    types=OUT,                                  key="account_id",                window_min=10,  field=None,            include_current=False, empty_default=0,    filter_desc=None),
    "f.out_count_15m":     dict(agg="count",    types=OUT,                                  key="account_id",                window_min=15,  field=None,            include_current=False, empty_default=0,    filter_desc=None),
    "f.out_count_20m":     dict(agg="count",    types=OUT,                                  key="account_id",                window_min=20,  field=None,            include_current=False, empty_default=0,    filter_desc=None),
    "f.out_count_25m":     dict(agg="count",    types=OUT,                                  key="account_id",                window_min=25,  field=None,            include_current=False, empty_default=0,    filter_desc=None),
    "f.out_count_30m":     dict(agg="count",    types=OUT,                                  key="account_id",                window_min=30,  field=None,            include_current=False, empty_default=0,    filter_desc=None),
    "f.out_new_sum_90m":   dict(agg="sum",      types=frozenset({"TRANSFER"}),              key="account_id",                window_min=90,  field=None,            include_current=False, empty_default=0,    filter_desc="counterparty.first_seen is null/missing"),
    "f.out_sum_30m_inc":   dict(agg="sum",      types=OUT,                                  key="account_id",                window_min=30,  field=None,            include_current=True,  empty_default=0,    filter_desc=None),
    "f.out_sum_15m":       dict(agg="sum",      types=OUT,                                  key="account_id",                window_min=15,  field=None,            include_current=False, empty_default=0,    filter_desc=None),
    "f.out_sum_30m":       dict(agg="sum",      types=OUT,                                  key="account_id",                window_min=30,  field=None,            include_current=False, empty_default=0,    filter_desc=None),
    "f.out_sum_60m":       dict(agg="sum",      types=OUT,                                  key="account_id",                window_min=60,  field=None,            include_current=False, empty_default=0,    filter_desc=None),
    "f.out_sum_90m":       dict(agg="sum",      types=OUT,                                  key="account_id",                window_min=90,  field=None,            include_current=False, empty_default=0,    filter_desc=None),
    "f.payers_60m":        dict(agg="distinct", types=frozenset({"TRANSFER"}),              key="counterparty.account_id",   window_min=60,  field="account_id",    include_current=False, empty_default=0,    filter_desc=None),
    "f.senders_15m":       dict(agg="distinct", types=frozenset({"TRANSFER"}),              key="counterparty.account_id",   window_min=15,  field="account_id",    include_current=True,  empty_default=0,    filter_desc=None),
    "f.senders_to_cp_60m": dict(agg="distinct", types=frozenset({"TRANSFER"}),              key="counterparty.account_id",   window_min=60,  field="account_id",    include_current=True,  empty_default=0,    filter_desc=None),
    "f.small_card_10m":    dict(agg="count",    types=frozenset({"CARD_TXN"}),              key="card_id",                   window_min=10,  field=None,            include_current=False, empty_default=0,    filter_desc="amount<=100"),
    "f.tr_max_60m":        dict(agg="max",      types=frozenset({"TRANSFER"}),              key="account_id",                window_min=60,  field=None,            include_current=False, empty_default=None, filter_desc=None),
}

# PDF Section 2 - built-in facts
PDF_BUILTINS = frozenset({
    "account.balance",
    "txn.hour",
    "txn.geo_is_home",
    "txn.amount_pct_of_monthly_avg",
    "counterparty.is_new",
    "counterparty.first_seen_days",
    "counterparty.confirmed_fraud",
    "counterparty.mins_since_beneficiary_add",
})

# PDF Section 2 - event fields (pages 10-11, 36 rows)
PDF_EVENT_PATHS = tuple(f"event.{s}" for s in (
    "type", "amount", "account_id",
    "customer.id", "customer.segment", "customer.age_band",
    "customer.account_age_days", "customer.last_active_days",
    "customer.avg_monthly_out", "customer.home_geo",
    "geo", "device_id", "rail", "memo",
    "counterparty.account_id", "counterparty.bank", "counterparty.name", "counterparty.first_seen",
    "agent_id", "card_id",
    "merchant.id", "merchant.category", "merchant.country",
    "entry_mode", "biller_category", "source", "source_country",
    "success", "old_device_id", "new_device_id", "method",
    "beneficiary.account_id", "beneficiary.bank", "beneficiary.name",
    "ref_seq", "verdict",
))


def _fmt(d: dict) -> str:
    parts = [
        f"agg={d['agg']}",
        f"types={sorted(d['types'])}",
        f"key={d['key']}",
        f"win={d['window_min']}",
        f"field={d['field']}",
        f"inc={d['include_current']}",
        f"empty={d['empty_default']}",
    ]
    return " | ".join(parts)


def audit() -> int:
    """Return 0 if everything matches, 1 if any mismatch."""
    mismatches = 0
    print(f"{'keyword':32} {'result':8} {'detail'}")
    print("-" * 80)

    # --- features ---
    for name, expected in SPEC.items():
        spec = REGISTRY.get(name)
        if spec is None:
            print(f"{name:32} MISS    missing from registry")
            mismatches += 1
            continue
        actual = {
            "agg": spec.agg,
            "types": spec.types,
            "key": spec.key,
            "window_min": spec.window_min,
            "field": spec.field,
            "include_current": spec.include_current,
            # default is implied by aggregator; audit informational only:
            "empty_default": expected["empty_default"],
        }
        ok = (
            actual["agg"] == expected["agg"]
            and actual["types"] == expected["types"]
            and actual["key"] == expected["key"]
            and actual["window_min"] == expected["window_min"]
            and actual["field"] == expected["field"]
            and actual["include_current"] == expected["include_current"]
        )
        if ok:
            print(f"{name:32} MATCH")
        else:
            mismatches += 1
            print(f"{name:32} MISMATCH")
            print(f"  PDF:  {_fmt(expected)}")
            print(f"  ours: {_fmt(actual)}")

    # --- built-ins ---
    missing_bi = PDF_BUILTINS - BUILTIN_NAMES
    extra_bi = BUILTIN_NAMES - PDF_BUILTINS
    if not missing_bi and not extra_bi:
        print(f"{'<built-ins>':32} MATCH   8/8 names")
    else:
        mismatches += 1
        print(f"<built-ins>                      MISMATCH  missing={missing_bi} extra={extra_bi}")

    # --- event paths ---
    missing_ep = set(PDF_EVENT_PATHS) - EVENT_PATHS_SET
    extra_ep = EVENT_PATHS_SET - set(PDF_EVENT_PATHS)
    if not missing_ep and not extra_ep:
        print(f"{'<event paths>':32} MATCH   36/36 names")
    else:
        mismatches += 1
        print(f"<event paths>                   MISMATCH  missing={missing_ep} extra={extra_ep}")

    print("-" * 80)
    if mismatches == 0:
        print(f"OK: 49/49 features, 8/8 built-ins, 36/36 event paths match PDF Section 2.")
    else:
        print(f"MISMATCHES: {mismatches}")
    return 0 if mismatches == 0 else 1


if __name__ == "__main__":
    sys.exit(audit())
