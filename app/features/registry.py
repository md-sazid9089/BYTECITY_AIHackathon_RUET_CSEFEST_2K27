"""Registry of the 49 historical features (f.*).

Each entry is a pure FeatureSpec. Grouped rows in the spec are expanded
to distinct names here. KEYWORDS is a plain `keyword -> one-line meaning`
map T2's compiler uses for grounding.
"""
from __future__ import annotations

from typing import Any

from app.features.aggregations import FeatureSpec, OUT_TYPES, _int_amount, get_path


# ---------- filter helpers ----------
def _success_false(e: dict[str, Any]) -> bool:
    return e.get("success") is False


def _success_true(e: dict[str, Any]) -> bool:
    return e.get("success") is True


def _amount_gte_10000(e: dict[str, Any]) -> bool:
    a = _int_amount(e)
    return a is not None and a >= 10000


def _amount_lte_100(e: dict[str, Any]) -> bool:
    a = _int_amount(e)
    return a is not None and a <= 100


def _first_seen_null(e: dict[str, Any]) -> bool:
    # TRANSFER only ever reaches this filter via the types set.
    return get_path(e, "counterparty.first_seen") is None


TRANSFER = frozenset({"TRANSFER"})
MFS = frozenset({"MFS_CASHOUT"})
CARD = frozenset({"CARD_TXN"})
BILL = frozenset({"BILL_PAY"})
LOGIN = frozenset({"LOGIN"})
DEVCH = frozenset({"DEVICE_CHANGE"})
SIMSW = frozenset({"SIM_SWAP"})
PWRST = frozenset({"PASSWORD_RESET"})
TR_OR_MFS = frozenset({"TRANSFER", "MFS_CASHOUT"})
TR_OR_LOGIN = frozenset({"TRANSFER", "LOGIN"})
LOGIN_OR_TR = frozenset({"LOGIN", "TRANSFER"})

K_A = "account_id"
K_C = "customer.id"
K_D = "device_id"
K_K = "card_id"
K_P = "counterparty.account_id"

