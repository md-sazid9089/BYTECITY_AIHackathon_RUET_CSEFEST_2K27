import asyncio
import logging
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING, Any

from app.contracts import FactContext, RuleResult
from app.ledger import LedgerChange, prepare_money
from app.responses import ACK, COMPILATION_FAILED, NOT_IMPLEMENTED, EventResponse

if TYPE_CHECKING:
    from app.sessions import Session

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Outcome:
    response: EventResponse
    ruleset: object | None = None
    ledger_change: LedgerChange | None = None
    fraud_payee: str | None = None


async def process_event(event: dict[str, Any], deadline: float, session: "Session") -> Outcome:
    """Prepare an outcome for the sequencer to commit."""
    event_type = event["type"]
    if event_type in {"SESSION_START", "RULES_UPDATE"}:
        starting = event_type == "SESSION_START"
        rules = event["config"]["rules"] if starting else event["rules"]
        return await _compile(rules, deadline)
    if "amount" in event:
        decision = prepare_money(
            event, session.ledger, session.config["hold_capacity_per_hour"],
            lambda balance: _evaluate(event, session, balance),
        )
        if decision is None:
            return Outcome(NOT_IMPLEMENTED)
        response, change = decision
        return Outcome(response, ledger_change=change)
    if event_type == "ANALYST_VERDICT":
        ref_seq, verdict = event["ref_seq"], event["verdict"]
        reference = session.processed_event(ref_seq)
        if reference is None:
            return Outcome(ACK)
        change = session.ledger.settle(ref_seq, verdict)
        payee = None
        if verdict == "FRAUD" and reference["type"] == "TRANSFER":
            payee = reference["counterparty"]["account_id"]
        return Outcome(ACK, ledger_change=change, fraud_payee=payee)
    return Outcome(ACK)


def _evaluate(event: dict[str, Any], session: "Session", balance: int) -> RuleResult | None:
    context = FactContext(event, tuple(session.history), balance, frozenset(session.confirmed_fraud_payees))
    if session.ruleset is None:
        default = session.config["rules"]["default"]
        return RuleResult(default["decision"], [default["reason"]], [], False, {})

    try:
        from app.features.resolver import resolve_fact
        from app.rules.evaluator import evaluate_rules
    except ModuleNotFoundError as error:
        if error.name not in {"app.features", "app.features.resolver", "app.rules", "app.rules.evaluator"}:
            raise
        logger.warning("Night Watch rule evaluator or fact resolver is unavailable")
        return None

    return evaluate_rules(session.ruleset, cache(lambda keyword: resolve_fact(keyword, context)))


async def _compile(rules: dict[str, Any], deadline: float) -> Outcome:
    try:
        from app.rules.compiler import CompilationError, compile_ruleset
    except ModuleNotFoundError as error:
        if error.name not in {"app.rules", "app.rules.compiler"}:
            raise
        logger.warning("Night Watch rule compiler is unavailable")
        return Outcome(COMPILATION_FAILED)

    try:
        # Give the failure path time to prepare and commit its 422 response.
        async with asyncio.timeout_at(deadline - 0.05):
            compiled = await compile_ruleset(rules)
    except (CompilationError, TimeoutError):
        return Outcome(COMPILATION_FAILED)
    return Outcome(ACK, compiled)
