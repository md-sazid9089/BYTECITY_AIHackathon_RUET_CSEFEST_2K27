import asyncio
import sys
from types import ModuleType

import pytest
from fastapi.testclient import TestClient
from httpx2 import ASGITransport, AsyncClient

from app.contracts import RuleResult
from app.main import create_app


def event(seq, kind, *, session="ledger", timestamp=None, **fields):
    ts = timestamp or f"2026-12-10T23:00:{seq:02d}+06:00"
    return {"session_id": session, "seq": seq, "type": kind, "ts": ts, "received_at": ts, **fields}


def start(session="ledger", capacity=1):
    return event(1, "SESSION_START", session=session, config={
        "night_start": "2026-12-10T23:00:01+06:00",
        "night_end": "2026-12-11T05:00:00+06:00",
        "gap_timeout_ms": 1500,
        "hold_capacity_per_hour": capacity,
        "accounts": [
            {"account_id": "A", "customer_id": "C-A", "balance": 100},
            {"account_id": "B", "customer_id": "C-B", "balance": 10},
        ],
        "rules": {"version": "initial", "rules": [], "default": {"decision": "APPROVE", "reason": "NONE"}},
    })


def money(seq, amount, *, source="A", target=None, incoming=False, **fields):
    customer = {
        "id": f"C-{source}", "segment": "GENERAL", "age_band": "26-35", "account_age_days": 1,
        "last_active_days": 0, "avg_monthly_out": 0, "home_geo": "Dhaka",
    }
    if incoming:
        kind, details = "SALARY_CREDIT", {"source": "Employer"}
    elif target:
        kind, details = "TRANSFER", {
            "rail": "INTERNAL", "device_id": "D", "geo": "Dhaka",
            "counterparty": {"account_id": target, "bank": "Byte City Bank", "name": "Payee", "first_seen": None},
        }
    else:
        kind, details = "BILL_PAY", {"biller_category": "ELECTRICITY"}
    return event(seq, kind, customer=customer, account_id=source, amount=amount, **details, **fields)


@pytest.fixture
def rule_engine(monkeypatch):
    state = {"decision": "APPROVE", "freeze": False, "contexts": [], "invalid_fact": False}
    compiler = ModuleType("app.rules.compiler")
    evaluator = ModuleType("app.rules.evaluator")
    resolver = ModuleType("app.features.resolver")

    class CompilationError(Exception):
        pass

    async def compile_ruleset(raw):
        if raw["version"] == "broken":
            raise CompilationError()
        return raw["version"]

    def resolve_fact(keyword, context):
        if keyword == "account.balance":
            state["contexts"].append(context)
            return context.available_balance
        if keyword == "counterparty.confirmed_fraud":
            return context.event["counterparty"]["account_id"] in context.confirmed_fraud_payees
        return None

    def evaluate_rules(_, resolve):
        balance = resolve("account.balance")
        assert resolve("account.balance") == balance
        facts = {"account.balance": balance, "event.amount": 1}
        if state.get("read_fraud"):
            facts["counterparty.confirmed_fraud"] = resolve("counterparty.confirmed_fraud")
            facts["f.missing"] = resolve("f.missing")
        if state["invalid_fact"]:
            facts["f.invalid"] = float("nan")
        return RuleResult(state["decision"], ["MULE_ACTIVITY"], ["R-1"], state["freeze"], facts)

    compiler.CompilationError = CompilationError
    compiler.compile_ruleset = compile_ruleset
    compiler.default_only = lambda raw: raw["default"]
    evaluator.evaluate_rules = evaluate_rules
    resolver.resolve_fact = resolve_fact
    for module in (compiler, evaluator, resolver):
        monkeypatch.setitem(sys.modules, module.__name__, module)
    return state


@pytest.fixture
def client():
    with TestClient(create_app()) as client:
        yield client


