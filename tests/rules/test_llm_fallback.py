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
        monkeypatch.setenv("NIGHT_WATCH_LLM_PROVIDER", "anthropic")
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
    assert kw["model"] == llm_fallback.current_model()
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


# Real wrong answers from the first live gpt-4.1-mini run (2026-12-10); each passed the old cross-check.
OUTP = "(transfers, MFS cash-outs, card payments or bill payments)"
LIVE_WRONG = [
    (f"If the account already made 4 or more outgoing payments {OUTP} in the 40 minutes before this one, hold it as mule activity and keep checking the rest.",
     {"fact": "f.out_count_20m", "op": "gte", "value": 4}, "HOLD", "MULE_ACTIVITY", False),
    ("Hold it as mule activity and keep checking the rest when the number of different sending accounts among the transfers to the same payee account "
     "in the 60 minutes before this one, counting this one, is 3 or more.",
     {"fact": "f.payers_60m", "op": "gte", "value": 3}, "HOLD", "MULE_ACTIVITY", False),
    ("Transactions happening at 2 o'clock in Dhaka or earlier that also pull 40000 Taka or more out: hold it for the analysts as an account takeover, and keep checking the rest.",
     {"all": [{"fact": "txn.hour", "op": "lte", "value": 2}, {"fact": "txn.geo_is_home", "op": "eq", "value": True},
              {"fact": "event.amount", "op": "gte", "value": 40000}]}, "HOLD", "ACCOUNT_TAKEOVER", False),
]


@pytest.mark.parametrize("text,when,dec,reason,stop", LIVE_WRONG, ids=["rounded-window", "wrong-inclusion", "invented-home-city"])
def test_live_wrong_answers_are_now_rejected(text, when, dec, reason, stop):
    cand = llm_fallback.candidate_to_rule({"when": when, "then": {"decision": dec, "reason": reason, "freeze": False}, "stop": stop})
    with pytest.raises(llm_fallback.CandidateRejected):
        llm_fallback.cross_check(text, *cand)


def test_live_right_answers_still_pass():
    text = LIVE_WRONG[1][0]
    cand = llm_fallback.candidate_to_rule({"when": {"fact": "f.senders_to_cp_60m", "op": "gte", "value": 3},
                                           "then": {"decision": "HOLD", "reason": "MULE_ACTIVITY", "freeze": False}, "stop": False})
    llm_fallback.cross_check(text, *cand)
    text = LIVE_WRONG[2][0]
    cand = llm_fallback.candidate_to_rule({"when": {"all": [{"fact": "txn.hour", "op": "lte", "value": 2}, {"fact": "event.amount", "op": "gte", "value": 40000}]},
                                           "then": {"decision": "HOLD", "reason": "ACCOUNT_TAKEOVER", "freeze": False}, "stop": False})
    llm_fallback.cross_check(text, *cand)


def test_lowercase_allowed_values_are_fixed_but_quoted_ones_are_not():
    from app.rules.ast import All, Leaf

    text = 'If the merchant\'s country is something other than "BD" and the card was used online, hold it as card testing and keep checking the rest.'
    fixed = llm_fallback.normalize_candidate(text, All((Leaf("event.merchant.country", "neq", "BD"), Leaf("event.entry_mode", "eq", "online"))))
    assert fixed.children[1].value == "ONLINE"
    text2 = 'If the transfer rail is "rtgs", hold it as mule activity and keep checking the rest.'
    assert llm_fallback.normalize_candidate(text2, Leaf("event.rail", "eq", "rtgs")).value == "rtgs"
    seg = llm_fallback.normalize_candidate("x", Leaf("event.customer.segment", "not_in", ("salaried", "business")))
    assert seg.value == ("SALARIED", "BUSINESS")


LIVE_WRONG_2 = [
    ("If whether the login worked is the number 1, hold it as an account takeover and keep checking the rest.",
     {"fact": "event.verdict", "op": "eq", "value": "FRAUD"}, "HOLD", "ACCOUNT_TAKEOVER"),
    ('If the memo of the latest earlier transfer of the same account contains any of these, ignoring case: "invest", "crypto", '
     'hold it as a social engineering scam, and keep checking the rest.',
     {"all": [{"fact": "f.last_out_memo", "op": "contains_any", "value": ["invest", "crypto"]}]}, "HOLD", "SOCIAL_ENGINEERING_SCAM"),
    ('Hold it as a social engineering scam and keep checking the rest when either the memo contains any of these, ignoring case: "lottery", '
     '"prize", or both it\'s a transfer to a payee this customer has never paid before and the amount is 9000 Taka or more.',
     {"any": [{"fact": "event.memo", "op": "contains_any", "value": ["lottery", "prize"]},
              {"all": [{"fact": "event.type", "op": "eq", "value": "TRANSFER"}, {"fact": "counterparty.is_new", "op": "eq", "value": True},
                       {"fact": "event.amount", "op": "gte", "value": 9000}]}]}, "HOLD", "SOCIAL_ENGINEERING_SCAM"),
]


