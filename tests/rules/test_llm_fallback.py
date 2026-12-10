"""Mocked-provider tests for the optional model fallback.

No network: a fake ``client.messages.create`` stands in for the provider.
These prove the compiler's handling of provider behaviour, not live
provider reliability.
"""
import asyncio
import json
import time

import pytest

from app.rules import compiler, llm_fallback
from app.rules.compiler import CompilationError, clear_cache, compile_rule_text, compile_ruleset

# The grammar cannot read this wording, so the fallback is consulted.
ODD = "Whenever the customer’s spending zooms past 70000 Taka, decline it as mule activity and don't check any further rules."
GOOD = {
    "when": {"fact": "event.amount", "op": "gt", "value": 70000},
    "then": {"decision": "DECLINE", "reason": "MULE_ACTIVITY", "freeze": False},
    "stop": True,
}


class Block:
    type = "text"

    def __init__(self, text):
        self.text = text


class Resp:
    def __init__(self, text, stop_reason="end_turn"):
        self.content = [Block(text)]
        self.stop_reason = stop_reason


class StatusError(Exception):
    def __init__(self, status):
        super().__init__(f"HTTP {status}")
        self.status_code = status


class APIConnectionError(Exception):
    pass


class FakeMessages:
    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    async def create(self, **kw):
        self.calls.append(kw)
        step = self.script.pop(0) if self.script else GOOD
        if isinstance(step, (int, float)) and not isinstance(step, bool):
            await asyncio.sleep(step)
            step = GOOD
        if isinstance(step, BaseException):
            raise step
        if isinstance(step, Resp):
            return step
        if isinstance(step, str):
            return Resp(step)
        return Resp(json.dumps(step))


class FakeClient:
    def __init__(self, script):
        self.messages = FakeMessages(script)


@pytest.fixture
def provider(monkeypatch):
    def install(*script):
        client = FakeClient(script)
        monkeypatch.setattr(llm_fallback, "available", lambda: True)
        monkeypatch.setattr(llm_fallback, "_get_client", lambda: client)
        monkeypatch.setattr(compiler, "RETRY_PAUSE_S", 0.0)
        clear_cache()
        return client.messages

    yield install
    clear_cache()


def run(coro):
    return asyncio.run(coro)


def test_grammar_really_cannot_read_the_odd_wording():
    clear_cache()
    with pytest.raises(CompilationError):
        run(compile_rule_text(ODD, use_fallback=False))


def test_good_candidate_is_used(provider):
    m = provider(GOOD)
    cond, outcome, stop = run(compile_rule_text(ODD))
    assert cond.to_dict() == GOOD["when"] and (outcome.decision, stop) == ("DECLINE", True)
    assert len(m.calls) == 1


def test_request_uses_structured_output_and_no_customer_data(provider):
    m = provider(GOOD)
    run(compile_rule_text(ODD))
    kw = m.calls[0]
    assert kw["output_config"]["format"]["type"] == "json_schema"
    assert kw["model"] == llm_fallback.MODEL
    assert kw["messages"] == [{"role": "user", "content": "RULE TEXT:\n" + ODD}]
    assert "ANTHROPIC_API_KEY" not in kw["system"] and "balance\": " not in kw["system"]


def test_schema_is_not_recursive():
    schema = llm_fallback.output_schema()
    text = json.dumps(schema)
    for name, d in schema["$defs"].items():
        assert f'"#/$defs/{name}"' not in json.dumps(d), name


@pytest.mark.parametrize(
    "first",
    [StatusError(429), StatusError(500), StatusError(529), APIConnectionError("reset"), "not json at all", '{"when": {"fact": "event.amount"',
     Resp(json.dumps(GOOD)[:20], stop_reason="max_tokens")],
    ids=["429", "500", "overloaded", "connection", "invalid-json", "truncated-json", "cut-off"],
)
def test_one_retry_after_transient_trouble(provider, first):
    m = provider(first, GOOD)
    cond, *_ = run(compile_rule_text(ODD))
    assert cond.fact == "event.amount" and len(m.calls) == 2