def post(client, payload):
    response = client.post("/decide", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def ledger(client):
    return client.app.state.sessions._sessions["ledger"].ledger


def test_exact_funds_and_approved_internal_transfer(client, rule_engine):
    post(client, start())
    transfer = money(2, 100, target="B")
    approved = post(client, transfer)
    assert approved["decision"] == "APPROVE"
    assert approved["balance_after"] == 0
    assert approved["facts"] == {"account.balance": 100}
    assert ledger(client).balances == {"A": 0, "B": 110}
    assert post(client, transfer) == approved
    declined = post(client, money(3, 1))
    assert declined["reason_codes"] == ["INSUFFICIENT_FUNDS"]
    assert declined["balance_after"] == 0
    assert declined["matched_rules"] == declined["actions"] == []
    assert "facts" not in declined
    assert len(rule_engine["contexts"]) == 1
    assert [entry["seq"] for entry in rule_engine["contexts"][0].history] == [1]


def test_freeze_precedes_funds_and_incoming_still_credits(client, rule_engine):
    rule_engine.update(decision="DECLINE", freeze=True)
    post(client, start())
    frozen = post(client, money(2, 10))
    assert frozen["actions"] == [{"type": "FREEZE", "account_id": "A"}]
    assert frozen["balance_after"] == 100
    declined = post(client, money(3, 999))
    assert declined["reason_codes"] == ["ACCOUNT_FROZEN"]
    assert declined["actions"] == declined["matched_rules"] == []
    assert "facts" not in declined
    credit = money(4, 15, incoming=True)
    credited = post(client, credit)
    assert credited["decision"] == "APPROVE"
    assert credited["reason_codes"] == ["NONE"]
    assert credited["balance_after"] == 115
    assert post(client, credit) == credited
    assert "facts" not in credited and len(rule_engine["contexts"]) == 1


@pytest.mark.parametrize(("verdict", "settled"), [
    ("LEGIT", {"A": 70, "B": 40}),
    ("FRAUD", {"A": 100, "B": 10}),
])
def test_internal_hold_settles_once_and_capacity_resets_at_dhaka_midnight(
    client, rule_engine, verdict, settled,
):
    rule_engine.update(decision="HOLD", freeze=True)
    post(client, start())
    transfer = money(2, 30, target="B")
    transfer["received_at"] = "2026-12-11T00:00:03+06:00"
    held = post(client, transfer)
    assert held["decision"] == "HOLD" and held["actions"] == []
    assert ledger(client).balances == {"A": 70, "B": 10}
    settlement = event(3, "ANALYST_VERDICT", ref_seq=2, verdict=verdict)
    post(client, settlement)
    post(client, settlement)
    post(client, event(4, "ANALYST_VERDICT", ref_seq=2, verdict=verdict))
    assert ledger(client).balances == settled
    capped = post(client, money(5, 20, target="B"))
    assert capped["decision"] == "APPROVE"
    assert capped["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"]
    assert capped["matched_rules"] == ["R-1"]
    assert capped["facts"] == {"account.balance": settled["A"]}
    assert ledger(client).balances == {"A": settled["A"] - 20, "B": settled["B"] + 20}
    next_hour = post(client, money(6, 10, timestamp="2026-12-11T00:00:00+06:00"))
    assert next_hour["decision"] == "HOLD"
    assert ledger(client).holds_by_hour == {"2026-12-10T23": 1, "2026-12-11T00": 1}


def test_zero_capacity_and_failed_response_cannot_partially_commit(client, rule_engine):
    rule_engine.update(decision="HOLD", invalid_fact=True)
    post(client, start(capacity=0))
    transfer = money(2, 30, target="B")
    assert client.post("/decide", json=transfer).status_code == 500
    assert ledger(client).balances == {"A": 100, "B": 10}
    assert not ledger(client).holds and not ledger(client).holds_by_hour
    rule_engine["invalid_fact"] = False
    capped = post(client, transfer)
    assert capped["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"]
    assert ledger(client).balances == {"A": 70, "B": 40}
    assert not ledger(client).holds and not ledger(client).holds_by_hour


def test_failed_start_uses_the_supplied_default(client, monkeypatch):
    monkeypatch.setitem(sys.modules, "app.rules.compiler", None)
    payload = start()
    payload["config"]["rules"]["default"] = {"decision": "DECLINE", "reason": "MULE_ACTIVITY"}
    assert client.post("/decide", json=payload).status_code == 422
    result = post(client, money(2, 25))
    assert result["decision"] == "DECLINE"
    assert result["reason_codes"] == ["MULE_ACTIVITY"]
    assert result["balance_after"] == 100 and result["matched_rules"] == []


def test_rush_cannot_overspend_or_debit_another_night(rule_engine):
    async def run():
        app = create_app()
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            for session in ("ledger", "other"):
                assert (await client.post("/decide", json=start(session=session))).status_code == 200
            requests = [money(seq, 10) for seq in reversed(range(2, 32))]
            requests.append(money(2, 10))
            responses = await asyncio.gather(*(client.post("/decide", json=item) for item in requests))
            assert all(response.status_code == 200 for response in responses)
            decisions = [response.json()["decision"] for response in responses[:-1]]
            assert decisions.count("APPROVE") == 10
            assert decisions.count("DECLINE") == 20
            assert responses[-1].content == responses[-2].content
            states = app.state.sessions._sessions
            assert states["ledger"].ledger.balances == {"A": 0, "B": 10}
            assert states["other"].ledger.balances == {"A": 100, "B": 10}
            assert len(rule_engine["contexts"]) == 10

    asyncio.run(run())


def external_transfer(seq, amount, *, source="A", **fields):
    transfer = money(seq, amount, source=source, target="X-payee", **fields)
    transfer["rail"] = "NPSB"
    return transfer


@pytest.mark.parametrize(("decision", "amount"), [
    ("APPROVE", 20), ("DECLINE", 20), ("HOLD", 20), ("DECLINE", 101),
])
def test_fraud_payee_is_session_wide_and_survives_rules_update(client, rule_engine, decision, amount):
    rule_engine.update(decision=decision, read_fraud=True)
    post(client, start())
    original = external_transfer(2, amount)
    before = post(client, original)
    assert before["decision"] == decision
    if amount > 100:
        assert before["reason_codes"] == ["INSUFFICIENT_FUNDS"]
        assert "facts" not in before
    verdict = event(3, "ANALYST_VERDICT", ref_seq=2, verdict="FRAUD")
    ack = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}
    assert post(client, verdict) == post(client, verdict) == ack
    expected = 80 if decision == "APPROVE" else 100
    assert ledger(client).balances == {"A": expected, "B": 10}

    updated = {"version": "updated", "rules": [], "default": {"decision": "APPROVE", "reason": "NONE"}}
    assert post(client, event(4, "RULES_UPDATE", rules=updated)) == ack
    rule_engine["decision"] = "APPROVE"
    current = post(client, external_transfer(5, 2, source="B"))
    assert current["facts"] == {
        "account.balance": 10, "counterparty.confirmed_fraud": True, "f.missing": None,
    }
    assert current["explanation"] and current["balance_after"] == 8
    context = rule_engine["contexts"][-1]
    assert context.confirmed_fraud_payees == frozenset({"X-payee"})
    assert [item["seq"] for item in context.history] == [1, 2, 3, 4]
    assert post(client, original) == before

    post(client, start(session="other"))
    isolated = post(client, external_transfer(2, 2, source="B", session="other"))
    assert isolated["facts"]["counterparty.confirmed_fraud"] is False