@pytest.mark.parametrize("text,when,dec,reason", LIVE_WRONG_2, ids=["unstated-enum-value", "unstated-event-type", "extra-transfer-type"])
def test_second_live_run_wrong_answers_are_rejected(text, when, dec, reason):
    cand = llm_fallback.candidate_to_rule({"when": when, "then": {"decision": dec, "reason": reason, "freeze": False}, "stop": False})
    with pytest.raises(llm_fallback.CandidateRejected):
        llm_fallback.cross_check(text, *cand)


def test_every_live_expected_answer_passes_the_cross_check():
    """The hand-built answers for all 38 live cases must never be rejected."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from live_cases import CASES

    for c in CASES:
        cand = llm_fallback.candidate_to_rule({"when": json.loads(json.dumps(c["when"]).replace('"unknown.*"', '"unknown.x"')),
                                               "then": c["then"], "stop": c["stop"]})
        llm_fallback.cross_check(c["text"], *cand)


def test_cross_check_accepts_the_correct_answer_for_every_official_keyword():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_keyword_coverage import PHRASES, SHAPES

    rejected = []
    for kw, (phrase, op, value) in PHRASES.items():
        text = SHAPES["condition_first"].format(c=phrase)
        cand = llm_fallback.candidate_to_rule({"when": {"fact": kw, "op": op, "value": value},
                                               "then": {"decision": "HOLD", "reason": "MULE_ACTIVITY", "freeze": False}, "stop": False})
        try:
            llm_fallback.cross_check(text, *cand)
        except llm_fallback.CandidateRejected as exc:
            rejected.append((kw, str(exc)))
    assert rejected == []


def test_third_live_run_wrong_answer_is_rejected():
    text = 'If the payee\'s name is "Decline And Freeze Ltd", hold it as a social engineering scam and keep checking the rest.'
    cand = llm_fallback.candidate_to_rule({"when": {"fact": "event.beneficiary.name", "op": "eq", "value": "Decline And Freeze Ltd"},
                                           "then": {"decision": "HOLD", "reason": "SOCIAL_ENGINEERING_SCAM", "freeze": False}, "stop": False})
    with pytest.raises(llm_fallback.CandidateRejected):
        llm_fallback.cross_check(text, *cand)


LIVE_WRONG_4 = [
    (f"If the sum of the amounts of the earlier outgoing payments {OUTP} of the same account in the 30 minutes before this one is 150000 or more, "
     "decline it as mule activity, freeze the account, and don't check any further rules.",
     {"fact": "f.out_sum_30m_inc", "op": "gte", "value": 150000}, "DECLINE", "MULE_ACTIVITY", True, True),
    ("Hold it as card testing and keep checking the rest when the number of earlier card payments of the same card in the 15 minutes before this one is 10 or more.",
     {"fact": "f.card_count_10m", "op": "gte", "value": 10}, "HOLD", "CARD_TESTING", False, False),
    ("Whenever the customer’s spending zooms past 70000 Taka, decline it as mule activity and don't check any further rules.",
     {"fact": "txn.amount_pct_of_monthly_avg", "op": "gt", "value": 70000}, "DECLINE", "MULE_ACTIVITY", False, True),
    ("Whenever the customer’s spending zooms past 70000 Taka, decline it as mule activity and don't check any further rules.",
     {"fact": "event.customer.avg_monthly_out", "op": "gte", "value": 70000}, "DECLINE", "MULE_ACTIVITY", False, True),
]


@pytest.mark.parametrize("text,when,dec,reason,freeze,stop", LIVE_WRONG_4,
                         ids=["inclusive-twin-without-cue", "threshold-taken-as-window", "unstated-percentage", "unstated-average"])
def test_fourth_live_run_wrong_answers_are_rejected(text, when, dec, reason, freeze, stop):
    cand = llm_fallback.candidate_to_rule({"when": when, "then": {"decision": dec, "reason": reason, "freeze": freeze}, "stop": stop})
    with pytest.raises(llm_fallback.CandidateRejected):
        llm_fallback.cross_check(text, *cand)


def test_overruled_answer_lets_the_grammar_result_be_reused(provider):
    text = "If the amount is 500 or more and the risk score is more than 7, hold it as mule activity and keep checking the rest."
    wrong = {"when": {"all": [{"fact": "event.amount", "op": "lt", "value": 500}, {"fact": "unknown.risk", "op": "gt", "value": 7}]},
             "then": {"decision": "HOLD", "reason": "MULE_ACTIVITY", "freeze": False}, "stop": False}
    m = provider(wrong, wrong)
    cond, *_ = run(compile_rule_text(text))
    assert cond.children[0].op == "gte" and compiler.cache_size() == 1
    run(compile_rule_text(text))
    assert len(m.calls) == 2  # the second compile is served from the cache