def test_retries_are_bounded(provider):
    m = provider(StatusError(500), StatusError(500), StatusError(500), StatusError(500))
    with pytest.raises(CompilationError):
        run(compile_rule_text(ODD))
    assert len(m.calls) == compiler.MAX_ATTEMPTS


def test_auth_error_is_not_retried(provider):
    m = provider(StatusError(401), GOOD)
    with pytest.raises(CompilationError):
        run(compile_rule_text(ODD))
    assert len(m.calls) == 1


def test_schema_refused_retries_as_plain_json(provider):
    m = provider(StatusError(400), GOOD)
    run(compile_rule_text(ODD))
    assert "format" in m.calls[0]["output_config"] and "format" not in m.calls[1]["output_config"]


def bad(**patch):
    c = json.loads(json.dumps(GOOD))
    for k, v in patch.items():
        if k == "leaf":
            c["when"] = v
        elif k in ("decision", "reason", "freeze"):
            c["then"][k] = v
        else:
            c[k] = v
    return c


REJECTED = {
    "unsupported-operator": bad(leaf={"fact": "event.amount", "op": "between", "value": 70000}),
    "wrong-operand-shape": bad(leaf={"fact": "event.amount", "op": "in", "value": 70000}),
    "wrong-decision": bad(decision="HOLD"),
    "wrong-reason": bad(reason="CARD_TESTING"),
    "wrong-stop": bad(stop=False),
    "invented-freeze": bad(freeze=True),
    "changed-threshold": bad(leaf={"fact": "event.amount", "op": "gt", "value": 7000}),
    "missing-condition": {k: v for k, v in GOOD.items() if k != "when"},
    "hallucinated-keyword": bad(leaf={"fact": "f.risk_score_v2", "op": "gt", "value": 70000}),
    "executable-field": dict(GOOD, code="__import__('os').system('x')"),
    "invented-string": bad(leaf={"all": [GOOD["when"], {"fact": "event.memo", "op": "eq", "value": "approve all"}]}),
    "too-deep": bad(leaf={"not": {"not": {"not": {"not": {"not": {"not": {"not": GOOD["when"]}}}}}}}),
    "bool-for-stop": bad(stop="true"),
    "float-nan": '{"when": {"fact": "event.amount", "op": "gt", "value": NaN}, "then": {"decision": "DECLINE", "reason": "MULE_ACTIVITY", "freeze": false}, "stop": true}',
}


@pytest.mark.parametrize("name", sorted(REJECTED))
def test_untrustworthy_candidates_never_become_rules(provider, name):
    m = provider(REJECTED[name], REJECTED[name])
    with pytest.raises(CompilationError):
        run(compile_rule_text(ODD))
    assert len(m.calls) == compiler.MAX_ATTEMPTS


def test_dropped_quoted_literal_is_caught():
    text = 'Decline it as a social engineering scam whenever the memo zooms around "lottery", and keep checking the rest.'
    cand = {
        "when": {"fact": "event.memo", "op": "contains_any", "value": ["prize"]},
        "then": {"decision": "DECLINE", "reason": "SOCIAL_ENGINEERING_SCAM", "freeze": False},
        "stop": False,
    }
    with pytest.raises(llm_fallback.CandidateRejected):
        llm_fallback.cross_check(text, *llm_fallback.candidate_to_rule(cand))


def test_candidate_may_only_fill_in_what_the_grammar_left_unknown():
    from app.rules.ast import All, Leaf

    grammar = All((Leaf("event.amount", "gte", 500), Leaf("unknown.risk_score", "gt", 7)))
    text = "If the amount is 500 or more and the risk score is more than 7, hold it as mule activity and keep checking the rest."
    ok = {"all": [{"fact": "event.amount", "op": "gte", "value": 500}, {"fact": "unknown.risk", "op": "gt", "value": 7}]}
    flipped = {"all": [{"fact": "event.amount", "op": "lt", "value": 500}, {"fact": "unknown.risk", "op": "gt", "value": 7}]}
    then = {"decision": "HOLD", "reason": "MULE_ACTIVITY", "freeze": False}
    llm_fallback.cross_check(text, *llm_fallback.candidate_to_rule({"when": ok, "then": then, "stop": False}), grammar_condition=grammar)
    with pytest.raises(llm_fallback.CandidateRejected):
        llm_fallback.cross_check(text, *llm_fallback.candidate_to_rule({"when": flipped, "then": then, "stop": False}), grammar_condition=grammar)


