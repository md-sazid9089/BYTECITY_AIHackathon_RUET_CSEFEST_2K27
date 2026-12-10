from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.contracts import RuleResult
from app.responses import EventResponse


@dataclass(frozen=True)
class Hold:
    source: str
    amount: int
    target: str | None


@dataclass
class LedgerChange:
    balances: dict[str, int] = field(default_factory=dict)
    freeze: str | None = None
    reservation: tuple[int, Hold] | None = None
    capacity: tuple[str, int] | None = None
    settled_seq: int | None = None


@dataclass
class Ledger:
    balances: dict[str, int] = field(default_factory=dict)
    frozen: set[str] = field(default_factory=set)
    holds: dict[int, Hold] = field(default_factory=dict)
    holds_by_hour: dict[str, int] = field(default_factory=dict)

    def apply(self, change: LedgerChange) -> None:
        self.balances.update(change.balances)
        if change.freeze is not None:
            self.frozen.add(change.freeze)
        if change.reservation is not None:
            seq, hold = change.reservation
            self.holds[seq] = hold
        if change.capacity is not None:
            hour, count = change.capacity
            self.holds_by_hour[hour] = count
        if change.settled_seq is not None:
            del self.holds[change.settled_seq]

    def settle(self, ref_seq: int, verdict: str) -> LedgerChange | None:
        hold = self.holds.get(ref_seq)
        if hold is None:
            return None
        recipient = hold.source if verdict == "FRAUD" else hold.target
        change = LedgerChange(settled_seq=ref_seq)
        if recipient is not None:
            change.balances[recipient] = self.balances[recipient] + hold.amount
        return change


def prepare_money(
    event: dict[str, Any],
    ledger: Ledger,
    capacity: int,
    evaluate: Callable[[int], RuleResult | None],
) -> tuple[EventResponse, LedgerChange] | None:
    """Prepare the response and ledger effects in the order specified by PS §10.2."""
    source, amount = event["account_id"], event["amount"]
    balance = ledger.balances[source]
    change = LedgerChange()
    result = None
    if event["type"] in {"SALARY_CREDIT", "REMITTANCE_IN"}:
        decision, reasons = "APPROVE", ["NONE"]
        explanation = "Incoming funds were credited."
        change.balances[source] = balance + amount
    elif source in ledger.frozen:
        decision, reasons = "DECLINE", ["ACCOUNT_FROZEN"]
        explanation = "The source account is frozen."
    elif balance < amount:
        decision, reasons = "DECLINE", ["INSUFFICIENT_FUNDS"]
        explanation = "The amount exceeds the available balance."
    else:
        result = evaluate(balance)
        if result is None:
            return None
        decision, reasons = result.decision, result.reason_codes or ["NONE"]
        if decision not in {"APPROVE", "HOLD", "DECLINE"}:
            raise ValueError("Invalid money decision from the rule evaluator")
        if result.matched_rules:
            explanation = f"Rules {', '.join(result.matched_rules)} returned {decision}."
        else:
            explanation = f"The ruleset default returned {decision}."

        # The validated timestamp already uses Dhaka's UTC+06:00 offset.
        hour = event["ts"][:13]
        used = ledger.holds_by_hour.get(hour, 0)
        if decision == "HOLD" and used >= capacity:
            decision, reasons = "APPROVE", ["HOLD_CAPACITY_EXCEEDED"]
            explanation += " The hourly hold limit was reached, so the payment was approved."
        if decision == "DECLINE" and result.freeze_requested:
            change.freeze = source
            explanation += " The source account was frozen."

        if decision in {"APPROVE", "HOLD"}:
            target = event["counterparty"]["account_id"] if event.get("rail") == "INTERNAL" else None
            change.balances[source] = balance - amount
            if decision == "HOLD":
                change.reservation = (event["seq"], Hold(source, amount, target))
                change.capacity = (hour, used + 1)
            elif target is not None:
                change.balances[target] = ledger.balances[target] + amount

    body = {
        "decision": decision,
        "reason_codes": reasons,
        "matched_rules": result.matched_rules if result is not None else [],
        "actions": [{"type": "FREEZE", "account_id": source}] if change.freeze is not None else [],
        "balance_after": change.balances.get(source, balance),
        "explanation": explanation,
    }
    if result is not None:
        body["facts"] = {key: value for key, value in result.facts.items() if not key.startswith("event.")}
    return EventResponse.json(200, body), change
