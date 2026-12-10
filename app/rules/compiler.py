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
import hashlib
import logging
import os
import threading
import weakref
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
from .semantics import KNOWN_FACTS

log = logging.getLogger("night_watch.rules")

COMPILER_VERSION = "t2-grammar-2"


class CompilationError(Exception):
    """The ruleset could not be turned into rules (answer 422 COMPILATION_FAILED)."""


# ---------------------------------------------------------------- budgets
# The whole HTTP request has 8 s (sequencing wait + compile + reply).  T1
# passes the time it can still spare as ``budget_s``; without it we use a
# conservative default so retries never eat the request.
DEFAULT_BUDGET_S = float(os.environ.get("NIGHT_WATCH_COMPILE_BUDGET", "4.5"))
HEADROOM_S = 0.25          # left for validation and building the response
MIN_CALL_S = 0.75          # no provider call is started with less than this
MAX_ATTEMPTS = 2           # one retry at most
RETRY_PAUSE_S = 0.2
MAX_CONCURRENT_CALLS = int(os.environ.get("NIGHT_WATCH_LLM_CONCURRENCY", "8"))


# ---------------------------------------------------------------- text cache
# Content-addressed: keyed by compiler version + keyword-table digest + exact
# rule text, never by rule id or ruleset version.  Values are immutable, so
# sharing across sessions is safe.  Only confident results are stored; a
# result produced while the provider was failing is not.
REGISTRY_DIGEST = hashlib.sha256("\n".join(sorted(KNOWN_FACTS)).encode()).hexdigest()[:12]
_CACHE: dict[tuple[str, str, str], tuple[Condition, Outcome, bool]] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_MAX = 4096


def _key(text: str) -> tuple[str, str, str]:
    return (COMPILER_VERSION, REGISTRY_DIGEST, text)


def _cache_get(text: str):
    with _CACHE_LOCK:
        return _CACHE.get(_key(text))


def _cache_put(text: str, value) -> None:
    with _CACHE_LOCK:
        if len(_CACHE) >= _CACHE_MAX:
            _CACHE.pop(next(iter(_CACHE)))  # drop the oldest entry
        _CACHE[_key(text)] = value


def clear_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


def cache_size() -> int:
    with _CACHE_LOCK:
        return len(_CACHE)


# One in-flight compilation per (loop, text): identical rule texts compiled at
# the same time share one provider call.  Callers wait through
# ``asyncio.shield`` so cancelling one caller never cancels the others.
_INFLIGHT: dict[tuple, asyncio.Task] = {}
_SEMAPHORES: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore]" = weakref.WeakKeyDictionary()


def _semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    sem = _SEMAPHORES.get(loop)
    if sem is None:
        sem = _SEMAPHORES[loop] = asyncio.Semaphore(MAX_CONCURRENT_CALLS)
    return sem


# ---------------------------------------------------------------- one rule


async def _call_fallback(text: str, deadline: float, grammar_condition: Condition | None):
    """Ask the provider within the deadline; at most MAX_ATTEMPTS calls.
    Returns (cross-checked (condition, outcome, stop) or None, status) where
    status is "ok", "rejected" (the provider answered, the answer was unusable)
    or "unavailable" (timeout, outage, auth, no time left)."""
    from . import llm_fallback

    loop = asyncio.get_running_loop()
    structured = True
    status = "unavailable"
    for attempt in range(1, MAX_ATTEMPTS + 1):
        remaining = deadline - loop.time() - HEADROOM_S
        if remaining < MIN_CALL_S:
            log.warning("compiler fallback skipped: %.2fs left", remaining)
            return None, status
        try:
            async with _semaphore():
                remaining = deadline - loop.time() - HEADROOM_S
                if remaining < MIN_CALL_S:
                    return None, status
                cand = await asyncio.wait_for(
                    llm_fallback.translate(text, timeout=remaining, structured=structured), remaining
                )
            cond, outcome, stop = cand
            cond = llm_fallback.normalize_candidate(text, cond)
            llm_fallback.cross_check(text, cond, outcome, stop, grammar_condition=grammar_condition)
            return (cond, outcome, stop), "ok"
        except asyncio.TimeoutError:
            log.warning("compiler fallback timed out (attempt %d)", attempt)
            return None, "unavailable"  # no time left for another try
        except Exception as exc:  # provider, JSON or validation trouble
            answered = isinstance(exc, (llm_fallback.CandidateRejected, llm_fallback.ProviderError, ValueError))
            status = "rejected" if answered else "unavailable"
            http_status = getattr(exc, "status_code", None)
            if structured and http_status == 400:
                structured = False  # schema refused: retry as plain JSON
                log.warning("structured output refused, retrying as plain JSON")
                continue
            log.warning("compiler fallback failed (attempt %d): %s: %s", attempt, type(exc).__name__, exc)
            if not llm_fallback.is_retryable(exc):
                return None, status
            await asyncio.sleep(min(RETRY_PAUSE_S, max(0.0, deadline - loop.time())))
    return None, status


