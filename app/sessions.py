import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.engine import Outcome
from app.ledger import Ledger
from app.responses import NOT_IMPLEMENTED, REQUEST_TIMEOUT, EventResponse, error_response
from app.validation import AccountOwners, validate_event

logger = logging.getLogger(__name__)
Event = dict[str, Any]


@dataclass
class _Pending:
    payload: Event
    event: Event
    deadline: float
    result: asyncio.Future[EventResponse]


@dataclass(frozen=True)
class _Completed:
    payload: Event
    event: Event
    response: EventResponse


@dataclass
class Session:
    config: Event = field(default_factory=dict)
    accounts: dict[str, str] = field(default_factory=dict)
    ledger: Ledger = field(default_factory=Ledger)
    next_seq: int = 1
    history: list[Event] = field(default_factory=list)
    ruleset: object | None = None
    confirmed_fraud_payees: set[str] = field(default_factory=set)
    ended: bool = False
    pending: dict[int, _Pending] = field(default_factory=dict)
    completed: dict[int, _Completed] = field(default_factory=dict)
    gap_deadline: float | None = None
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    worker: asyncio.Task[None] | None = None

    def processed_event(self, seq: int) -> Event | None:
        completed = self.completed.get(seq)
        return completed.event if completed is not None else None


EventProcessor = Callable[[Event, float, Session], Awaitable[Outcome]]


