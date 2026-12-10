"""Compilation lifecycle, cache keys, immutability and evaluator edge cases."""
import asyncio
import dataclasses

import pytest

from app.rules import compiler
from app.rules.compiler import CompilationError, clear_cache, compile_ruleset, compile_ruleset_sync, default_only
from app.rules.evaluator import aggregate_matches, evaluate_rules

AMT = "If the amount is {n} Taka or more, {o}"
HOLD_MULE = "hold it for the analysts as mule activity, and keep checking the rest."
DECLINE_STOP = "decline it as an account takeover, freeze the account, and don't check any further rules."
SIM = "If the customer's SIM was swapped 60 minutes ago or less, hold it as an account takeover, and keep checking the rest."
FAILS = "If the customer has failed to log in 2 or more times in the 45 minutes before this event, hold it as an account takeover, and keep checking the rest."
GIBBERISH = "Purple elephants dance on Tuesdays."


def rs(*rules, default=("APPROVE", "NONE"), version="V"):
    out = []
    for r in rules:
        rid, pri, text, *rest = r
        out.append({"id": rid, "priority": pri, "enabled": rest[0] if rest else True, "text": text})
    return {"version": version, "default": {"decision": default[0], "reason": default[1]}, "rules": out}


def comp(raw):
    return compile_ruleset_sync(raw, use_fallback=False)


@pytest.fixture(autouse=True)
def fresh_cache():
    clear_cache()
    yield
    clear_cache()


# ------------------------------------------------------------ lifecycle
def test_default_only_keeps_the_real_default():
    d = default_only(rs(("R", 1, GIBBERISH), default=("HOLD", "MULE_ACTIVITY")))
    assert (d.default.decision, d.default.reason, d.rules, d.fact_dependencies) == ("HOLD", "MULE_ACTIVITY", (), ())
    res = evaluate_rules(d, lambda k: None)
    assert (res.decision, res.reason_codes, res.matched_rules, res.facts) == ("HOLD", ["MULE_ACTIVITY"], [], {})


def test_one_bad_enabled_rule_fails_the_whole_set():
    with pytest.raises(CompilationError) as e:
        comp(rs(("A", 1, SIM), ("B", 2, GIBBERISH), ("C", 3, FAILS)))
    assert "B" in str(e.value)


def test_disabled_gibberish_is_ignored_completely():
    c = comp(rs(("A", 1, SIM), ("B", 0, GIBBERISH, False), ("C", 2, AMT.format(n=5, o=HOLD_MULE), False)))
    assert [r.id for r in c.rules] == ["A"]
    assert c.fact_dependencies == ("f.mins_since_sim_swap",)


def test_no_rules_and_all_disabled_use_the_default():
    for raw in (rs(default=("DECLINE", "CARD_TESTING")), rs(("A", 1, SIM, False), default=("DECLINE", "CARD_TESTING"))):
        res = evaluate_rules(comp(raw), lambda k: 1)
        assert (res.decision, res.reason_codes, res.matched_rules, res.freeze_requested, res.facts) == ("DECLINE", ["CARD_TESTING"], [], False, {})


def test_compiled_rulesets_are_immutable():
    c = comp(rs(("A", 1, SIM)))
    with pytest.raises(dataclasses.FrozenInstanceError):
        c.rules[0].priority = 99
    with pytest.raises(dataclasses.FrozenInstanceError):
        c.rules[0].when.value = 1
    assert isinstance(c.rules, tuple) and isinstance(c.fact_dependencies, tuple)


def test_replacement_changes_dependencies_and_old_set_is_untouched():
    old = comp(rs(("A", 1, SIM)))
    new = comp(rs(("A", 1, FAILS)))
    assert old.fact_dependencies == ("f.mins_since_sim_swap",)
    assert new.fact_dependencies == ("f.failed_logins_45m",)
    facts = {"f.mins_since_sim_swap": 5, "f.failed_logins_45m": 0}
    assert evaluate_rules(new, facts.get).facts == {"f.failed_logins_45m": 0}
    assert evaluate_rules(old, facts.get).matched_rules == ["A"]


# ------------------------------------------------------------ cache
def test_same_text_different_ids_share_translation_but_keep_their_ids():
    c = comp(rs(("X-1", 2, SIM), ("X-2", 1, SIM)))
    assert [r.id for r in c.rules] == ["X-2", "X-1"]
    assert c.rules[0].when == c.rules[1].when


