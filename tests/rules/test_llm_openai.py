"""OpenAI provider path, offline.

The real ``openai`` SDK is used, but its HTTP traffic goes to an in-process
fake (httpx2.MockTransport), so request shape, SDK error classes, timeouts
and finish reasons are exercised without a key or network.
"""
import asyncio
import json
import pathlib

import httpx2 as httpx
import openai
import pytest

from app.rules import compiler, llm_fallback  # noqa: E402
from app.rules.compiler import CompilationError, clear_cache, compile_rule_text, compile_ruleset  # noqa: E402
from app.rules.evaluator import evaluate_rules  # noqa: E402

ODD = "Whenever the customer’s spending zooms past 70000 Taka, decline it as mule activity and don't check any further rules."
GOOD = {
    "when": {"fact": "event.amount", "op": "gt", "value": 70000},
    "then": {"decision": "DECLINE", "reason": "MULE_ACTIVITY", "freeze": False},
    "stop": True,
}


def completion(content, finish="stop", refusal=None):
    return {
        "id": "x", "object": "chat.completion", "created": 0, "model": "test-model",
        "choices": [{"index": 0, "finish_reason": finish,
                     "message": {"role": "assistant", "content": content, "refusal": refusal}}],
        "usage": {"prompt_tokens": 1200, "completion_tokens": 80, "total_tokens": 1280,
                  "prompt_tokens_details": {"cached_tokens": 1024}, "completion_tokens_details": {"reasoning_tokens": 16}},
    }


class Server:
    def __init__(self, *script):
        self.script = list(script)
        self.requests = []

    async def __call__(self, request):
        body = json.loads(request.content)
        self.requests.append({"body": body, "auth": request.headers.get("authorization", "")})
        step = self.script.pop(0) if self.script else completion(json.dumps(GOOD))
        if isinstance(step, (int, float)):
            await asyncio.sleep(step)
            step = completion(json.dumps(GOOD))
        if isinstance(step, Exception):
            raise step
        if isinstance(step, tuple):
            return httpx.Response(step[0], json={"error": {"message": step[1], "type": "x"}})
        return httpx.Response(200, json=step)


@pytest.fixture
def server(monkeypatch):
    def install(*script):
        srv = Server(*script)
        monkeypatch.delenv("NIGHT_WATCH_LLM", raising=False)
        monkeypatch.delenv("NIGHT_WATCH_LLM_PROVIDER", raising=False)
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")
        monkeypatch.delenv("NIGHT_WATCH_LLM_MODEL", raising=False)
        monkeypatch.setattr(compiler, "RETRY_PAUSE_S", 0.0)
        monkeypatch.setattr(
            llm_fallback, "_get_client",
            lambda: openai.AsyncOpenAI(api_key="sk-test-not-real", base_url="http://fake.test/v1", max_retries=0,
                                       http_client=httpx.AsyncClient(transport=httpx.MockTransport(srv))),
        )
        llm_fallback.reset_usage()
        clear_cache()
        return srv

    yield install
    clear_cache()


def run(c):
    return asyncio.run(c)


