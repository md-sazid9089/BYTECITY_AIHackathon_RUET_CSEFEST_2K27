"""Ruleset compilation (Rule Language §1.1-1.2, §1.8).

Public contract (handoff §2.3):
    async compile_ruleset(raw_ruleset: dict) -> CompiledRuleset
    default_only(raw_ruleset: dict) -> CompiledRuleset
    CompilationError

Compilation is all-or-nothing: if any enabled rule cannot be translated the
whole ruleset fails with ``CompilationError`` and nothing is published (the
caller answers 422 and keeps the previous ruleset / default-only).
"""
from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any

from .ast import (
    AstError,
    CompiledRule,
    CompiledRuleset,
    Condition,
    Outcome,
    validate_condition,
    validate_outcome,
)
from .evaluator import collect_fact_dependencies
from .grammar import GrammarError, parse_rule_text

log = logging.getLogger("night_watch.rules")

COMPILER_VERSION = "t2-grammar-1"


class CompilationError(Exception):
    """The ruleset could not be turned into rules (answer 422 COMPILATION_FAILED)."""


# ---------------------------------------------------------------- text cache
# Content-addressed: keyed by compiler version + exact rule text, never by
# rule id or ruleset version.  Values are immutable, so sharing across
# sessions is safe.
_CACHE: dict[tuple[str, str], tuple[Condition, Outcome, bool]] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_MAX = 4096


def _cache_get(text: str):
    with _CACHE_LOCK:
        return _CACHE.get((COMPILER_VERSION, text))


def _cache_put(text: str, value) -> None:
    with _CACHE_LOCK:
        if len(_CACHE) >= _CACHE_MAX:
            _CACHE.clear()
        _CACHE[(COMPILER_VERSION, text)] = value


def clear_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


# ---------------------------------------------------------------- one rule


async def compile_rule_text(text: str, *, use_fallback: bool = True) -> tuple[Condition, Outcome, bool]:
    cached = _cache_get(text)
    if cached is not None:
        return cached
    grammar_error: Exception | None = None
    report = None
    try:
        report = parse_rule_text(text)
    except GrammarError as exc:
        grammar_error = exc

    result = None
    if report is not None and not report.uncertain:
        result = (report.condition, report.outcome, report.stop)
    else:
        fb = None
        if use_fallback:
            from . import llm_fallback

            if llm_fallback.available():
                try:
                    fb = await llm_fallback.translate(text)
                except Exception as exc:  # timeout, bad JSON, bad AST ...
                    log.warning("compiler fallback failed: %s", exc)
        if fb is not None:
            result = fb
        elif report is not None:
            # Deterministic parse succeeded but some phrase had no exact table
            # match; it reads as missing per RL §1.6 item 5.
            log.info("rule compiled with unmatched phrases %s", report.uncertain)
            result = (report.condition, report.outcome, report.stop)
        else:
            raise CompilationError(str(grammar_error))

    cond, outcome, stop = result
    try:
        validate_condition(cond)
        validate_outcome(outcome)
    except AstError as exc:
        raise CompilationError(f"invalid rule: {exc}") from exc
    _cache_put(text, result)
    return result


# ---------------------------------------------------------------- rulesets


def _default_outcome(raw: dict) -> Outcome:
    d = raw.get("default") if isinstance(raw, dict) else None
    if not isinstance(d, dict):
        raise CompilationError("ruleset has no default")
    o = Outcome(str(d.get("decision")), str(d.get("reason")), False)
    try:
        validate_outcome(o)
    except AstError as exc:
        raise CompilationError(f"bad default: {exc}") from exc
    return o


def _sort_key(rule: dict) -> tuple:
    # Lower priority first; ties by id in ascending code-point order.
    return (rule["priority"], rule["id"])


def default_only(raw_ruleset: dict) -> CompiledRuleset:
    """Ruleset with the original default and no rules (after a failed start)."""
    try:
        default = _default_outcome(raw_ruleset)
    except CompilationError:
        # The night must still run; APPROVE/NONE is the documented default shape.
        default = Outcome("APPROVE", "NONE", False)
    return CompiledRuleset(
        version=raw_ruleset.get("version") if isinstance(raw_ruleset, dict) else None,
        default=default,
        rules=(),
        fact_dependencies=(),
    )


async def compile_ruleset(raw_ruleset: dict, *, use_fallback: bool = True) -> CompiledRuleset:
    if not isinstance(raw_ruleset, dict):
        raise CompilationError("ruleset is not an object")
    default = _default_outcome(raw_ruleset)
    rules_raw = raw_ruleset.get("rules")
    if not isinstance(rules_raw, list):
        raise CompilationError("ruleset.rules is not a list")

    enabled: list[dict] = []
    for r in rules_raw:
        if not isinstance(r, dict):
            raise CompilationError("rule is not an object")
        if r.get("enabled") is not True:
            continue  # disabled rules are skipped completely
        if not isinstance(r.get("id"), str) or isinstance(r.get("priority"), bool) or not isinstance(r.get("priority"), int):
            raise CompilationError("rule id/priority malformed")
        if not isinstance(r.get("text"), str):
            raise CompilationError("rule text missing")
        enabled.append(r)
    enabled.sort(key=_sort_key)

    # Rules are independent: translate concurrently (matters only when the
    # optional fallback is used; the grammar itself is fast).
    results = await asyncio.gather(
        *(compile_rule_text(r["text"], use_fallback=use_fallback) for r in enabled),
        return_exceptions=True,
    )
    compiled: list[CompiledRule] = []
    for r, res in zip(enabled, results):
        if isinstance(res, BaseException):
            if isinstance(res, CompilationError):
                raise CompilationError(f"rule {r['id']}: {res}") from res
            raise CompilationError(f"rule {r['id']}: {type(res).__name__}: {res}") from res
        cond, outcome, stop = res
        compiled.append(CompiledRule(r["id"], r["priority"], cond, outcome, stop, r["text"]))

    return CompiledRuleset(
        version=raw_ruleset.get("version"),
        default=default,
        rules=tuple(compiled),
        fact_dependencies=collect_fact_dependencies(compiled),
    )


def compile_ruleset_sync(raw_ruleset: dict, **kw: Any) -> CompiledRuleset:
    """Convenience for tests and scripts outside an event loop."""
    return asyncio.run(compile_ruleset(raw_ruleset, **kw))