def test_conflicting_and_unknown_verdicts_have_no_extra_money_effect(client, rule_engine):
    rule_engine["decision"] = "HOLD"
    initial = start()
    initial["config"]["gap_timeout_ms"] = 0
    post(client, initial)
    post(client, event(3, "ANALYST_VERDICT", ref_seq=2, verdict="FRAUD"))
    post(client, event(4, "ANALYST_VERDICT", ref_seq=5, verdict="FRAUD"))
    post(client, money(5, 30, target="B"))
    post(client, event(6, "ANALYST_VERDICT", ref_seq=5, verdict="LEGIT"))
    post(client, event(7, "ANALYST_VERDICT", ref_seq=5, verdict="FRAUD"))
    post(client, event(8, "ANALYST_VERDICT", ref_seq=1, verdict="FRAUD"))
    post(client, event(9, "ANALYST_VERDICT", ref_seq=99, verdict="FRAUD"))
    session = client.app.state.sessions._sessions["ledger"]
    assert session.ledger.balances == {"A": 70, "B": 40}
    assert session.ledger.holds == {}
    assert session.confirmed_fraud_payees == {"B"}
    assert [item["seq"] for item in session.history] == [1, 3, 4, 5, 6, 7, 8, 9]


def test_failed_start_and_update_keep_default_until_successful_update(client, rule_engine):
    failed_start = start()
    failed_start["config"]["rules"]["version"] = "broken"
    failed_start["config"]["rules"]["default"] = {"decision": "DECLINE", "reason": "MULE_ACTIVITY"}
    failed = client.post("/decide", json=failed_start)
    assert failed.status_code == 422 and failed.content == b'{"error":"COMPILATION_FAILED"}'
    failed_update = event(2, "RULES_UPDATE", rules=start()["config"]["rules"] | {"version": "broken"})
    assert client.post("/decide", json=failed_update).content == failed.content
    default = post(client, money(3, 10))
    assert default["decision"] == "DECLINE" and default["balance_after"] == 100
    assert default["facts"] == {} and default["matched_rules"] == []
    assert rule_engine["contexts"] == []

    post(client, event(4, "RULES_UPDATE", rules=start()["config"]["rules"]))
    assert post(client, money(5, 10))["balance_after"] == 90
    assert [item["seq"] for item in rule_engine["contexts"][-1].history] == [1, 2, 3, 4]
    assert client.post("/decide", json=failed_start).content == failed.content
    assert post(client, money(3, 10)) == default