def test_same_id_changed_text_and_changed_threshold_recompile():
    a = comp(rs(("R", 1, AMT.format(n=500, o=HOLD_MULE))))
    b = comp(rs(("R", 1, AMT.format(n=501, o=HOLD_MULE))))
    c = comp(rs(("R", 1, AMT.format(n=500, o=DECLINE_STOP))))
    assert (a.rules[0].when.value, b.rules[0].when.value) == (500, 501)
    assert (a.rules[0].then.decision, c.rules[0].then.decision, c.rules[0].stop) == ("HOLD", "DECLINE", True)


def test_same_version_different_rules_are_not_confused():
    a = comp(rs(("R", 1, SIM), version="SAME"))
    b = comp(rs(("R", 1, FAILS), version="SAME"))
    assert a.rules[0].when != b.rules[0].when


def test_cache_key_has_compiler_and_registry_versions():
    comp(rs(("R", 1, SIM)))
    (key,) = list(compiler._CACHE)
    assert key == (compiler.COMPILER_VERSION, compiler.REGISTRY_DIGEST, SIM)


def test_failed_compile_then_fixed_text_succeeds():
    with pytest.raises(CompilationError):
        comp(rs(("R", 1, GIBBERISH)))
    assert comp(rs(("R", 1, SIM))).rules[0].id == "R"


def test_cache_is_bounded(monkeypatch):
    monkeypatch.setattr(compiler, "_CACHE_MAX", 3)
    for n in range(10):
        comp(rs(("R", 1, AMT.format(n=n + 1, o=HOLD_MULE))))
    assert compiler.cache_size() == 3


def test_many_concurrent_compilations_agree():
    raws = [rs(("A", 1, SIM), ("B", 2, FAILS), ("C", 3, AMT.format(n=i + 1, o=HOLD_MULE))) for i in range(30)]

    async def go():
        return await asyncio.gather(*(compile_ruleset(r, use_fallback=False) for r in raws))

    out = asyncio.run(go())
    assert [c.rules[2].when.value for c in out] == list(range(1, 31))
    assert all(c.rules[0].when == out[0].rules[0].when for c in out)


# ------------------------------------------------------------ evaluator edges
def test_unicode_id_order_is_code_point_order():
    texts = AMT.format(n=1, o=HOLD_MULE)
    c = comp(rs(("R-é", 1, texts), ("R-z", 1, texts), ("R-Z", 1, texts), ("R-10", 1, texts), ("R-9", 1, texts)))
    assert [r.id for r in c.rules] == sorted(["R-é", "R-z", "R-Z", "R-10", "R-9"])
    assert [r.id for r in c.rules] == ["R-10", "R-9", "R-Z", "R-z", "R-é"]


def test_negative_and_huge_priorities_sort_numerically():
    t = AMT.format(n=1, o=HOLD_MULE)
    c = comp(rs(("A", 10**20, t), ("B", -5, t), ("C", 0, t)))
    assert [r.id for r in c.rules] == ["B", "C", "A"]


def test_freeze_only_from_a_matching_decline():
    c = comp(rs(("D", 1, AMT.format(n=100000, o=DECLINE_STOP)), ("H", 2, AMT.format(n=1, o=HOLD_MULE))))
    res = evaluate_rules(c, {"event.amount": 500}.get)
    assert (res.decision, res.freeze_requested, res.matched_rules) == ("HOLD", False, ["H"])


def test_resolver_values_are_not_shared_between_events():
    c = comp(rs(("A", 1, SIM)))
    assert evaluate_rules(c, {"f.mins_since_sim_swap": 5}.get).matched_rules == ["A"]
    assert evaluate_rules(c, {"f.mins_since_sim_swap": 500}.get).matched_rules == []


def test_aggregation_policy_is_provisional_and_central():
    # PROVISIONAL (not in the official documents): most severe decision wins,
    # reasons in evaluation order without repeats, NONE dropped if others exist.
    from app.rules.ast import CompiledRule, Leaf, Outcome

    def r(i, d, reason, freeze=False):
        return CompiledRule(i, 1, Leaf("f.x", "eq", 1), Outcome(d, reason, freeze), False, "")

    out = aggregate_matches([r("a", "APPROVE", "NONE"), r("b", "HOLD", "MULE_ACTIVITY"), r("c", "DECLINE", "CARD_TESTING", True),
                             r("d", "HOLD", "MULE_ACTIVITY")], Outcome("APPROVE", "NONE"))
    assert out == ("DECLINE", ["MULE_ACTIVITY", "CARD_TESTING"], True)