def test_available_uses_openai_defaults_with_a_key(monkeypatch):
    monkeypatch.delenv("NIGHT_WATCH_LLM_PROVIDER", raising=False)
    monkeypatch.delenv("NIGHT_WATCH_LLM", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.delenv("NIGHT_WATCH_LLM_MODEL", raising=False)
    assert llm_fallback.available() is True
    assert llm_fallback.current_model() == "gpt-4.1-mini"
    monkeypatch.setenv("NIGHT_WATCH_LLM_MODEL", "m")
    assert llm_fallback.current_model() == "m"
    monkeypatch.delenv("OPENAI_API_KEY")
    assert llm_fallback.available() is False
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("NIGHT_WATCH_LLM", "0")
    assert llm_fallback.available() is False
    monkeypatch.setenv("NIGHT_WATCH_LLM", "1")
    monkeypatch.setenv("NIGHT_WATCH_LLM_PROVIDER", "someone-else")
    assert llm_fallback.available() is False


def test_request_shape_and_usage(server):
    srv = server(completion(json.dumps(GOOD)))
    cond, outcome, stop = run(compile_rule_text(ODD))
    assert cond.to_dict() == GOOD["when"] and stop is True
    body = srv.requests[0]["body"]
    assert body["model"] == "gpt-4.1-mini"
    assert body["response_format"]["type"] == "json_schema" and body["response_format"]["json_schema"]["strict"] is True
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert body["messages"][1]["content"] == "RULE TEXT:\n" + ODD
    assert "temperature" not in body
    assert llm_fallback.USAGE == {"calls": 1, "input_tokens": 1200, "cached_input_tokens": 1024, "output_tokens": 80, "reasoning_tokens": 16}


def test_key_goes_only_in_the_auth_header(server):
    srv = server(completion(json.dumps(GOOD)))
    run(compile_rule_text(ODD))
    assert srv.requests[0]["auth"] == "Bearer sk-test-not-real"
    assert "sk-test-not-real" not in json.dumps(srv.requests[0]["body"])


@pytest.mark.parametrize(
    "first",
    [(429, "rate limited"), (500, "boom"), (503, "overloaded"), httpx.ConnectError("refused"),
     completion('{"when": {"fact"'), completion("plain words"), completion(json.dumps(GOOD)[:30], finish="length")],
    ids=["429", "500", "503", "connection", "truncated", "not-json", "cut-off"],
)
def test_transient_trouble_gets_one_retry(server, first):
    srv = server(first, completion(json.dumps(GOOD)))
    assert run(compile_rule_text(ODD))[0].value == 70000
    assert len(srv.requests) == 2


@pytest.mark.parametrize("status", [401, 403, 404])
def test_auth_and_missing_model_errors_fail_fast(server, status):
    srv = server((status, "nope"), completion(json.dumps(GOOD)))
    with pytest.raises(CompilationError):
        run(compile_rule_text(ODD))
    assert len(srv.requests) == 1


def test_schema_rejected_falls_back_to_json_mode(server):
    srv = server((400, "schema not supported"), completion(json.dumps(GOOD)))
    run(compile_rule_text(ODD))
    assert srv.requests[0]["body"]["response_format"]["type"] == "json_schema"
    assert srv.requests[1]["body"]["response_format"] == {"type": "json_object"}


def test_refusal_and_content_filter(server):
    srv = server(completion(None, refusal="I can't help"), completion(None, finish="content_filter"))
    with pytest.raises(CompilationError):
        run(compile_rule_text(ODD))
    assert len(srv.requests) == 2


def test_wrong_answer_is_rejected(server):
    wrong = dict(GOOD, when={"fact": "event.amount", "op": "gte", "value": 7000})
    server(completion(json.dumps(wrong)), completion(json.dumps(wrong)))
    with pytest.raises(CompilationError):
        run(compile_rule_text(ODD))


def test_slow_server_is_cut_off_by_the_budget(server):
    import time

    server(20.0)
    raw = {"version": "v", "default": {"decision": "APPROVE", "reason": "NONE"},
           "rules": [{"id": "R", "priority": 1, "enabled": True, "text": ODD}]}
    t = time.perf_counter()
    with pytest.raises(CompilationError):
        run(compile_ruleset(raw, budget_s=1.5))
    assert time.perf_counter() - t < 2.0


def test_grammar_rules_never_call_the_provider(server):
    srv = server()
    raw = {"version": "v", "default": {"decision": "APPROVE", "reason": "NONE"},
           "rules": [{"id": "R", "priority": 1, "enabled": True,
                      "text": "If the amount is 500 Taka or more, hold it for the analysts as mule activity, and keep checking the rest."}]}
    run(compile_ruleset(raw))
    assert srv.requests == []


def test_no_ai_call_during_transaction_evaluation(server, monkeypatch):
    srv = server(completion(json.dumps(GOOD)))
    raw = {"version": "v", "default": {"decision": "APPROVE", "reason": "NONE"},
           "rules": [{"id": "R", "priority": 1, "enabled": True, "text": ODD}]}
    rs = run(compile_ruleset(raw))
    assert len(srv.requests) == 1

    def explode(*a, **k):
        raise AssertionError("AI client touched during evaluation")

    monkeypatch.setattr(llm_fallback, "_get_client", explode)
    monkeypatch.setattr(llm_fallback, "translate", explode)
    for amount in (1, 70000, 70001, None, "70001", True):
        evaluate_rules(rs, {"event.amount": amount}.get)
    assert len(srv.requests) == 1


def test_evaluator_source_has_no_ai_imports():
    src = (pathlib.Path(__file__).resolve().parents[2] / "app" / "rules" / "evaluator.py").read_text(encoding="utf-8")
    src += (pathlib.Path(__file__).resolve().parents[2] / "app" / "rules" / "operators.py").read_text(encoding="utf-8")
    for word in ("llm_fallback", "openai", "anthropic", "compile_rule_text"):
        assert word not in src
