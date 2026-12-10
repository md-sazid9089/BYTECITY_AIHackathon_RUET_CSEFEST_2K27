"""Every keyword of the official table (RL §2) said in desk-style English.

Each phrase is written from the keyword's *meaning* column, never from its
code name, and is compiled in two shapes: condition-first and outcome-first.
"""
import asyncio

import pytest

from app.rules.compiler import clear_cache, compile_rule_text
from app.rules.semantics import BUILTINS, EVENT_PATHS, FEATURE_NAMES

OUT = "(transfers, MFS cash-outs, card payments or bill payments)"

# keyword -> (condition phrase, expected op, expected value)
PHRASES = {
    # ---------------------------------------------------------- event fields (36)
    "event.type": ("the event is a card payment", "eq", "CARD_TXN"),
    "event.amount": ("the amount is 500 Taka or more", "gte", 500),
    "event.account_id": ('the customer\'s own account is "A-113"', "eq", "A-113"),
    "event.customer.id": ('the customer is "C-113"', "eq", "C-113"),
    "event.customer.segment": ("the customer's segment is one of students and elderly", "in", ["STUDENT", "ELDERLY"]),
    "event.customer.age_band": ("the customer's age band is 26-35", "eq", "26-35"),
    "event.customer.account_age_days": ("the customer's account was opened less than 90 days ago", "lt", 90),
    "event.customer.last_active_days": ("the customer was last active more than 200 days before tonight", "gt", 200),
    "event.customer.avg_monthly_out": ("the customer's average monthly outgoing amount is less than 5000 Taka", "lt", 5000),
    "event.customer.home_geo": ('the customer\'s home city is "Rajshahi"', "eq", "Rajshahi"),
    "event.geo": ('the place where this event was made is "Dhaka"', "eq", "Dhaka"),
    "event.device_id": ('the device used is "D-1"', "eq", "D-1"),
    "event.rail": ("the transfer rail is BEFTN", "eq", "BEFTN"),
    "event.memo": ('the memo is equal to "rent"', "eq", "rent"),
    "event.counterparty.account_id": ('the payee\'s account is "X-1"', "eq", "X-1"),
    "event.counterparty.bank": ('the payee\'s bank is "City Bank"', "eq", "City Bank"),
    "event.counterparty.name": ('the payee\'s name is "Rakib"', "eq", "Rakib"),
    "event.counterparty.first_seen": ('the date this customer first paid this payee is "2026-01-01"', "eq", "2026-01-01"),
    "event.agent_id": ('the MFS agent who paid the cash out is "AG-9"', "eq", "AG-9"),
    "event.card_id": ('the card used is "K-1"', "eq", "K-1"),
    "event.merchant.id": ('the merchant is "M-1"', "eq", "M-1"),
    "event.merchant.category": ('what the merchant sells is "GROCERY"', "eq", "GROCERY"),
    "event.merchant.country": ('the merchant\'s country is "IN"', "eq", "IN"),
    "event.entry_mode": ("the card was used at a point of sale", "eq", "POS"),
    "event.biller_category": ('the kind of bill is "GAS"', "eq", "GAS"),
    "event.source": ('who paid the salary is "ACME Ltd"', "eq", "ACME Ltd"),
    "event.source_country": ('the country the remittance came from is "AE"', "eq", "AE"),
    "event.success": ("whether the login worked is false", "eq", False),
    "event.old_device_id": ('the old device is "D-0"', "eq", "D-0"),
    "event.new_device_id": ('the new device after the change is "D-2"', "eq", "D-2"),
    "event.method": ('the method used to reset the password is "SMS_OTP"', "eq", "SMS_OTP"),
    "event.beneficiary.account_id": ('the account saved as a payee is "X-9"', "eq", "X-9"),
    "event.beneficiary.bank": ('the saved payee\'s bank is "Prime Bank"', "eq", "Prime Bank"),
    "event.beneficiary.name": ('the saved payee\'s name is "Karim"', "eq", "Karim"),
    "event.ref_seq": ("the seq of the earlier event the verdict is about is 6", "eq", 6),
    "event.verdict": ("the analyst verdict is legit", "eq", "LEGIT"),
    # ---------------------------------------------------------- built-ins (8)
    "account.balance": ("what the customer could still spend from the account just before this event is less than 1000", "lt", 1000),
    "txn.hour": ("the hour a clock in Dhaka showed when the event happened is 3 or less", "lte", 3),
    "txn.geo_is_home": ("the event was made in the customer's home city", "eq", True),
    "txn.amount_pct_of_monthly_avg": ("the amount as a percentage of the customer's average monthly outgoing amount is 300 or more", "gte", 300),
    "counterparty.is_new": ("it's a transfer to a payee this customer has never paid before", "eq", True),
    "counterparty.first_seen_days": ("the number of days ago, on a Dhaka calendar, that the customer first paid this payee is 30 or less", "lte", 30),
    "counterparty.confirmed_fraud": ("the bank's analysts have confirmed this payee as a fraudster", "eq", True),
    "counterparty.mins_since_beneficiary_add": ("the full minutes since this customer last added this payee as a beneficiary is 10 or less", "lte", 10),
    # ---------------------------------------------------------- features (49)
    "f.agents_90m": ("the number of different MFS agents among the MFS cash-outs of the same account in the 90 minutes before this one, counting this one, is 3 or more", "gte", 3),
    "f.bills_20m": ("the number of earlier bill payments of the same account in the 20 minutes before this one is 2 or more", "gte", 2),
    "f.card_30m": ("the number of earlier card payments of the same card in the 30 minutes before this one is 4 or more", "gte", 4),
    "f.card_cnt_5m": ("the number of earlier card payments of the same card in the 5 minutes before this one is 3 or more", "gte", 3),
    "f.card_count_10m": ("the number of earlier card payments of the same card in the 10 minutes before this one is 3 or more", "gte", 3),
    "f.card_max_120m": ("the largest amount among the card payments of the same card in the 120 minutes before this one, including this one, is 20000 or more", "gte", 20000),
    "f.card_max_30m": ("the largest amount among the earlier card payments of the same card in the 30 minutes before this one is 500 or less", "lte", 500),
    "f.card_txn_15m": ("the number of earlier card payments of the same card in the 15 minutes before this one is 5 or more", "gte", 5),
    "f.cash_count_60m": ("the number of earlier MFS cash-outs of the same customer in the 60 minutes before this one is 2 or more", "gte", 2),
    "f.cash_max_45m": ("the largest amount among the earlier MFS cash-outs of the same account in the 45 minutes before this one is 25000 or more", "gte", 25000),
    "f.cashouts_10m": ("the number of earlier MFS cash-outs of the same account in the 10 minutes before this one is 3 or more", "gte", 3),
    "f.cp_senders_30m": ("the number of different sending accounts among the transfers to the same payee account in the 30 minutes before this one, including this one, is 3 or more", "gte", 3),
    "f.cust_amt_60m": ("the sum of the amounts of the earlier transfers or logins of the same customer in the 60 minutes before this one is 70000 or more", "gte", 70000),
    "f.dev_big_60m": ("the number of earlier transfers or MFS cash-outs from the same device whose amount is at least 10000 in the 60 minutes before this one is 2 or more", "gte", 2),
    "f.dev_fail_30m": ("the number of earlier failed logins on the same device in the 30 minutes before this one is 5 or more", "gte", 5),
    "f.dev_people_60m": ("the number of different customers among the earlier logins or transfers on the same device in the 60 minutes before this one is 2 or more", "gte", 2),
    "f.devices_60m": ("the number of different devices among the earlier logins of the same customer in the 60 minutes before this one is 3 or more", "gte", 3),
    "f.failed_25m": ("the number of earlier failed logins of the same customer in the 25 minutes before this one is 1 or more", "gte", 1),
    "f.failed_logins_20m": ("the customer has failed to log in 2 or more times in the 20 minutes before this event", "gte", 2),
    "f.failed_logins_30m": ("the number of earlier failed logins of the same customer in the 30 minutes before this one is 3 or more", "gte", 3),
    "f.failed_logins_45m": ("the customer has failed to log in at least 2 times in the 45 minutes before this event", "gte", 2),
    "f.failed_logins_60m": ("the number of earlier failed logins of the same customer in the 60 minutes before this one is more than 4", "gt", 4),
    "f.last_memo": ('the memo of the latest earlier transfer of the same account is "gift"', "eq", "gift"),
    "f.last_out_memo": ("the memo of the latest earlier transfer or MFS cash-out of the same account is missing or null", "is_missing", None),
    "f.last_reset_method": ('the method of the latest earlier password reset of the same customer is "CALL_CENTER"', "eq", "CALL_CENTER"),
    "f.mins_since_device_change": ("the whole minutes since the latest earlier device change of the same customer is 30 or less", "lte", 30),
    "f.mins_since_fail": ("the whole minutes since the customer's latest earlier failed login is 10 or less", "lte", 10),
    "f.mins_since_login": ("the whole minutes since the customer's latest earlier successful login is more than 600", "gt", 600),
    "f.mins_since_out": (f"the whole minutes since the latest earlier outgoing payment {OUT} of the same account is less than 2", "lt", 2),
    "f.mins_since_reset": ("the minutes since the customer's latest earlier password reset is 20 or less", "lte", 20),
    "f.mins_since_sim_swap": ("the minutes since the customer's latest earlier SIM swap is 60 or less", "lte", 60),
    "f.new_device": ('the new device of the latest earlier device change of the same customer is "D-9"', "eq", "D-9"),
    "f.out_cnt_60m": (f"the number of earlier outgoing payments {OUT} of the same account in the 60 minutes before this one is 5 or more", "gte", 5),
    "f.out_count_10m": (f"the number of earlier outgoing payments {OUT} of the same account in the 10 minutes before this one is 1 or more", "gte", 1),
    "f.out_count_15m": (f"the number of earlier outgoing payments {OUT} of the same account in the 15 minutes before this one is 2 or more", "gte", 2),
    "f.out_count_20m": (f"the account already made at least 3 outgoing payments {OUT} in the 20 minutes before this one", "gte", 3),
    "f.out_count_25m": (f"the number of earlier outgoing payments {OUT} of the same account in the 25 minutes before this one is 4 or more", "gte", 4),
    "f.out_count_30m": (f"the number of earlier outgoing payments {OUT} of the same account in the 30 minutes before this one is less than 6", "lt", 6),
    "f.out_new_sum_90m": ("the sum of the amounts of the earlier transfers of the same account to payees the customer had never paid before in the 90 minutes before this one is 50000 or more", "gte", 50000),
    "f.out_sum_30m_inc": (f"the sum of the amounts of outgoing payments {OUT} of the same account in the 30 minutes before this one, counting this one, is 100000 or more", "gte", 100000),
    "f.out_sum_15m": (f"the sum of the amounts of the earlier outgoing payments {OUT} of the same account in the 15 minutes before this one is 30000 or more", "gte", 30000),
    "f.out_sum_30m": (f"the total amount of the earlier outgoing payments {OUT} of the same account in the 30 minutes before this one is 60000 or more", "gte", 60000),
    "f.out_sum_60m": (f"the sum of the amounts of the earlier outgoing payments {OUT} of the same account in the 60 minutes before this one is 90000 or more", "gte", 90000),
    "f.out_sum_90m": (f"the sum of the amounts of the earlier outgoing payments {OUT} of the same account in the 90 minutes before this one is 150000 or more", "gte", 150000),
    "f.payers_60m": ("the number of different sending accounts among the earlier transfers to the same payee account in the 60 minutes before this one is 3 or more", "gte", 3),
    "f.senders_15m": ("the number of different sending accounts among the transfers to the same payee account in the 15 minutes before this one, including this one, is 4 or more", "gte", 4),
    "f.senders_to_cp_60m": ("the number of different sending accounts among the transfers to the same payee account in the 60 minutes before this one, including this one, is 3 or more", "gte", 3),
    "f.small_card_10m": ("the number of earlier card payments of the same card whose amount is at most 100 in the 10 minutes before this one is 4 or more", "gte", 4),
    "f.tr_max_60m": ("the largest amount among the earlier transfers of the same account in the 60 minutes before this one is more than 40000", "gt", 40000),
}

