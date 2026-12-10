import json
from dataclasses import dataclass


@dataclass(frozen=True)
class EventResponse:
    status_code: int
    body: bytes

    @classmethod
    def json(cls, status_code: int, body: dict) -> "EventResponse":
        return cls(status_code, json.dumps(body, separators=(",", ":"), allow_nan=False).encode())


def error_response(status_code: int, code: str) -> EventResponse:
    return EventResponse.json(status_code, {"error": code})


ACK = EventResponse.json(200, {
    "decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": [],
})
COMPILATION_FAILED = error_response(422, "COMPILATION_FAILED")
NOT_IMPLEMENTED = error_response(501, "NOT_IMPLEMENTED")
REQUEST_TIMEOUT = error_response(504, "REQUEST_TIMEOUT")
