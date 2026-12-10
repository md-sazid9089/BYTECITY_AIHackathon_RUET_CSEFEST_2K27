"""Keyword table knowledge used by the compiler for grounding (RL §2).

This module only *describes* keywords so English phrases can be linked to
exactly one of them.  It never computes a fact: values come from the T3 fact
resolver through the evaluator's callback.
"""
from __future__ import annotations

from dataclasses import dataclass

OUT_TYPES = frozenset({"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"})

EVENT_TYPES = (
    "SESSION_START",
    "SESSION_END",
    "RULES_UPDATE",
    "LOGIN",
    "DEVICE_CHANGE",
    "SIM_SWAP",
    "PASSWORD_RESET",
    "BENEFICIARY_ADD",
    "TRANSFER",
    "MFS_CASHOUT",
    "CARD_TXN",
    "BILL_PAY",
    "SALARY_CREDIT",
    "REMITTANCE_IN",
    "ANALYST_VERDICT",
)

# --------------------------------------------------------------- event paths (36)
EVENT_PATHS = frozenset(
    {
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
    }
)

# --------------------------------------------------------------- built-ins (8)
BUILTINS = frozenset(
    {
        "account.balance",
        "txn.hour",
        "txn.geo_is_home",
        "txn.amount_pct_of_monthly_avg",
        "counterparty.is_new",
        "counterparty.first_seen_days",
        "counterparty.confirmed_fraud",
        "counterparty.mins_since_beneficiary_add",
    }
)


# --------------------------------------------------------------- features (49)
@dataclass(frozen=True)
class FeatureSpec:
    name: str
    agg: str  # count | sum | max | distinct | latest | since
    types: frozenset
    key: str  # account | customer | card | device | payee
    window: int | None  # minutes; None = whole earlier night
    filter: str | None = None  # failed | success | big10000 | small100 | newpayee
    inc: bool = False  # current event counts if it qualifies
    field: str | None = None  # what distinct/latest reads: agent|sender|customer|device|memo|method|new_device


def _f(*a, **k) -> FeatureSpec:
    return FeatureSpec(*a, **k)


_T = frozenset
FEATURES: tuple[FeatureSpec, ...] = (
    _f("f.agents_90m", "distinct", _T({"MFS_CASHOUT"}), "account", 90, inc=True, field="agent"),
    _f("f.bills_20m", "count", _T({"BILL_PAY"}), "account", 20),
    _f("f.card_30m", "count", _T({"CARD_TXN"}), "card", 30),
    _f("f.card_cnt_5m", "count", _T({"CARD_TXN"}), "card", 5),
    _f("f.card_count_10m", "count", _T({"CARD_TXN"}), "card", 10),
    _f("f.card_max_120m", "max", _T({"CARD_TXN"}), "card", 120, inc=True),
    _f("f.card_max_30m", "max", _T({"CARD_TXN"}), "card", 30),
    _f("f.card_txn_15m", "count", _T({"CARD_TXN"}), "card", 15),
    _f("f.cash_count_60m", "count", _T({"MFS_CASHOUT"}), "customer", 60),
    _f("f.cash_max_45m", "max", _T({"MFS_CASHOUT"}), "account", 45),
    _f("f.cashouts_10m", "count", _T({"MFS_CASHOUT"}), "account", 10),
    _f("f.cp_senders_30m", "distinct", _T({"TRANSFER"}), "payee", 30, inc=True, field="sender"),
    _f("f.cust_amt_60m", "sum", _T({"TRANSFER", "LOGIN"}), "customer", 60),
    _f("f.dev_big_60m", "count", _T({"TRANSFER", "MFS_CASHOUT"}), "device", 60, filter="big10000"),
    _f("f.dev_fail_30m", "count", _T({"LOGIN"}), "device", 30, filter="failed"),
    _f("f.dev_people_60m", "distinct", _T({"LOGIN", "TRANSFER"}), "device", 60, field="customer"),
    _f("f.devices_60m", "distinct", _T({"LOGIN"}), "customer", 60, field="device"),
    _f("f.failed_25m", "count", _T({"LOGIN"}), "customer", 25, filter="failed"),
    _f("f.failed_logins_20m", "count", _T({"LOGIN"}), "customer", 20, filter="failed"),
    _f("f.failed_logins_30m", "count", _T({"LOGIN"}), "customer", 30, filter="failed"),
    _f("f.failed_logins_45m", "count", _T({"LOGIN"}), "customer", 45, filter="failed"),
    _f("f.failed_logins_60m", "count", _T({"LOGIN"}), "customer", 60, filter="failed"),
    _f("f.last_memo", "latest", _T({"TRANSFER"}), "account", None, field="memo"),
    _f("f.last_out_memo", "latest", _T({"TRANSFER", "MFS_CASHOUT"}), "account", None, field="memo"),
    _f("f.last_reset_method", "latest", _T({"PASSWORD_RESET"}), "customer", None, field="method"),
    _f("f.mins_since_device_change", "since", _T({"DEVICE_CHANGE"}), "customer", None),
    _f("f.mins_since_fail", "since", _T({"LOGIN"}), "customer", None, filter="failed"),
    _f("f.mins_since_login", "since", _T({"LOGIN"}), "customer", None, filter="success"),
    _f("f.mins_since_out", "since", OUT_TYPES, "account", None),
    _f("f.mins_since_reset", "since", _T({"PASSWORD_RESET"}), "customer", None),
    _f("f.mins_since_sim_swap", "since", _T({"SIM_SWAP"}), "customer", None),
    _f("f.new_device", "latest", _T({"DEVICE_CHANGE"}), "customer", None, field="new_device"),
    _f("f.out_cnt_60m", "count", OUT_TYPES, "account", 60),
    _f("f.out_count_10m", "count", OUT_TYPES, "account", 10),
    _f("f.out_count_15m", "count", OUT_TYPES, "account", 15),
    _f("f.out_count_20m", "count", OUT_TYPES, "account", 20),
    _f("f.out_count_25m", "count", OUT_TYPES, "account", 25),
    _f("f.out_count_30m", "count", OUT_TYPES, "account", 30),
    _f("f.out_new_sum_90m", "sum", _T({"TRANSFER"}), "account", 90, filter="newpayee"),
    _f("f.out_sum_30m_inc", "sum", OUT_TYPES, "account", 30, inc=True),
    _f("f.out_sum_15m", "sum", OUT_TYPES, "account", 15),
    _f("f.out_sum_30m", "sum", OUT_TYPES, "account", 30),
    _f("f.out_sum_60m", "sum", OUT_TYPES, "account", 60),
    _f("f.out_sum_90m", "sum", OUT_TYPES, "account", 90),
    _f("f.payers_60m", "distinct", _T({"TRANSFER"}), "payee", 60, field="sender"),
    _f("f.senders_15m", "distinct", _T({"TRANSFER"}), "payee", 15, inc=True, field="sender"),
    _f("f.senders_to_cp_60m", "distinct", _T({"TRANSFER"}), "payee", 60, inc=True, field="sender"),
    _f("f.small_card_10m", "count", _T({"CARD_TXN"}), "card", 10, filter="small100"),
    _f("f.tr_max_60m", "max", _T({"TRANSFER"}), "account", 60),
)
FEATURE_NAMES = frozenset(f.name for f in FEATURES)
assert len(FEATURES) == 49 == len(FEATURE_NAMES)