class Sessions:
    """Isolated session state and one ordered worker per active session."""

    def __init__(self, process: EventProcessor) -> None:
        self._sessions: dict[str, Session] = {}
        self._process = process

    def _find_accounts(self, session_id: str) -> AccountOwners | None:
        session = self._sessions.get(session_id)
        return session.accounts if session is not None and session.next_seq > 1 else None

    async def submit(self, payload: Event, deadline: float) -> EventResponse:
        event = validate_event(payload, self._find_accounts)
        loop = asyncio.get_running_loop()
        now = loop.time()
        if now >= deadline:
            return REQUEST_TIMEOUT

        # Registration, duplicate lookup, and admission are synchronous on this event loop.
        session_id, seq = event["session_id"], event["seq"]
        session = self._sessions.get(session_id)
        if session is None:
            self._sessions[session_id] = session = Session()

        if session.gap_deadline is not None:
            self._expire_pending(session, now)
            self._skip_gap(session, now)

        completed = session.completed.get(seq)
        if completed is not None:
            if _same_payload(payload, completed.payload):
                return completed.response
            return error_response(409, "PAYLOAD_MISMATCH")

        entry = session.pending.get(seq)
        if entry is not None and now >= entry.deadline:
            del session.pending[seq]
            entry.result.set_result(REQUEST_TIMEOUT)
            entry = None
        if entry is not None:
            if not _same_payload(payload, entry.payload):
                return error_response(409, "PAYLOAD_MISMATCH")
        else:
            if seq < session.next_seq:
                return error_response(409, "STALE_SEQ")
            if session.ended:
                return NOT_IMPLEMENTED
            entry = _Pending(payload, event, deadline, loop.create_future())
            session.pending[seq] = entry
            if seq == session.next_seq:
                session.gap_deadline = None
            session.wake.set()
            if session.worker is None:
                session.worker = loop.create_task(self._drain(session_id, session))

        try:
            async with asyncio.timeout_at(deadline):
                return await asyncio.shield(entry.result)
        except TimeoutError:
            if entry.result.done() and not entry.result.cancelled():
                return entry.result.result()
            if deadline == entry.deadline and session.pending.get(seq) is entry:
                # Retire this attempt before the caller can retry, even if the timer
                # woke slightly before the clock reached the deadline.
                del session.pending[seq]
                entry.result.set_result(REQUEST_TIMEOUT)
                session.wake.set()
            return REQUEST_TIMEOUT

    async def close(self) -> None:
        workers = [session.worker for session in self._sessions.values() if session.worker is not None]
        for worker in workers:
            worker.cancel()
        await asyncio.gather(*workers, return_exceptions=True)

    async def _drain(self, session_id: str, session: Session) -> None:
        loop = asyncio.get_running_loop()
        try:
            while session.pending:
                now = loop.time()
                self._expire_pending(session, now)
                if not session.pending:
                    break
                if session.ended:
                    for entry in session.pending.values():
                        entry.result.set_result(NOT_IMPLEMENTED)
                    session.pending.clear()
                    break

                if session.next_seq not in session.pending:
                    if session.gap_deadline is None:
                        session.gap_deadline = now + session.config["gap_timeout_ms"] / 1000
                    self._skip_gap(session, now)
                    if session.next_seq not in session.pending:
                        await self._wait_for_gap(session)
                        continue

                session.gap_deadline = None
                seq = session.next_seq
                entry = session.pending[seq]
                outcome = await self._prepare(entry, session)
                if session.pending.get(seq) is not entry:
                    # A retry replaced the expired request while its worker was unwinding.
                    continue
                del session.pending[seq]
                if outcome.response.status_code in (200, 422):
                    if seq == 1:
                        session.config = entry.event["config"]
                        session.accounts = {
                            account["account_id"]: account["customer_id"]
                            for account in session.config["accounts"]
                        }
                        session.ledger.balances = {
                            account["account_id"]: account["balance"]
                            for account in session.config["accounts"]
                        }
                    if outcome.ledger_change is not None:
                        session.ledger.apply(outcome.ledger_change)
                    if outcome.fraud_payee is not None:
                        session.confirmed_fraud_payees.add(outcome.fraud_payee)
                    session.completed[seq] = _Completed(entry.payload, entry.event, outcome.response)
                    session.history.append(entry.event)
                    if outcome.ruleset is not None:
                        session.ruleset = outcome.ruleset
                    session.ended = entry.event["type"] == "SESSION_END"
                    session.next_seq = seq + 1
                entry.result.set_result(outcome.response)
        finally:
            for entry in session.pending.values():
                entry.result.cancel()
            session.pending.clear()
            session.worker = None
            session.gap_deadline = None
            if session.next_seq == 1:
                del self._sessions[session_id]

    async def _prepare(self, entry: _Pending, session: Session) -> Outcome:
        try:
            async with asyncio.timeout_at(entry.deadline):
                outcome = await self._process(entry.event, entry.deadline, session)
            if asyncio.get_running_loop().time() >= entry.deadline:
                return Outcome(REQUEST_TIMEOUT)
            return outcome
        except TimeoutError:
            return Outcome(REQUEST_TIMEOUT)
        except Exception:
            logger.exception("Unexpected event processing failure at seq %s", entry.event["seq"])
            return Outcome(error_response(500, "INTERNAL_ERROR"))

    @staticmethod
    def _expire_pending(session: Session, now: float) -> None:
        expired = [seq for seq, entry in session.pending.items() if now >= entry.deadline]
        for seq in expired:
            session.pending.pop(seq).result.set_result(REQUEST_TIMEOUT)

    @staticmethod
    def _skip_gap(session: Session, now: float) -> None:
        if not session.pending:
            session.gap_deadline = None
        elif session.gap_deadline is not None and now >= session.gap_deadline:
            session.next_seq = min(session.pending)
            session.gap_deadline = None

    @staticmethod
    async def _wait_for_gap(session: Session) -> None:
        assert session.gap_deadline is not None
        wake_at = min(session.gap_deadline, min(entry.deadline for entry in session.pending.values()))
        session.wake.clear()
        try:
            async with asyncio.timeout_at(wake_at):
                await session.wake.wait()
        except TimeoutError:
            pass


def _same_payload(first: Event, second: Event) -> bool:
    """Compare type-strict JSON values, ignoring the top-level received_at."""
    if first.keys() != second.keys():
        return False
    pairs: list[tuple[Any, Any]] = [
        (value, second[key]) for key, value in first.items() if key != "received_at"
    ]
    while pairs:
        left, right = pairs.pop()
        if type(left) is not type(right):
            return False
        if isinstance(left, dict):
            if left.keys() != right.keys():
                return False
            pairs.extend((value, right[key]) for key, value in left.items())
        elif isinstance(left, list):
            if len(left) != len(right):
                return False
            pairs.extend(zip(left, right))
        elif left != right:
            return False
    return True
