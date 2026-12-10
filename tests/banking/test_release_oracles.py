from copy import deepcopy
from itertools import product
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.banking.test_validation import make_event


@pytest.fixture(autouse=True)
def disable_live_provider(monkeypatch):
    monkeypatch.setenv("NIGHT_WATCH_LLM", "0")

def event(session_id, event_type, seq, **fields):
    return {**make_event(event_type), "session_id": session_id, "seq": seq, **fields}


def ruleset(version, *texts):
    return {
        "version": version,
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [
            {"id": f"R-{i}", "priority": i * 10, "enabled": True, "text": text}
            for i, text in enumerate(texts, start=1)
        ],
    }


def start(client, session_id, rules):
    payload = event(session_id, "SESSION_START", 1)
    payload["config"]["rules"] = rules
    payload["config"]["hold_capacity_per_hour"] = 5
    assert_ack(client.post("/decide", json=payload))


def assert_ack(response):
    assert response.status_code == 200
    assert response.json() == {
        "decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": [],
    }


def assert_money(response, *, decision, reasons, matches, balance, facts):
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body.pop("explanation"), str)
    assert body == {
        "decision": decision, "reason_codes": reasons, "matched_rules": matches,
        "actions": [], "balance_after": balance, "facts": facts,
    }


def test_internal_target_is_different_and_invalid_delivery_never_enters_history():
    session_id = uuid4().hex
    with TestClient(create_app()) as client:
        start(client, session_id, ruleset("start"))
        payment = event(session_id, "TRANSFER", 2, amount=40, rail="INTERNAL")
        payment["counterparty"]["account_id"] = "A-1"
        for _ in range(2):
            invalid = client.post("/decide", json=payment)
            assert invalid.status_code == 400
            assert invalid.json() == {"error": "INVALID_FIELD"}

        corrected = deepcopy(payment)
        corrected["counterparty"]["account_id"] = "A-2"
        approved = client.post("/decide", json=corrected)
        assert_money(approved, decision="APPROVE", reasons=["NONE"], matches=[],
                     balance=4960, facts={})
        assert client.post("/decide", json=corrected).content == approved.content

        reads_history = ruleset(
            "observe",
            "If the sum of the amounts of outgoing payments (transfers, MFS cash-outs, "
            "card payments or bill payments) of the same account in the 30 minutes before this one, "
            "counting this one, is at least 1000, decline it as mule activity and keep checking the rest.",
        )
        assert_ack(client.post("/decide", json=event(session_id, "RULES_UPDATE", 3, rules=reads_history)))
        assert_money(client.post("/decide", json=event(session_id, "TRANSFER", 4, amount=3)),
                     decision="APPROVE", reasons=["NONE"], matches=[], balance=4957,
                     facts={"f.out_sum_30m_inc": 43})

        recipient = event(session_id, "TRANSFER", 5, account_id="A-2", amount=1)
        recipient["customer"]["id"] = "C-2"
        assert_money(client.post("/decide", json=recipient), decision="APPROVE",
                     reasons=["NONE"], matches=[], balance=5039, facts={"f.out_sum_30m_inc": 1})


@pytest.mark.parametrize(("amount", "rail", "memo"), tuple(product(
    (499, 500, 501), ("RTGS", "NPSB"), (None, "RENT transfer", ""),
)))
def test_novel_nested_english_against_independent_predicates(amount, rail, memo):
    session_id = uuid4().hex
    rules = ruleset(
        "nested",
        'When both the available funds on the account are at least 500 and it is not the case '
        'that either the transfer amount is less than 500 or the memo contains any of these, '
        'ignoring case: "rent", hold it as mule activity and keep checking the rest.',
        'If both the transfer was sent by RTGS and the amount is at least 500, decline it '
        'as an account takeover and don’t check any further rules.',
        'If the account credit score is missing or null, approve it with no fraud reason and keep checking the rest.',
        'If the transfer amount is not equal to the string "500", decline it as mule activity and keep checking the rest.',
    )
    # RL §1.4 makes contains_any false on missing values and neq false on a
    # string/integer mismatch. The first condition is evaluated against 5000
    # available, and the stop rule hides the later unknown-fact match.
    hold = amount >= 500 and (memo is None or "rent" not in memo.lower())
    decline = amount >= 500 and rail == "RTGS"
    matches = (["R-1"] if hold else []) + (["R-2"] if decline else ["R-3"])
    decision = "DECLINE" if decline else "HOLD" if hold else "APPROVE"
    reasons = {
        "DECLINE": ["ACCOUNT_TAKEOVER"],
        "HOLD": ["MULE_ACTIVITY"],
        "APPROVE": ["NONE"],
    }[decision]

    with TestClient(create_app()) as client:
        start(client, session_id, rules)
        result = client.post("/decide", json=event(session_id, "TRANSFER", 2, amount=amount, rail=rail, memo=memo))
        assert_money(result, decision=decision, reasons=reasons, matches=matches,
                     balance=5000 if decline else 5000 - amount, facts={"account.balance": 5000})


def test_real_failed_update_keeps_rules_then_replacement_reads_prior_events():
    session_id = uuid4().hex
    with TestClient(create_app()) as client:
        original = ruleset(
            "shared-version",
            "If the amount is at least 10, decline it as mule activity and keep checking the rest.",
        )
        start(client, session_id, original)
        prior = event(session_id, "TRANSFER", 2, amount=20)
        declined = client.post("/decide", json=prior)
        assert_money(declined, decision="DECLINE", reasons=["MULE_ACTIVITY"], matches=["R-1"],
                     balance=5000, facts={})

        broken = ruleset("shared-version", "This sentence does not contain a rule condition or outcome.")
        failed = event(session_id, "RULES_UPDATE", 3, rules=broken)
        rejection = client.post("/decide", json=failed)
        assert rejection.status_code == 422
        assert rejection.json() == {"error": "COMPILATION_FAILED"}
        assert client.post("/decide", json=failed).content == rejection.content
        assert_money(client.post("/decide", json=event(session_id, "TRANSFER", 4, amount=15)),
                     decision="DECLINE", reasons=["MULE_ACTIVITY"], matches=["R-1"],
                     balance=5000, facts={})

        replacement = ruleset(
            "shared-version",
            "If the sum of the amounts of outgoing payments (transfers, MFS cash-outs, "
            "card payments or bill payments) of the same account in the 30 minutes before this one, "
            "counting this one, is at least 40, hold it for the analysts as mule activity and keep checking the rest.",
        )
        assert_ack(client.post("/decide", json=event(session_id, "RULES_UPDATE", 5, rules=replacement)))
        assert_money(client.post("/decide", json=event(session_id, "TRANSFER", 6, amount=5)),
                     decision="HOLD", reasons=["MULE_ACTIVITY"], matches=["R-1"],
                     balance=4995, facts={"f.out_sum_30m_inc": 40})
        assert client.post("/decide", json=prior).content == declined.content
