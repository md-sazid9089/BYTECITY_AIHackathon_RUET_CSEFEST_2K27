import json
import re
from collections.abc import Callable, Mapping
from datetime import date, datetime
from decimal import Decimal, DecimalException
from typing import Any, Never, TypeVar

T = TypeVar("T")
FieldCheck = Callable[[Any], Any]
AccountOwners = Mapping[str, str]

_TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\+06:00")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class InvalidRequest(Exception):
    """A request that must be rejected before event processing."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _reject_json_constant(_: str) -> Never:
    raise InvalidRequest("MALFORMED_JSON")


def parse_request(body: bytes) -> dict[str, Any]:
    """Read a JSON object, retaining the raw fields for future duplicate checks."""
    try:
        payload = json.loads(
            body.decode("utf-8"), parse_constant=_reject_json_constant, parse_float=Decimal
        )
    except (ValueError, RecursionError, DecimalException) as error:
        raise InvalidRequest("MALFORMED_JSON") from error
    if not isinstance(payload, dict):
        raise InvalidRequest("MALFORMED_JSON")
    return payload


def _strict(expected: type[T]) -> Callable[[Any], T]:
    def check(value: Any) -> T:
        # In particular, bool is a subclass of int.
        if type(value) is not expected:
            raise InvalidRequest("INVALID_FIELD")
        return value

    return check


def _one_of(*allowed: str) -> Callable[[Any], str]:
    choices = frozenset(allowed)

    def check(value: Any) -> str:
        if _STRING(value) not in choices:
            raise InvalidRequest("INVALID_FIELD")
        return value

    return check


def _positive_int(value: Any) -> int:
    if _INTEGER(value) <= 0:
        raise InvalidRequest("INVALID_FIELD")
    return value


def _non_negative_int(value: Any) -> int:
    if _INTEGER(value) < 0:
        raise InvalidRequest("INVALID_FIELD")
    return value


def _iso_string(value: Any, pattern: re.Pattern[str], parse: Callable[[str], object]) -> str:
    if not pattern.fullmatch(_STRING(value)):
        raise InvalidRequest("INVALID_FIELD")
    try:
        parse(value)
    except ValueError as error:
        raise InvalidRequest("INVALID_FIELD") from error
    return value


def _timestamp(value: Any) -> str:
    return _iso_string(value, _TIMESTAMP, datetime.fromisoformat)


def _date(value: Any) -> str:
    return _iso_string(value, _DATE, date.fromisoformat)


def _record(
    fields: Mapping[str, FieldCheck], *, nullable: tuple[str, ...] = ()
) -> Callable[[Any], dict[str, Any]]:
    def check(value: Any) -> dict[str, Any]:
        source = _OBJECT(value)
        result = {}
        for name, validator in fields.items():
            if name not in source:
                raise InvalidRequest("MISSING_FIELD")
            item = source[name]
            if item is None:
                if name not in nullable:
                    raise InvalidRequest("MISSING_FIELD")
                result[name] = None
            else:
                result[name] = validator(item)
        return result

    return check


def _accounts(value: Any) -> list[dict[str, Any]]:
    return [_ACCOUNT(account) for account in _ARRAY(value)]


_STRING = _strict(str)
_INTEGER = _strict(int)
_BOOLEAN = _strict(bool)
_OBJECT = _strict(dict)
_ARRAY = _strict(list)

_ENVELOPE = _record({
    "session_id": _STRING,
    "seq": _positive_int,
    "type": _STRING,
    "ts": _timestamp,
    "received_at": _timestamp,
})
_CUSTOMER = _record({
    "id": _STRING,
    "segment": _one_of("STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"),
    "age_band": _one_of("18-25", "26-35", "36-45", "46-59", "60+"),
    "account_age_days": _non_negative_int,
    "last_active_days": _non_negative_int,
    "avg_monthly_out": _non_negative_int,
    "home_geo": _STRING,
})
_PAYEE_FIELDS = {"account_id": _STRING, "bank": _STRING, "name": _STRING}
_COUNTERPARTY = _record({**_PAYEE_FIELDS, "first_seen": _date}, nullable=("first_seen",))
_BENEFICIARY = _record(_PAYEE_FIELDS)
_MERCHANT = _record({"id": _STRING, "category": _STRING, "country": _STRING})
_ACCOUNT = _record({"account_id": _STRING, "customer_id": _STRING, "balance": _non_negative_int})
_CONFIG = _record({
    "night_start": _timestamp,
    "night_end": _timestamp,
    "hold_capacity_per_hour": _non_negative_int,
    "gap_timeout_ms": _non_negative_int,
    "accounts": _accounts,
    "rules": _OBJECT,
})

_MONEY_FIELDS = {"customer": _CUSTOMER, "account_id": _STRING, "amount": _positive_int}
_EVENT_FIELDS = {
    "SESSION_START": _record({"config": _CONFIG}),
    "SESSION_END": _record({}),
    "RULES_UPDATE": _record({"rules": _OBJECT}),
    "LOGIN": _record({
        "customer": _CUSTOMER, "device_id": _STRING, "geo": _STRING, "success": _BOOLEAN,
    }),
    "DEVICE_CHANGE": _record({
        "customer": _CUSTOMER, "old_device_id": _STRING, "new_device_id": _STRING,
    }),
    "SIM_SWAP": _record({"customer": _CUSTOMER}),
    "PASSWORD_RESET": _record({"customer": _CUSTOMER, "device_id": _STRING, "method": _STRING}),
    "BENEFICIARY_ADD": _record({"customer": _CUSTOMER, "beneficiary": _BENEFICIARY}),
    "TRANSFER": _record({
        **_MONEY_FIELDS,
        "rail": _one_of("NPSB", "BEFTN", "RTGS", "INTERNAL"),
        "device_id": _STRING,
        "geo": _STRING,
        "counterparty": _COUNTERPARTY,
    }),
    "MFS_CASHOUT": _record({**_MONEY_FIELDS, "agent_id": _STRING, "geo": _STRING}),
    "CARD_TXN": _record({
        **_MONEY_FIELDS, "card_id": _STRING, "merchant": _MERCHANT, "entry_mode": _one_of("ONLINE", "POS"),
    }),
    "BILL_PAY": _record({**_MONEY_FIELDS, "biller_category": _STRING}),
    "SALARY_CREDIT": _record({**_MONEY_FIELDS, "source": _STRING}),
    "REMITTANCE_IN": _record({**_MONEY_FIELDS, "source_country": _STRING}),
    "ANALYST_VERDICT": _record({"ref_seq": _positive_int, "verdict": _one_of("FRAUD", "LEGIT")}),
}


def validate_event(
    payload: dict[str, Any], find_accounts: Callable[[str], AccountOwners | None]
) -> dict[str, Any]:
    """Return the fields used by banking and features without changing session state."""
    event = _ENVELOPE(payload)
    # Both timestamps have already been validated at whole-second precision and +06:00.
    if event["received_at"] < event["ts"]:
        raise InvalidRequest("INVALID_FIELD")

    event_type = event["type"]
    check_fields = _EVENT_FIELDS.get(event_type)
    if check_fields is None:
        raise InvalidRequest("UNKNOWN_TYPE")
    event.update(check_fields(payload))
    if event_type in {"TRANSFER", "MFS_CASHOUT"} and "memo" in payload:
        memo = payload["memo"]
        event["memo"] = None if memo is None else _STRING(memo)

    if event_type == "SESSION_START":
        if event["seq"] != 1:
            raise InvalidRequest("INVALID_FIELD")
    else:
        accounts = find_accounts(event["session_id"])
        if accounts is None:
            raise InvalidRequest("UNKNOWN_SESSION")
        if "amount" in event:
            _check_money_accounts(event, accounts)
    return event


def _check_money_accounts(event: dict[str, Any], accounts: AccountOwners) -> None:
    source = event["account_id"]
    if source not in accounts:
        raise InvalidRequest("UNKNOWN_ACCOUNT")
    if accounts[source] != event["customer"]["id"]:
        raise InvalidRequest("INVALID_FIELD")

    if event["type"] == "TRANSFER" and event["rail"] == "INTERNAL":
        target = event["counterparty"]["account_id"]
        if target == source:
            raise InvalidRequest("INVALID_FIELD")
        if target not in accounts:
            raise InvalidRequest("UNKNOWN_ACCOUNT")
