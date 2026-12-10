from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from app.engine import Outcome
from app.main import create_app
from app.responses import ACK, NOT_IMPLEMENTED
from app.validation import validate_event

SESSION = "S-test"
TIMESTAMP = "2026-12-10T23:20:00+06:00"
ACCOUNTS = {"A-1": "C-1", "A-2": "C-2"}
RULESET = {"version": "R-test", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": []}

CUSTOMER = {
    "id": "C-1",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 1000,
    "last_active_days": 0,
    "avg_monthly_out": 0,
    "home_geo": "Rajshahi",
}
MONEY = {"customer": CUSTOMER, "account_id": "A-1", "amount": 1500}
PAYEE = {"account_id": "X-test", "bank": "Other Bank", "name": "Test Payee"}
EVENT_FIELDS = {
    "SESSION_START": {"config": {
        "night_start": TIMESTAMP,
        "night_end": "2026-12-11T06:00:00+06:00",
        "hold_capacity_per_hour": 0,
        "gap_timeout_ms": 1500,
        "accounts": [
            {"account_id": account, "customer_id": customer, "balance": 5000}
            for account, customer in ACCOUNTS.items()
        ],
        "rules": RULESET,
    }},
    "SESSION_END": {},
    "RULES_UPDATE": {"rules": RULESET},
    "LOGIN": {"customer": CUSTOMER, "device_id": "D-1", "geo": "Dhaka", "success": False},
    "DEVICE_CHANGE": {"customer": CUSTOMER, "old_device_id": "D-1", "new_device_id": "D-2"},
    "SIM_SWAP": {"customer": CUSTOMER},
    "PASSWORD_RESET": {"customer": CUSTOMER, "device_id": "D-1", "method": "CUSTOM_METHOD"},
    "BENEFICIARY_ADD": {"customer": CUSTOMER, "beneficiary": PAYEE},
    "TRANSFER": {
        **MONEY,
        "rail": "NPSB",
        "device_id": "D-1",
        "geo": "Dhaka",
        "counterparty": {**PAYEE, "first_seen": None},
    },
    "MFS_CASHOUT": {**MONEY, "agent_id": "AG-1", "geo": "Dhaka"},
    "CARD_TXN": {
        **MONEY, "card_id": "CARD-1", "merchant": {"id": "M-1", "category": "GROCERY", "country": "BD"},
        "entry_mode": "POS",
    },
    "BILL_PAY": {**MONEY, "biller_category": "ELECTRICITY"},
    "SALARY_CREDIT": {**MONEY, "source": "Employer"},
    "REMITTANCE_IN": {**MONEY, "source_country": "MV"},
    "ANALYST_VERDICT": {"ref_seq": 99, "verdict": "FRAUD"},
}


def make_event(event_type):
    return {
        "session_id": SESSION,
        "seq": 1 if event_type == "SESSION_START" else 2,
        "type": event_type,
        "ts": TIMESTAMP,
        "received_at": TIMESTAMP,
        **deepcopy(EVENT_FIELDS[event_type]),
    }


@pytest.fixture
def client():
    async def process(event, _, _session):
        return Outcome(ACK if event["type"] == "SESSION_START" else NOT_IMPLEMENTED)

    with TestClient(create_app(process)) as test_client:
        assert test_client.post("/decide", json=make_event("SESSION_START")).status_code == 200
        other = make_event("SESSION_START")
        other["session_id"] = "S-other"
        other["config"]["accounts"] = [{"account_id": "A-other", "customer_id": "C-other", "balance": 10}]
        assert test_client.post("/decide", json=other).status_code == 200
        yield test_client


def session_snapshot(client):
    return {
        session_id: (dict(session.accounts), session.next_seq, list(session.history), set(session.completed))
        for session_id, session in client.app.state.sessions._sessions.items()
    }


def assert_rejected(response, code):
    assert response.status_code == 400
    assert response.headers["content-type"] == "application/json"
    assert response.content == ('{"error":"%s"}' % code).encode()


def assert_reached_processing_boundary(response, event_type=None):
    expected = ACK if event_type == "SESSION_START" else NOT_IMPLEMENTED
    assert response.status_code == expected.status_code
    assert response.content == expected.body


@pytest.mark.parametrize("body", [
    b"", b"{", b"[]", b"null", b"false", b'"text"', b"12", b"{} extra", b'{"data":"\xff"}',
    b'{"extra":NaN}', b'{"extra":Infinity}', b'{"extra":-Infinity}',
])
def test_rejects_invalid_json_or_non_object(client, body):
    before = session_snapshot(client)
    response = client.post("/decide", content=body, headers={"Content-Type": "application/json"})
    assert_rejected(response, "MALFORMED_JSON")
    assert session_snapshot(client) == before


@pytest.mark.parametrize("event_type", list(EVENT_FIELDS))
def test_accepts_the_shape_of_all_15_event_types(client, event_type):
    before = session_snapshot(client)
    assert_reached_processing_boundary(client.post("/decide", json=make_event(event_type)), event_type)
    assert session_snapshot(client) == before


MISSING = object()


@pytest.mark.parametrize(("event_type", "path", "value", "code"), [
    ("SESSION_END", ("session_id",), MISSING, "MISSING_FIELD"),
    ("SESSION_END", ("session_id",), 123, "INVALID_FIELD"),
    ("SESSION_END", ("session_id",), "S-missing", "UNKNOWN_SESSION"),
    ("SESSION_END", ("seq",), True, "INVALID_FIELD"),
    ("SESSION_END", ("seq",), 0, "INVALID_FIELD"),
    ("SESSION_END", ("seq",), 2.0, "INVALID_FIELD"),
    ("SESSION_END", ("type",), None, "MISSING_FIELD"),
    ("SESSION_END", ("type",), [], "INVALID_FIELD"),
    ("SESSION_END", ("type",), "UNKNOWN", "UNKNOWN_TYPE"),
    ("SESSION_END", ("ts",), "2026-12-10T23:20:00Z", "INVALID_FIELD"),
    ("SESSION_END", ("ts",), "2026-02-29T23:20:00+06:00", "INVALID_FIELD"),
    ("SESSION_END", ("ts",), "2026-12-10T24:20:00+06:00", "INVALID_FIELD"),
    ("SESSION_END", ("ts",), "2026-12-10T23:20:00.000+06:00", "INVALID_FIELD"),
    ("SESSION_END", ("received_at",), "2026-12-10T23:19:59+06:00", "INVALID_FIELD"),
    ("LOGIN", ("success",), 0, "INVALID_FIELD"),
    ("LOGIN", ("customer",), None, "MISSING_FIELD"),
    ("LOGIN", ("customer",), [], "INVALID_FIELD"),
    ("LOGIN", ("customer", "home_geo"), MISSING, "MISSING_FIELD"),
    ("LOGIN", ("customer", "segment"), "salaried", "INVALID_FIELD"),
    ("LOGIN", ("customer", "age_band"), "18-35", "INVALID_FIELD"),
    ("LOGIN", ("customer", "avg_monthly_out"), False, "INVALID_FIELD"),
    ("SESSION_START", ("config",), MISSING, "MISSING_FIELD"),
    ("SESSION_START", ("config", "night_end"), "not a timestamp", "INVALID_FIELD"),
    ("SESSION_START", ("config", "accounts"), {}, "INVALID_FIELD"),
    ("SESSION_START", ("config", "accounts", 0, "balance"), False, "INVALID_FIELD"),
    ("SESSION_START", ("config", "accounts", 0, "customer_id"), MISSING, "MISSING_FIELD"),
    ("SESSION_START", ("config", "hold_capacity_per_hour"), 0.0, "INVALID_FIELD"),
    ("SESSION_START", ("config", "gap_timeout_ms"), True, "INVALID_FIELD"),
    ("SESSION_START", ("config", "rules"), None, "MISSING_FIELD"),
    ("RULES_UPDATE", ("rules",), [], "INVALID_FIELD"),
    ("CARD_TXN", ("merchant", "id"), None, "MISSING_FIELD"),
    ("CARD_TXN", ("entry_mode",), "CHIP", "INVALID_FIELD"),
    ("BENEFICIARY_ADD", ("beneficiary", "bank"), MISSING, "MISSING_FIELD"),
    ("ANALYST_VERDICT", ("verdict",), "SCAM", "INVALID_FIELD"),
    ("ANALYST_VERDICT", ("ref_seq",), True, "INVALID_FIELD"),
    ("ANALYST_VERDICT", ("ref_seq",), 0, "INVALID_FIELD"),
    ("ANALYST_VERDICT", ("ref_seq",), -3, "INVALID_FIELD"),
    ("TRANSFER", ("customer", "account_age_days"), -1, "INVALID_FIELD"),
    ("LOGIN", ("customer", "last_active_days"), -1, "INVALID_FIELD"),
    ("CARD_TXN", ("customer", "avg_monthly_out"), -1, "INVALID_FIELD"),
    ("SESSION_START", ("config", "accounts", 0, "balance"), -5, "INVALID_FIELD"),
    ("SESSION_START", ("config", "hold_capacity_per_hour"), -1, "INVALID_FIELD"),
    ("SESSION_START", ("config", "gap_timeout_ms"), -1, "INVALID_FIELD"),
    ("TRANSFER", ("amount",), None, "MISSING_FIELD"),
    ("TRANSFER", ("amount",), True, "INVALID_FIELD"),
    ("TRANSFER", ("amount",), 0, "INVALID_FIELD"),
    ("TRANSFER", ("amount",), -100, "INVALID_FIELD"),
    ("TRANSFER", ("amount",), 100.0, "INVALID_FIELD"),
    ("TRANSFER", ("rail",), "SWIFT", "INVALID_FIELD"),
    ("TRANSFER", ("counterparty", "first_seen"), MISSING, "MISSING_FIELD"),
    ("TRANSFER", ("counterparty", "first_seen"), "2026-02-30", "INVALID_FIELD"),
    ("TRANSFER", ("counterparty", "first_seen"), "20260201", "INVALID_FIELD"),
    ("TRANSFER", ("memo",), {}, "INVALID_FIELD"),
    ("MFS_CASHOUT", ("memo",), 5, "INVALID_FIELD"),
    ("BILL_PAY", ("account_id",), "A-other", "UNKNOWN_ACCOUNT"),
    ("SALARY_CREDIT", ("account_id",), "A-2", "INVALID_FIELD"),
])
def test_rejects_invalid_field_without_mutation_or_consuming_sequence(
    client, event_type, path, value, code,
):
    valid = make_event(event_type)
    invalid = deepcopy(valid)
    container = invalid
    for part in path[:-1]:
        container = container[part]
    if value is MISSING:
        del container[path[-1]]
    else:
        container[path[-1]] = value

    before = session_snapshot(client)
    assert_rejected(client.post("/decide", json=invalid), code)
    assert session_snapshot(client) == before
    assert_reached_processing_boundary(client.post("/decide", json=valid), event_type)
    assert session_snapshot(client) == before


@pytest.mark.parametrize(("payee", "error"), [
    ("A-other", "UNKNOWN_ACCOUNT"),
    ("A-1", "INVALID_FIELD"),
    ("A-2", None),
])
def test_internal_target_must_be_another_known_account_in_the_same_session(client, payee, error):
    event = make_event("TRANSFER")
    event["rail"] = "INTERNAL"
    event["counterparty"]["account_id"] = payee
    before = session_snapshot(client)

    response = client.post("/decide", json=event)
    if error:
        assert_rejected(response, error)
        event["counterparty"]["account_id"] = "A-2"
        assert_reached_processing_boundary(client.post("/decide", json=event))
    else:
        assert_reached_processing_boundary(response)
    assert session_snapshot(client) == before


@pytest.mark.parametrize("event_type", ["TRANSFER", "MFS_CASHOUT"])
@pytest.mark.parametrize("memo", [MISSING, None, "", "জরুরি পেমেন্ট"])
def test_optional_memo_and_extra_fields(client, event_type, memo):
    event = make_event(event_type)
    expected = deepcopy(event)
    event["unknown_field"] = {"ignore": True}
    event["customer"]["unknown_nested_field"] = 42
    if memo is not MISSING:
        event["memo"] = expected["memo"] = memo
    if event_type == "TRANSFER":
        event["counterparty"]["first_seen"] = expected["counterparty"]["first_seen"] = "2024-02-29"

    raw = deepcopy(event)
    assert validate_event(event, {SESSION: ACCOUNTS}.get) == expected
    assert event == raw
    assert_reached_processing_boundary(client.post("/decide", json=event))


def test_rejected_start_does_not_register_a_session(client):
    event = make_event("SESSION_START")
    event["session_id"] = "S-new"
    del event["config"]["rules"]
    before = session_snapshot(client)

    assert_rejected(client.post("/decide", json=event), "MISSING_FIELD")
    assert_rejected(client.post("/decide", json={**make_event("LOGIN"), "session_id": "S-new"}), "UNKNOWN_SESSION")
    assert session_snapshot(client) == before
    event["config"]["rules"] = RULESET
    assert_reached_processing_boundary(client.post("/decide", json=event), "SESSION_START")
    assert set(session_snapshot(client)) == {*before, "S-new"}