# Facts that are echoed in responses: known built-ins and features only.
ECHOABLE_FACTS = BUILTINS | FEATURE_NAMES
KNOWN_FACTS = EVENT_PATHS | ECHOABLE_FACTS

# Prefix for names the table does not define.  They always resolve missing
# and are never echoed (PS §8.2: such names are not graded).
UNKNOWN_PREFIX = "unknown."


def is_known_fact(name: str) -> bool:
    return name in KNOWN_FACTS


def is_echoable(name: str) -> bool:
    return name in ECHOABLE_FACTS


# --------------------------------------------------------------- enums
ENUM_VALUES: dict[str, tuple[str, ...]] = {
    "event.customer.segment": ("STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"),
    "event.customer.age_band": ("18-25", "26-35", "36-45", "46-59", "60+"),
    "event.rail": ("NPSB", "BEFTN", "RTGS", "INTERNAL"),
    "event.entry_mode": ("ONLINE", "POS"),
    "event.verdict": ("FRAUD", "LEGIT"),
    "event.type": EVENT_TYPES,
}

# Plain-English names of event types (RL §2, "Plain name" column) plus
# common inflections.  Longest first matters when matching.
EVENT_TYPE_WORDS: tuple[tuple[str, str], ...] = (
    (r"incoming remittances?|remittances? in|remittances?", "REMITTANCE_IN"),
    (r"salary credits?|salary payments?|salar(?:y|ies)", "SALARY_CREDIT"),
    (r"analyst verdicts?|verdicts?", "ANALYST_VERDICT"),
    (r"beneficiary adds?|beneficiary additions?", "BENEFICIARY_ADD"),
    (r"password resets?", "PASSWORD_RESET"),
    (r"device changes?", "DEVICE_CHANGE"),
    (r"sim swaps?|sim card swaps?|sim replacements?", "SIM_SWAP"),
    (r"mfs cash-? ?outs?|cash-? ?outs?", "MFS_CASHOUT"),
    (r"card payments?|card transactions?", "CARD_TXN"),
    (r"bill payments?", "BILL_PAY"),
    (r"transfers?", "TRANSFER"),
    (r"log-? ?ins?|log-? ?in attempts?", "LOGIN"),
)

DECISION_WORDS = {"approve": "APPROVE", "hold": "HOLD", "decline": "DECLINE"}
REASON_PHRASES: tuple[tuple[str, str], ...] = (
    (r"account takeovers?", "ACCOUNT_TAKEOVER"),
    (r"mule activity|money mule activity|mule", "MULE_ACTIVITY"),
    (r"social engineering scams?|social engineering", "SOCIAL_ENGINEERING_SCAM"),
    (r"card testing", "CARD_TESTING"),
    (r"dormant reactivations?|dormant account reactivation", "DORMANT_REACTIVATION"),
    (r"no fraud reason|no reason|without a fraud reason|without any fraud reason", "NONE"),
)

# Compact grammar summary handed to the optional model fallback.
def keyword_digest() -> str:
    lines = ["EVENT PATHS: " + ", ".join(sorted(EVENT_PATHS))]
    lines.append("BUILT-INS: " + ", ".join(sorted(BUILTINS)))
    for f in FEATURES:
        win = f"{f.window}m window" if f.window is not None else "whole earlier night"
        bits = [f.agg, "/".join(sorted(f.types)), f"same {f.key}", win]
        if f.filter:
            bits.append(f"filter={f.filter}")
        if f.field:
            bits.append(f"of={f.field}")
        bits.append("current counts" if f.inc else "current excluded")
        lines.append(f"{f.name}: " + ", ".join(bits))
    return "\n".join(lines)