async def _compile_uncached(text: str, use_fallback: bool, deadline: float):
    grammar_error: Exception | None = None
    report = None
    try:
        report = parse_rule_text(text)
    except GrammarError as exc:
        grammar_error = exc

    cacheable = True
    if report is not None and not report.uncertain:
        result = (report.condition, report.outcome, report.stop)
    else:
        fb = None
        fb_status = "unavailable"
        fallback_on = False
        if use_fallback:
            from . import llm_fallback

            fallback_on = llm_fallback.available()
            if fallback_on:
                fb, fb_status = await _call_fallback(text, deadline, report.condition if report else None)
        if fb is not None:
            result = fb
        elif report is not None:
            # Deterministic parse succeeded but some phrase had no exact table
            # match; it reads as missing per RL §1.6 item 5.
            log.info("rule compiled with unmatched phrases %s", report.uncertain)
            result = (report.condition, report.outcome, report.stop)
            # Keep it when the provider answered and was overruled; retry later
            # only if the provider was unreachable (it may do better next time).
            cacheable = (not fallback_on) or fb_status == "rejected"
        else:
            raise CompilationError(str(grammar_error))

    cond, outcome, stop = result
    try:
        validate_condition(cond)
        validate_outcome(outcome)
    except AstError as exc:
        raise CompilationError(f"invalid rule: {exc}") from exc
    if cacheable:
        _cache_put(text, result)
    return result


def _retrieve(task: asyncio.Task) -> None:
    if not task.cancelled():
        task.exception()  # mark as retrieved: no "never retrieved" warnings


async def compile_rule_text(
    text: str, *, use_fallback: bool = True, deadline: float | None = None
) -> tuple[Condition, Outcome, bool]:
    """Compile one rule text.  ``deadline`` is an event-loop time."""
    cached = _cache_get(text)
    if cached is not None:
        return cached
    loop = asyncio.get_running_loop()
    if deadline is None:
        deadline = loop.time() + DEFAULT_BUDGET_S
    key = (id(loop), use_fallback, _key(text))
    task = _INFLIGHT.get(key)
    if task is None or task.get_loop() is not loop:
        task = loop.create_task(_compile_uncached(text, use_fallback, deadline))
        _INFLIGHT[key] = task
        task.add_done_callback(lambda t, k=key: (_INFLIGHT.pop(k, None) if _INFLIGHT.get(k) is t else None))
        task.add_done_callback(_retrieve)
    return await asyncio.shield(task)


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


async def compile_ruleset(
    raw_ruleset: dict, *, use_fallback: bool = True, budget_s: float | None = None
) -> CompiledRuleset:
    """Compile every enabled rule, or raise CompilationError and publish nothing.

    ``budget_s``: seconds this compilation may take (T1 passes what the 8 s
    request deadline still allows after sequencing waits).  Only the optional
    model fallback can use it up; the grammar takes milliseconds.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + (DEFAULT_BUDGET_S if budget_s is None else max(0.0, budget_s))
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
        *(compile_rule_text(r["text"], use_fallback=use_fallback, deadline=deadline) for r in enabled),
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