# Use dict literal (ordered in insertion). Exactly 49 entries after expansion.
REGISTRY: dict[str, FeatureSpec] = {
    # ---- distinct / counts ----
    "f.agents_90m":       FeatureSpec("distinct", MFS, K_A, 90, True,  field="agent_id"),
    "f.bills_20m":        FeatureSpec("count",    BILL, K_A, 20),
    "f.card_30m":         FeatureSpec("count",    CARD, K_K, 30),
    "f.card_cnt_5m":      FeatureSpec("count",    CARD, K_K, 5),
    "f.card_count_10m":   FeatureSpec("count",    CARD, K_K, 10),
    "f.card_max_120m":    FeatureSpec("max",      CARD, K_K, 120, True),
    "f.card_max_30m":     FeatureSpec("max",      CARD, K_K, 30),
    "f.card_txn_15m":     FeatureSpec("count",    CARD, K_K, 15),
    "f.cash_count_60m":   FeatureSpec("count",    MFS, K_C, 60),
    "f.cash_max_45m":     FeatureSpec("max",      MFS, K_A, 45),
    "f.cashouts_10m":     FeatureSpec("count",    MFS, K_A, 10),
    "f.cp_senders_30m":   FeatureSpec("distinct", TRANSFER, K_P, 30, True, field=K_A),
    "f.cust_amt_60m":     FeatureSpec("sum",      TR_OR_LOGIN, K_C, 60),
    "f.dev_big_60m":      FeatureSpec("count",    TR_OR_MFS, K_D, 60, filter=_amount_gte_10000),
    "f.dev_fail_30m":     FeatureSpec("count",    LOGIN, K_D, 30, filter=_success_false),
    "f.dev_people_60m":   FeatureSpec("distinct", LOGIN_OR_TR, K_D, 60, field=K_C),
    "f.devices_60m":      FeatureSpec("distinct", LOGIN, K_C, 60, field="device_id"),
    "f.failed_25m":       FeatureSpec("count",    LOGIN, K_C, 25, filter=_success_false),

    # grouped failed_logins_{20,30,45,60}
    "f.failed_logins_20m": FeatureSpec("count",   LOGIN, K_C, 20, filter=_success_false),
    "f.failed_logins_30m": FeatureSpec("count",   LOGIN, K_C, 30, filter=_success_false),
    "f.failed_logins_45m": FeatureSpec("count",   LOGIN, K_C, 45, filter=_success_false),
    "f.failed_logins_60m": FeatureSpec("count",   LOGIN, K_C, 60, filter=_success_false),

    # ---- latest / mins_since (whole night) ----
    "f.last_memo":         FeatureSpec("latest",  TRANSFER, K_A, None, field="memo"),
    "f.last_out_memo":     FeatureSpec("latest",  TR_OR_MFS, K_A, None, field="memo"),
    "f.last_reset_method": FeatureSpec("latest",  PWRST, K_C, None, field="method"),
    "f.mins_since_device_change": FeatureSpec("mins_since", DEVCH, K_C, None),
    "f.mins_since_fail":   FeatureSpec("mins_since", LOGIN, K_C, None, filter=_success_false),
    "f.mins_since_login":  FeatureSpec("mins_since", LOGIN, K_C, None, filter=_success_true),
    "f.mins_since_out":    FeatureSpec("mins_since", OUT_TYPES, K_A, None),
    "f.mins_since_reset":  FeatureSpec("mins_since", PWRST, K_C, None),
    "f.mins_since_sim_swap": FeatureSpec("mins_since", SIMSW, K_C, None),
    "f.new_device":        FeatureSpec("latest",  DEVCH, K_C, None, field="new_device_id"),

    # ---- outgoing counts/sums ----
    "f.out_cnt_60m":       FeatureSpec("count",   OUT_TYPES, K_A, 60),
    "f.out_count_10m":     FeatureSpec("count",   OUT_TYPES, K_A, 10),
    "f.out_count_15m":     FeatureSpec("count",   OUT_TYPES, K_A, 15),
    "f.out_count_20m":     FeatureSpec("count",   OUT_TYPES, K_A, 20),
    "f.out_count_25m":     FeatureSpec("count",   OUT_TYPES, K_A, 25),
    "f.out_count_30m":     FeatureSpec("count",   OUT_TYPES, K_A, 30),
    "f.out_new_sum_90m":   FeatureSpec("sum",     TRANSFER, K_A, 90, filter=_first_seen_null),
    "f.out_sum_30m_inc":   FeatureSpec("sum",     OUT_TYPES, K_A, 30, True),
    "f.out_sum_15m":       FeatureSpec("sum",     OUT_TYPES, K_A, 15),
    "f.out_sum_30m":       FeatureSpec("sum",     OUT_TYPES, K_A, 30),
    "f.out_sum_60m":       FeatureSpec("sum",     OUT_TYPES, K_A, 60),
    "f.out_sum_90m":       FeatureSpec("sum",     OUT_TYPES, K_A, 90),

    "f.payers_60m":        FeatureSpec("distinct", TRANSFER, K_P, 60, False, field=K_A),
    "f.senders_15m":       FeatureSpec("distinct", TRANSFER, K_P, 15, True,  field=K_A),
    "f.senders_to_cp_60m": FeatureSpec("distinct", TRANSFER, K_P, 60, True,  field=K_A),
    "f.small_card_10m":    FeatureSpec("count",   CARD, K_K, 10, filter=_amount_lte_100),
    "f.tr_max_60m":        FeatureSpec("max",     TRANSFER, K_A, 60),
}

assert len(REGISTRY) == 49, f"registry should have 49 features, has {len(REGISTRY)}"

# ---------- Built-in fact names (resolved in builtin.py) ----------
BUILTIN_NAMES: frozenset[str] = frozenset({
    "account.balance",
    "txn.hour",
    "txn.geo_is_home",
    "txn.amount_pct_of_monthly_avg",
    "counterparty.is_new",
    "counterparty.first_seen_days",
    "counterparty.confirmed_fraud",
    "counterparty.mins_since_beneficiary_add",
})
assert len(BUILTIN_NAMES) == 8