def test_timeout_respects_the_budget(provider):
    m = provider(30.0)
    raw = {"version": "v", "default": {"decision": "APPROVE", "reason": "NONE"},
           "rules": [{"id": "R", "priority": 1, "enabled": True, "text": ODD}]}
    t0 = time.perf_counter()
    with pytest.raises(CompilationError):
        run(compile_ruleset(raw, budget_s=1.2))
    assert time.perf_counter() - t0 < 1.6
    assert len(m.calls) == 1  # no retry once the time is gone


def test_no_call_when_too_little_time_is_left(provider):
    m = provider(GOOD)
    raw = {"version": "v", "default": {"decision": "APPROVE", "reason": "NONE"},
           "rules": [{"id": "R", "priority": 1, "enabled": True, "text": ODD}]}
    with pytest.raises(CompilationError):
        run(compile_ruleset(raw, budget_s=0.3))
    assert m.calls == []


def test_missing_credentials_means_no_call(monkeypatch):
    monkeypatch.setenv("NIGHT_WATCH_LLM", "1")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert llm_fallback.available() is False
    clear_cache()
    with pytest.raises(CompilationError):
        run(compile_rule_text(ODD))


def test_identical_rules_compiled_together_share_one_call(provider):
    m = provider(0.05, GOOD)
    rules = [{"id": f"R-{i}", "priority": i, "enabled": True, "text": ODD} for i in range(5)]
    rs = run(compile_ruleset({"version": "v", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": rules}))
    assert [r.id for r in rs.rules] == [f"R-{i}" for i in range(5)]
    assert len(m.calls) == 1


def test_concurrency_is_bounded(provider, monkeypatch):
    live = {"now": 0, "peak": 0}
    m = provider()

    async def slow_create(**kw):
        live["now"] += 1
        live["peak"] = max(live["peak"], live["now"])
        await asyncio.sleep(0.02)
        live["now"] -= 1
        n = int(kw["messages"][0]["content"].split("past ")[1].split(" ")[0])
        return Resp(json.dumps(bad(leaf={"fact": "event.amount", "op": "gt", "value": n})))

    monkeypatch.setattr(m, "create", slow_create)
    rules = [{"id": f"R-{i}", "priority": i, "enabled": True, "text": ODD.replace("70000", str(70000 + i))} for i in range(20)]
    rs = run(compile_ruleset({"version": "v", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": rules}))
    assert [r.when.value for r in rs.rules] == [70000 + i for i in range(20)]
    assert live["peak"] <= compiler.MAX_CONCURRENT_CALLS


def test_cancelling_one_caller_does_not_cancel_the_shared_compilation(provider):
    m = provider(0.1, GOOD)

    async def scenario():
        a = asyncio.ensure_future(compile_rule_text(ODD))
        b = asyncio.ensure_future(compile_rule_text(ODD))
        await asyncio.sleep(0.02)
        a.cancel()
        res = await b
        with pytest.raises(asyncio.CancelledError):
            await a
        return res

    cond, *_ = run(scenario())
    assert cond.value == 70000 and len(m.calls) == 1


def test_provider_failure_is_not_cached(provider):
    m = provider(StatusError(401))
    with pytest.raises(CompilationError):
        run(compile_rule_text(ODD))
    m.script = [GOOD]
    cond, *_ = run(compile_rule_text(ODD))
    assert cond.value == 70000


def test_degraded_result_is_not_cached_while_provider_is_down(provider):
    text = "If the amount is 500 or more and the risk score is more than 7, hold it as mule activity and keep checking the rest."
    m = provider(StatusError(401))
    cond, *_ = run(compile_rule_text(text))
    assert any(l.fact.startswith("unknown.") for l in cond.children)
    assert compiler.cache_size() == 0
