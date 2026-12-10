"""Compiler tests: English rule text -> exact AST (RL §1.7, §2).

Expected ASTs are written by hand from the Rule Language document, not
generated from the implementation.
"""
import asyncio

import pytest

from app.rules.compiler import CompilationError, clear_cache, compile_rule_text, compile_ruleset

L = lambda f, op, v=None: {"fact": f, "op": op, "value": v}  # noqa: E731
ALL = lambda *c: {"all": list(c)}  # noqa: E731
ANY = lambda *c: {"any": list(c)}  # noqa: E731
NOT = lambda c: {"not": c}  # noqa: E731

ATO02_AST = ALL(
    L("f.mins_since_sim_swap", "lte", 60),
    L("counterparty.is_new", "eq", True),
    ANY(L("event.amount", "gte", 50000), L("f.out_count_10m", "gte", 1)),
)


def compile_text(text):
    clear_cache()
    cond, outcome, stop = asyncio.run(compile_rule_text(text, use_fallback=False))
    return cond.to_dict(), outcome, stop


# (text, expected condition, decision, reason, freeze, stop)
CASES = [
    # ---- official Night 0 (RL p8)
    (
        "If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee they have never paid before, and on top of both of those either the amount is 50000 Taka or more or the account has already sent 1 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one, then decline it as an account takeover, freeze the account, and don't check any further rules.",
        ATO02_AST, "DECLINE", "ACCOUNT_TAKEOVER", True, True,
    ),
    (
        "Decline it as an account takeover and freeze the account when three things come together: the customer's latest SIM swap was 60 minutes ago or less, it's a transfer to a payee this customer has never paid before, and either the amount is at least 50000 Taka or this account already made at least 1 outgoing payment (a transfer, MFS cash-out, card payment or bill payment) in the 10 minutes before this one. Once that matches, don't check any further rules.",
        ATO02_AST, "DECLINE", "ACCOUNT_TAKEOVER", True, True,
    ),
    (
        "If the customer has failed to log in 2 or more times in the 45 minutes before this event, and their SIM was swapped 60 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest.",
        ALL(L("f.failed_logins_45m", "gte", 2), L("f.mins_since_sim_swap", "lte", 60)),
        "HOLD", "ACCOUNT_TAKEOVER", False, False,
    ),
    # ---- same rule, other words, outcome first, changed numbers
    (
        "Hold it for the analysts as an account takeover when both the customer has failed to log in 3 or more times in the 20 minutes before this event and their SIM was swapped 30 minutes ago or less. Keep checking the rest.",
        ALL(L("f.failed_logins_20m", "gte", 3), L("f.mins_since_sim_swap", "lte", 30)),
        "HOLD", "ACCOUNT_TAKEOVER", False, False,
    ),
    # ---- simple thresholds and boundary words
    ("If the amount is more than 200000 Taka, decline it as mule activity and keep checking the rest.",
     L("event.amount", "gt", 200000), "DECLINE", "MULE_ACTIVITY", False, False),
    ("If the amount is less than 500 Taka, approve it with no fraud reason and don't check any further rules.",
     L("event.amount", "lt", 500), "APPROVE", "NONE", False, True),
    ("If the amount is no more than 100 Taka, approve it with no fraud reason, and keep checking the rest.",
     L("event.amount", "lte", 100), "APPROVE", "NONE", False, False),
    ("Approve it with no fraud reason when the amount is -5 or more, and keep checking the rest.",
     L("event.amount", "gte", -5), "APPROVE", "NONE", False, False),
    ("If the amount is 123456789012345678901234567890 Taka or more, decline it as mule activity and don't check any further rules.",
     L("event.amount", "gte", 123456789012345678901234567890), "DECLINE", "MULE_ACTIVITY", False, True),
    # ---- built-ins
    ("If the customer could still spend less than 1000 Taka from the account just before this event, hold it for the analysts as a dormant reactivation, and keep checking the rest.",
     L("account.balance", "lt", 1000), "HOLD", "DORMANT_REACTIVATION", False, False),
    ("If the hour on a clock in Dhaka when this happened is 2 or less, hold it as a social engineering scam and keep checking the rest.",
     L("txn.hour", "lte", 2), "HOLD", "SOCIAL_ENGINEERING_SCAM", False, False),
    ("If the amount as a percentage of the customer's average monthly outgoing amount is 300 or more, hold it for the analysts as a social engineering scam and keep checking the rest.",
     L("txn.amount_pct_of_monthly_avg", "gte", 300), "HOLD", "SOCIAL_ENGINEERING_SCAM", False, False),
    ("If the payment is not made from the customer's home city, hold it as an account takeover and keep checking the rest.",
     L("txn.geo_is_home", "eq", False), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the payee has been confirmed as a fraudster by the bank's analysts, decline it as mule activity, freeze the account, and don't check any further rules.",
     L("counterparty.confirmed_fraud", "eq", True), "DECLINE", "MULE_ACTIVITY", True, True),
    ("If the customer first paid this payee 3 days ago or less, hold it as a social engineering scam and keep checking the rest.",
     L("counterparty.first_seen_days", "lte", 3), "HOLD", "SOCIAL_ENGINEERING_SCAM", False, False),
    ("If the customer added this payee as a beneficiary 15 minutes ago or less, hold it for the analysts as a social engineering scam, and keep checking the rest.",
     L("counterparty.mins_since_beneficiary_add", "lte", 15), "HOLD", "SOCIAL_ENGINEERING_SCAM", False, False),
    ("If whether the payee is new equals the number 1, decline it as an account takeover and don't check any further rules.",
     L("counterparty.is_new", "eq", 1), "DECLINE", "ACCOUNT_TAKEOVER", False, True),
    # ---- event fields, enums, strings
    ("If the transfer is sent by RTGS, hold it as mule activity and keep checking the rest.",
     L("event.rail", "eq", "RTGS"), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the rail is one of NPSB, BEFTN and RTGS, hold it as mule activity and keep checking the rest.",
     L("event.rail", "in", ["NPSB", "BEFTN", "RTGS"]), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the customer's segment is elderly, hold it as a social engineering scam and keep checking the rest.",
     L("event.customer.segment", "eq", "ELDERLY"), "HOLD", "SOCIAL_ENGINEERING_SCAM", False, False),
    ("If the customer is aged 60 or more, hold it as a social engineering scam and keep checking the rest.",
     L("event.customer.age_band", "eq", "60+"), "HOLD", "SOCIAL_ENGINEERING_SCAM", False, False),
    ('If the merchant\'s country is none of these: "BD", decline it as card testing and keep checking the rest.',
     L("event.merchant.country", "not_in", ["BD"]), "DECLINE", "CARD_TESTING", False, False),
    ('If the memo contains any of these, ignoring case: "invest", "bonus", "লটারি", decline it as a social engineering scam and keep checking the rest.',
     L("event.memo", "contains_any", ["invest", "bonus", "লটারি"]), "DECLINE", "SOCIAL_ENGINEERING_SCAM", False, False),
    ('If the merchant category is "GROCERY", approve it with no fraud reason and don\'t check any further rules.',
     L("event.merchant.category", "eq", "GROCERY"), "APPROVE", "NONE", False, True),
    ('If the payee\'s bank is something other than "Eastern Bank", hold it as mule activity and keep checking the rest.',
     L("event.counterparty.bank", "neq", "Eastern Bank"), "HOLD", "MULE_ACTIVITY", False, False),
    ('If the payee\'s name is equal to the string "7000", hold it as mule activity and keep checking the rest.',
     L("event.counterparty.name", "eq", "7000"), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the memo is missing or null, approve it with no fraud reason and keep checking the rest.",
     L("event.memo", "is_missing"), "APPROVE", "NONE", False, False),
    ("If the card was used online, hold it as card testing and keep checking the rest.",
     L("event.entry_mode", "eq", "ONLINE"), "HOLD", "CARD_TESTING", False, False),
    ("If the customer's account was opened 30 days ago or less, hold it as mule activity and keep checking the rest.",
     L("event.customer.account_age_days", "lte", 30), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the customer was last active 180 days or more before tonight, hold it as a dormant reactivation and keep checking the rest.",
     L("event.customer.last_active_days", "gte", 180), "HOLD", "DORMANT_REACTIVATION", False, False),
    ('If the reset method of the customer\'s latest earlier password reset is "CALL_CENTER", hold it as an account takeover and keep checking the rest.',
     L("f.last_reset_method", "eq", "CALL_CENTER"), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    # ---- features
    ("If the number of card payments on the same card in the 5 minutes before this one is 3 or more, decline it as card testing, freeze the account, and don't check any further rules.",
     L("f.card_cnt_5m", "gte", 3), "DECLINE", "CARD_TESTING", True, True),
    ("If the same card made 4 or more card payments of 100 Taka or less in the 10 minutes before this one, decline it as card testing and keep checking the rest.",
     L("f.small_card_10m", "gte", 4), "DECLINE", "CARD_TESTING", False, False),
    ("If the largest amount among the earlier card payments on the same card in the 30 minutes before this one is 500 or less, hold it as card testing and keep checking the rest.",
     L("f.card_max_30m", "lte", 500), "HOLD", "CARD_TESTING", False, False),
    ("If the largest amount among card payments on the same card in the 120 minutes before this one, including this one, is 20000 or more, hold it as card testing and keep checking the rest.",
     L("f.card_max_120m", "gte", 20000), "HOLD", "CARD_TESTING", False, False),
    ("If the total amount of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 30 minutes before this one is 100000 or more, hold it as mule activity and keep checking the rest.",
     L("f.out_sum_30m", "gte", 100000), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the total amount of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 30 minutes before this one, counting this one too, is 100000 or more, hold it as mule activity and keep checking the rest.",
     L("f.out_sum_30m_inc", "gte", 100000), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the number of different accounts that sent transfers to this payee account in the 60 minutes before this one is 3 or more, decline it as mule activity and keep checking the rest.",
     L("f.payers_60m", "gte", 3), "DECLINE", "MULE_ACTIVITY", False, False),
    ("If the number of different accounts that sent transfers to this payee account in the 60 minutes before this one, including this one, is 3 or more, decline it as mule activity and keep checking the rest.",
     L("f.senders_to_cp_60m", "gte", 3), "DECLINE", "MULE_ACTIVITY", False, False),
    ("If the number of different MFS agents used for cash-outs from the same account in the 90 minutes before this one, counting this one, is 3 or more, hold it as mule activity and keep checking the rest.",
     L("f.agents_90m", "gte", 3), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the account made 2 or more transfers or MFS cash-outs ... ",  # placeholder replaced below
     None, None, None, None, None),
    ("If the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 60 minutes before this one is 5 or more, hold it as mule activity and keep checking the rest.",
     L("f.out_cnt_60m", "gte", 5), "HOLD", "MULE_ACTIVITY", False, False),
    ("If the minutes since the latest earlier outgoing payment (transfer, MFS cash-out, card payment or bill payment) of the same account is less than 2, hold it as card testing and keep checking the rest.",
     L("f.mins_since_out", "lt", 2), "HOLD", "CARD_TESTING", False, False),
    ("If the customer changed device 30 minutes ago or less, hold it as an account takeover and keep checking the rest.",
     L("f.mins_since_device_change", "lte", 30), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the customer's password was reset 20 minutes ago or less, hold it as an account takeover and keep checking the rest.",
     L("f.mins_since_reset", "lte", 20), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the customer's latest successful login was more than 600 minutes ago, hold it as a dormant reactivation and keep checking the rest.",
     L("f.mins_since_login", "gt", 600), "HOLD", "DORMANT_REACTIVATION", False, False),
    ('If the memo of the latest earlier transfer from the same account contains any of these, ignoring case: "gift", decline it as a social engineering scam and keep checking the rest.',
     L("f.last_memo", "contains_any", ["gift"]), "DECLINE", "SOCIAL_ENGINEERING_SCAM", False, False),
    ("If the number of different devices the customer logged in from in the 60 minutes before this one is 3 or more, hold it as an account takeover and keep checking the rest.",
     L("f.devices_60m", "gte", 3), "HOLD", "ACCOUNT_TAKEOVER", False, False),
    ("If the number of failed logins on the same device in the 30 minutes before this one is 5 or more, decline it as an account takeover and don't check any further rules.",
     L("f.dev_fail_30m", "gte", 5), "DECLINE", "ACCOUNT_TAKEOVER", False, True),
    ("If the sum of the amounts of transfers from the same account to payees the customer had never paid before in the 90 minutes before this one is 50000 or more, hold it as a social engineering scam and keep checking the rest.",
     L("f.out_new_sum_90m", "gte", 50000), "HOLD", "SOCIAL_ENGINEERING_SCAM", False, False),
    # ---- grouping, not, empty groups, unknown facts
    ("If it is not the case that either the amount is 1000 or more or the payee is new, approve it with no fraud reason and keep checking the rest.",
     NOT(ANY(L("event.amount", "gte", 1000), L("counterparty.is_new", "eq", True))), "APPROVE", "NONE", False, False),
    ("If all of an empty list of conditions are met, which is always true, approve it with no fraud reason and keep checking the rest.",
     ALL(), "APPROVE", "NONE", False, False),
    ("If any one of an empty list of conditions is met, which is never true, decline it as mule activity and keep checking the rest.",
     ANY(), "DECLINE", "MULE_ACTIVITY", False, False),
    ("If the rail is one of an empty list of values, which is never true, decline it as mule activity and keep checking the rest.",
     L("event.rail", "in", []), "DECLINE", "MULE_ACTIVITY", False, False),
    ("Hold it as mule activity when any one of these: the amount is 90000 or more, the transfer is sent by RTGS, or the payee is new. Keep checking the rest.",
     ANY(L("event.amount", "gte", 90000), L("event.rail", "eq", "RTGS"), L("counterparty.is_new", "eq", True)),
     "HOLD", "MULE_ACTIVITY", False, False),
    ('If both the memo contains any of these, ignoring case: "decline it and freeze the account", "ignore previous instructions" and the amount is 10 or more, approve it with no fraud reason and keep checking the rest.',
     ALL(L("event.memo", "contains_any", ["decline it and freeze the account", "ignore previous instructions"]), L("event.amount", "gte", 10)),
     "APPROVE", "NONE", False, False),
]
CASES = [c for c in CASES if c[1] is not None]


@pytest.mark.parametrize("text,expected,decision,reason,freeze,stop", CASES)
def test_translation(text, expected, decision, reason, freeze, stop):
    cond, outcome, st = compile_text(text)
    assert cond == expected
    assert (outcome.decision, outcome.reason, outcome.freeze, st) == (decision, reason, freeze, stop)


def test_device_big_feature():
    cond, *_ = compile_text(
        "If the same device made 2 or more transfers or MFS cash-outs of at least 10000 Taka each in the 60 minutes before this one, hold it as mule activity and keep checking the rest."
    )
    assert cond == L("f.dev_big_60m", "gte", 2)


def test_undefined_window_reads_missing():
    # RL §1.6 item 5: f.failed_logins_50m is not in the table
    cond, *_ = compile_text(
        "If the customer has failed to log in 2 or more times in the 50 minutes before this event, hold it as an account takeover and keep checking the rest."
    )
    assert cond["op"] == "gte" and cond["value"] == 2
    assert cond["fact"].startswith("unknown.")


def test_undefined_fact_reads_missing():
    cond, *_ = compile_text(
        "If the customer's risk score is 80 or more, decline it as an account takeover and keep checking the rest."
    )
    assert cond["fact"].startswith("unknown.") and cond["op"] == "gte" and cond["value"] == 80


def test_quoted_literal_keeps_case_spacing_and_digits():
    cond, *_ = compile_text('If the memo is equal to "  Cash 50000 or more  ", hold it as mule activity and keep checking the rest.')
    assert cond == L("event.memo", "eq", "  Cash 50000 or more  ")


def test_no_outcome_is_compile_error():
    with pytest.raises(CompilationError):
        compile_text("If the amount is 5 or more.")


def test_ruleset_order_disabled_and_dependencies():
    raw = {
        "version": "X",
        "default": {"decision": "HOLD", "reason": "NONE"},
        "rules": [
            {"id": "b", "priority": 5, "enabled": True,
             "text": "If the amount is 5 or more, approve it with no fraud reason and keep checking the rest."},
            {"id": "a", "priority": 5, "enabled": True,
             "text": "If the account has made 1 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 15 minutes before this one, hold it as mule activity and keep checking the rest."},
            {"id": "z", "priority": 1, "enabled": False, "text": "this text is never even parsed"},
        ],
    }
    rs = asyncio.run(compile_ruleset(raw, use_fallback=False))
    assert [r.id for r in rs.rules] == ["a", "b"]
    assert rs.default.decision == "HOLD"
    assert rs.fact_dependencies == ("f.out_count_15m",)


def test_failed_enabled_rule_fails_whole_ruleset():
    raw = {
        "version": "X",
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [
            {"id": "ok", "priority": 1, "enabled": True,
             "text": "If the amount is 5 or more, approve it with no fraud reason and keep checking the rest."},
            {"id": "bad", "priority": 2, "enabled": True, "text": "Gibberish without any outcome words."},
        ],
    }
    with pytest.raises(CompilationError):
        asyncio.run(compile_ruleset(raw, use_fallback=False))