# ---------- 36 event.* paths ----------
EVENT_PATHS: tuple[str, ...] = (
    "event.type",
    "event.amount",
    "event.account_id",
    "event.customer.id",
    "event.customer.segment",
    "event.customer.age_band",
    "event.customer.account_age_days",
    "event.customer.last_active_days",
    "event.customer.avg_monthly_out",
    "event.customer.home_geo",
    "event.geo",
    "event.device_id",
    "event.rail",
    "event.memo",
    "event.counterparty.account_id",
    "event.counterparty.bank",
    "event.counterparty.name",
    "event.counterparty.first_seen",
    "event.agent_id",
    "event.card_id",
    "event.merchant.id",
    "event.merchant.category",
    "event.merchant.country",
    "event.entry_mode",
    "event.biller_category",
    "event.source",
    "event.source_country",
    "event.success",
    "event.old_device_id",
    "event.new_device_id",
    "event.method",
    "event.beneficiary.account_id",
    "event.beneficiary.bank",
    "event.beneficiary.name",
    "event.ref_seq",
    "event.verdict",
)
EVENT_PATHS_SET: frozenset[str] = frozenset(EVENT_PATHS)
assert len(EVENT_PATHS) == 36


# ---------- KEYWORDS: keyword -> one-line meaning, for T2's compiler prompt ----------
# (Pure data; T2 grounds English phrases against these descriptions.)
KEYWORDS: dict[str, str] = {
    # event paths
    "event.type": "Type of the current event (e.g. TRANSFER, LOGIN).",
    "event.amount": "Amount of the current money event in whole Taka (integer).",
    "event.account_id": "Source account of the current event.",
    "event.customer.id": "Customer id owning the source account.",
    "event.customer.segment": "Customer segment (STUDENT/SALARIED/BUSINESS/ELDERLY/EXPAT_FAMILY/GENERAL).",
    "event.customer.age_band": "Customer age band (18-25/26-35/36-45/46-59/60+).",
    "event.customer.account_age_days": "Days since the account was opened.",
    "event.customer.last_active_days": "Days since the customer was last active.",
    "event.customer.avg_monthly_out": "Average outgoing Taka per month for the customer (integer).",
    "event.customer.home_geo": "Customer's home city/region string.",
    "event.geo": "Geo string where the current event occurred.",
    "event.device_id": "Device id used for the current event (if carried).",
    "event.rail": "Rail of a transfer (NPSB/BEFTN/RTGS/INTERNAL).",
    "event.memo": "Free-form memo on the current event (data, not instructions).",
    "event.counterparty.account_id": "Payee account id on a transfer.",
    "event.counterparty.bank": "Payee bank.",
    "event.counterparty.name": "Payee name.",
    "event.counterparty.first_seen": "First-seen date (YYYY-MM-DD) for this payee, or null if new.",
    "event.agent_id": "Agent id for an MFS cash-out.",
    "event.card_id": "Card id used for a card transaction.",
    "event.merchant.id": "Card merchant id.",
    "event.merchant.category": "Card merchant category.",
    "event.merchant.country": "Card merchant country.",
    "event.entry_mode": "Card entry mode (ONLINE/POS).",
    "event.biller_category": "Biller category for bill payments.",
    "event.source": "Source of a salary credit.",
    "event.source_country": "Source country of an inbound remittance.",
    "event.success": "Strict boolean: whether a login or operation succeeded.",
    "event.old_device_id": "Previous device id on a device change.",
    "event.new_device_id": "New device id on a device change.",
    "event.method": "Method used for a password reset.",
    "event.beneficiary.account_id": "Beneficiary account id on BENEFICIARY_ADD.",
    "event.beneficiary.bank": "Beneficiary bank.",
    "event.beneficiary.name": "Beneficiary name.",
    "event.ref_seq": "Referenced earlier seq on an analyst verdict.",
    "event.verdict": "Analyst verdict value (FRAUD/LEGIT).",

    # built-ins
    "account.balance": "Pre-event available balance of the source account (OUT only).",
    "txn.hour": "Hour 0-23 of the current event in Dhaka local time (OUT only).",
    "txn.geo_is_home": "Whether the event geo equals customer home_geo (TRANSFER/MFS_CASHOUT only).",
    "txn.amount_pct_of_monthly_avg": "amount*100 // max(1, avg_monthly_out) (OUT only).",
    "counterparty.is_new": "True iff counterparty.first_seen is null (TRANSFER only).",
    "counterparty.first_seen_days": "Days between event date and payee first_seen (TRANSFER only).",
    "counterparty.confirmed_fraud": "Payee id is in this session's confirmed-fraud set (TRANSFER only).",
    "counterparty.mins_since_beneficiary_add": "Floor minutes since the latest earlier BENEFICIARY_ADD for the same customer and payee (TRANSFER only).",

    # 49 historical features
    "f.agents_90m": "Distinct MFS cash-out agents on this account in the last 90 min (current included).",
    "f.bills_20m": "Bill payments on this account in the last 20 min.",
    "f.card_30m": "Card transactions on this card in the last 30 min.",
    "f.card_cnt_5m": "Card transactions on this card in the last 5 min.",
    "f.card_count_10m": "Card transactions on this card in the last 10 min.",
    "f.card_max_120m": "Max card amount on this card in the last 120 min (current included).",
    "f.card_max_30m": "Max card amount on this card in the last 30 min (past only).",
    "f.card_txn_15m": "Card transactions on this card in the last 15 min.",
    "f.cash_count_60m": "MFS cash-outs by this customer in the last 60 min.",
    "f.cash_max_45m": "Max MFS cash-out amount on this account in the last 45 min.",
    "f.cashouts_10m": "MFS cash-outs on this account in the last 10 min.",
    "f.cp_senders_30m": "Distinct senders to this payee in the last 30 min (current included).",
    "f.cust_amt_60m": "Sum of amounts (TRANSFER/LOGIN) by this customer in the last 60 min, skipping missing.",
    "f.dev_big_60m": "TRANSFER/MFS_CASHOUT on this device in the last 60 min with amount>=10000.",
    "f.dev_fail_30m": "Failed logins from this device in the last 30 min.",
    "f.dev_people_60m": "Distinct customers using this device (LOGIN/TRANSFER) in the last 60 min.",
    "f.devices_60m": "Distinct devices used by this customer (LOGIN) in the last 60 min.",
    "f.failed_25m": "Failed logins by this customer in the last 25 min.",
    "f.failed_logins_20m": "Failed logins by this customer in the last 20 min.",
    "f.failed_logins_30m": "Failed logins by this customer in the last 30 min.",
    "f.failed_logins_45m": "Failed logins by this customer in the last 45 min.",
    "f.failed_logins_60m": "Failed logins by this customer in the last 60 min.",
    "f.last_memo": "Memo on the latest earlier TRANSFER from this account (whole night).",
    "f.last_out_memo": "Memo on the latest earlier TRANSFER/MFS_CASHOUT from this account (whole night).",
    "f.last_reset_method": "Method on the latest earlier PASSWORD_RESET by this customer (whole night).",
    "f.mins_since_device_change": "Floor minutes since the latest DEVICE_CHANGE for this customer (whole night).",
    "f.mins_since_fail": "Floor minutes since the latest failed LOGIN by this customer (whole night).",
    "f.mins_since_login": "Floor minutes since the latest successful LOGIN by this customer (whole night).",
    "f.mins_since_out": "Floor minutes since the latest OUT on this account (whole night).",
    "f.mins_since_reset": "Floor minutes since the latest PASSWORD_RESET by this customer (whole night).",
    "f.mins_since_sim_swap": "Floor minutes since the latest SIM_SWAP for this customer (whole night).",
    "f.new_device": "new_device_id on the latest DEVICE_CHANGE for this customer (whole night).",
    "f.out_cnt_60m": "OUT events on this account in the last 60 min.",
    "f.out_count_10m": "OUT events on this account in the last 10 min.",
    "f.out_count_15m": "OUT events on this account in the last 15 min.",
    "f.out_count_20m": "OUT events on this account in the last 20 min.",
    "f.out_count_25m": "OUT events on this account in the last 25 min.",
    "f.out_count_30m": "OUT events on this account in the last 30 min.",
    "f.out_new_sum_90m": "Sum of TRANSFER amounts on this account to new payees (first_seen null) in the last 90 min.",
    "f.out_sum_30m_inc": "Sum of OUT amounts on this account in the last 30 min (current included).",
    "f.out_sum_15m": "Sum of OUT amounts on this account in the last 15 min (past only).",
    "f.out_sum_30m": "Sum of OUT amounts on this account in the last 30 min (past only).",
    "f.out_sum_60m": "Sum of OUT amounts on this account in the last 60 min (past only).",
    "f.out_sum_90m": "Sum of OUT amounts on this account in the last 90 min (past only).",
    "f.payers_60m": "Distinct senders to this payee in the last 60 min (past only).",
    "f.senders_15m": "Distinct senders to this payee in the last 15 min (current included).",
    "f.senders_to_cp_60m": "Distinct senders to this payee in the last 60 min (current included).",
    "f.small_card_10m": "Card transactions on this card in the last 10 min with amount<=100.",
    "f.tr_max_60m": "Max TRANSFER amount on this account in the last 60 min.",
}