SHAPES = {
    "condition_first": "If {c}, hold it for the analysts as mule activity, and keep checking the rest.",
    "outcome_first": "Hold it for the analysts as mule activity when {c}. Keep checking the rest.",
}


def test_every_official_keyword_has_a_phrase():
    assert set(PHRASES) == EVENT_PATHS | BUILTINS | FEATURE_NAMES
    assert len(PHRASES) == 93


@pytest.mark.parametrize("shape", sorted(SHAPES))
@pytest.mark.parametrize("keyword", sorted(PHRASES))
def test_keyword_phrase_compiles_to_exact_leaf(keyword, shape):
    phrase, op, value = PHRASES[keyword]
    clear_cache()
    cond, outcome, stop = asyncio.run(compile_rule_text(SHAPES[shape].format(c=phrase), use_fallback=False))
    assert cond.to_dict() == {"fact": keyword, "op": op, "value": value}
    assert (outcome.decision, outcome.reason, outcome.freeze, stop) == ("HOLD", "MULE_ACTIVITY", False, False)


# Near-collisions the handoff calls out (§5.4): same wording, one detail differs.
NEAR = [
    (f"the number of earlier outgoing payments {OUT} of the same account in the 10 minutes before this one is 1 or more", "f.out_count_10m"),
    (f"the sum of the amounts of the earlier outgoing payments {OUT} of the same account in the 15 minutes before this one is 1 or more", "f.out_sum_15m"),
    (f"the number of earlier outgoing payments {OUT} of the same account in the 30 minutes before this one is 1 or more", "f.out_count_30m"),
    (f"the sum of the amounts of the earlier outgoing payments {OUT} of the same account in the 30 minutes before this one is 1 or more", "f.out_sum_30m"),
]


