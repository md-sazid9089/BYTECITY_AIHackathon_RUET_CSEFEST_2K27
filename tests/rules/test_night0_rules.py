"""Night 0 (P-03) rules through the real compiler + evaluator.

Facts at seq 6 are supplied by hand from the spec (RL p8, PS §8); this is a
T2-only check, not the integration replay (that belongs to the lead).
"""
import asyncio

from app.rules.compiler import compile_ruleset
from app.rules.evaluator import evaluate_rules

R1 = {
    "version": "R-1",
    "default": {"decision": "APPROVE", "reason": "NONE"},
    "rules": [{
        "id": "R-ATO-02", "priority": 10, "enabled": True,
        "text": "If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee they have never paid before, and on top of both of those either the amount is 50000 Taka or more or the account has already sent 1 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one, then decline it as an account takeover, freeze the account, and don't check any further rules.",
    }],
}
R2 = {
    "version": "R-2",
    "default": {"decision": "APPROVE", "reason": "NONE"},
    "rules": [
        {"id": "R-ATO-02", "priority": 10, "enabled": True,
         "text": "Decline it as an account takeover and freeze the account when three things come together: the customer's latest SIM swap was 60 minutes ago or less, it's a transfer to a payee this customer has never paid before, and either the amount is at least 50000 Taka or this account already made at least 1 outgoing payment (a transfer, MFS cash-out, card payment or bill payment) in the 10 minutes before this one. Once that matches, don't check any further rules."},
        {"id": "R-ATO-03", "priority": 20, "enabled": True,
         "text": "If the customer has failed to log in 2 or more times in the 45 minutes before this event, and their SIM was swapped 60 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest."},
    ],
}

SEQ6_FACTS = {
    "event.amount": 15000,
    "f.mins_since_sim_swap": 15,
    "counterparty.is_new": True,
    "f.out_count_10m": 0,
    "f.failed_logins_45m": 2,
}


def test_r1_and_r2_compile():
    r1 = asyncio.run(compile_ruleset(R1, use_fallback=False))
    r2 = asyncio.run(compile_ruleset(R2, use_fallback=False))
    assert [r.id for r in r1.rules] == ["R-ATO-02"]
    assert [r.id for r in r2.rules] == ["R-ATO-02", "R-ATO-03"]
    assert r1.rules[0].when == r2.rules[0].when  # same rule, two wordings
    assert r1.rules[0].then == r2.rules[0].then and r1.rules[0].stop == r2.rules[0].stop


def test_seq6_decision_and_facts():
    r2 = asyncio.run(compile_ruleset(R2, use_fallback=False))
    res = evaluate_rules(r2, SEQ6_FACTS.get)
    assert res.decision == "HOLD"
    assert res.reason_codes == ["ACCOUNT_TAKEOVER"]
    assert res.matched_rules == ["R-ATO-03"]
    assert res.freeze_requested is False
    assert res.facts == {
        "f.mins_since_sim_swap": 15,
        "counterparty.is_new": True,
        "f.out_count_10m": 0,
        "f.failed_logins_45m": 2,
    }
