"""Shared types for banking, rule evaluation, and fact resolution."""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class FactContext:
    """Read-only input to fact resolution from the session's pre-event state.

    T1 creates one context for each money-out event that reaches rule
    evaluation (pipeline step 4). The evaluator looks up each required keyword
    through a callback to resolve_fact(keyword, context) and caches each result,
    including None for missing values, for that evaluation only.

    The current event and history entries are JSON dictionaries preserving the
    official request fields. Timestamps in ts retain YYYY-MM-DDTHH:MM:SS+06:00.
    Feature calculations ignore unknown fields. Treat both the dictionaries and
    their nested values as read-only. The resolver must leave session state
    untouched.

    History contains earlier processed events in sequence order, including
    approvals, holds, and declines due to rules, freezes, or insufficient
    funds. The current event, duplicates, invalid events, and skipped events
    are excluded.
    """

    event: dict[str, Any]
    history: tuple[dict[str, Any], ...]
    # Source account's available balance before processing, or None for non-money events.
    available_balance: int | None
    # counterparty.account_id values from this session's transfers confirmed by FRAUD verdicts.
    confirmed_fraud_payees: frozenset[str]


@dataclass
class RuleResult:
    """Rule evaluation output before T1 applies any banking effects."""

    decision: str
    reason_codes: list[str]
    matched_rules: list[str]
    freeze_requested: bool
    facts: dict[str, Any]