@pytest.mark.parametrize("phrase,keyword", NEAR)
def test_near_collisions_stay_apart(phrase, keyword):
    clear_cache()
    cond, *_ = asyncio.run(compile_rule_text(SHAPES["condition_first"].format(c=phrase), use_fallback=False))
    assert cond.fact == keyword


@pytest.mark.parametrize(
    "phrase",
    [
        f"the number of earlier outgoing payments {OUT} of the same account in the 17 minutes before this one is 1 or more",
        "the number of earlier failed logins of the same customer in the 50 minutes before this one is 1 or more",
        f"the sum of the amounts of the earlier outgoing payments {OUT} of the same account in the 45 minutes before this one is 1 or more",
        f"the number of outgoing payments {OUT} of the same account in the 10 minutes before this one, counting this one, is at least 1",
        "the number of earlier failed logins on the same device in the 45 minutes before this event is at least 1",
        "the largest amount among earlier card payments of the same card in the 120 minutes before this one, excluding this one, is at least 1",
        "the full minutes since the latest earlier SIM swap of the same device is at least 1",
        "the projected account balance after this transaction is at least 1",
        "the minimum account balance across the night is at least 1",
    ],
)
def test_unlisted_fact_is_never_rounded_to_a_real_fact(phrase):
    clear_cache()
    cond, *_ = asyncio.run(compile_rule_text(SHAPES["condition_first"].format(c=phrase), use_fallback=False))
    assert cond.fact.startswith("unknown.")
    assert cond.fact not in FEATURE_NAMES
