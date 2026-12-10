"""Evaluator tests with a dictionary fact resolver (no T1/T3 code needed)."""
import asyncio

from app.rules.ast import All, AnyOf, CompiledRule, CompiledRuleset, Leaf, Not, Outcome
from app.rules.compiler import compile_ruleset
from app.rules.evaluator import aggregate_matches, collect_fact_dependencies, evaluate_rules, explain


class Facts:
    """Dictionary resolver that records how often each keyword is asked for."""

    def __init__(self, values):
        self.values = values
        self.calls = {}

    def __call__(self, key):
        self.calls[key] = self.calls.get(key, 0) + 1
        return self.values.get(key)


def ruleset(*rules, default=("APPROVE", "NONE")):
    rules = tuple(rules)
    return CompiledRuleset("T", Outcome(*default), rules, collect_fact_dependencies(rules))


def rule(id, when, decision="HOLD", reason="ACCOUNT_TAKEOVER", freeze=False, stop=False, priority=10):
    return CompiledRule(id, priority, when, Outcome(decision, reason, freeze), stop)


def test_default_when_nothing_matches_and_facts_still_echoed():
    rs = ruleset(rule("r1", Leaf("f.out_count_10m", "gte", 1)), default=("HOLD", "MULE_ACTIVITY"))
    res = evaluate_rules(rs, Facts({"f.out_count_10m": 0}))
    assert (res.decision, res.reason_codes, res.matched_rules) == ("HOLD", ["MULE_ACTIVITY"], [])
    assert res.facts == {"f.out_count_10m": 0}
    assert res.freeze_requested is False


def test_stop_blocks_later_rules_but_their_facts_are_echoed():
    rs = ruleset(
        rule("a", Leaf("event.amount", "gte", 10), decision="DECLINE", freeze=True, stop=True),
        rule("b", Leaf("f.failed_logins_45m", "gte", 2)),
    )
    f = Facts({"event.amount": 50, "f.failed_logins_45m": 5})
    res = evaluate_rules(rs, f)
    assert res.matched_rules == ["a"]
    assert res.decision == "DECLINE" and res.freeze_requested is True
    # event.* never echoed; later rule's feature echoed although not evaluated
    assert res.facts == {"f.failed_logins_45m": 5}


def test_non_matching_stop_rule_has_no_effect():
    rs = ruleset(
        rule("a", Leaf("event.amount", "gte", 1000), stop=True),
        rule("b", Leaf("event.amount", "gte", 10), decision="DECLINE", reason="MULE_ACTIVITY"),
    )
    res = evaluate_rules(rs, Facts({"event.amount": 50}))
    assert res.matched_rules == ["b"] and res.decision == "DECLINE"


def test_short_circuited_branch_fact_is_echoed_with_null_when_missing():
    rs = ruleset(rule("a", AnyOf((Leaf("event.amount", "gte", 1), Leaf("account.balance", "lt", 5)))))
    res = evaluate_rules(rs, Facts({"event.amount": 5}))
    assert res.matched_rules == ["a"]
    assert res.facts == {"account.balance": None}


def test_each_fact_resolved_once():
    rs = ruleset(
        rule("a", All((Leaf("f.out_sum_30m", "gte", 1), Leaf("f.out_sum_30m", "lte", 99)))),
        rule("b", Leaf("f.out_sum_30m", "gte", 5)),
    )
    f = Facts({"f.out_sum_30m": 10})
    evaluate_rules(rs, f)
    assert f.calls == {"f.out_sum_30m": 1}


def test_unknown_fact_is_missing_and_never_echoed():
    rs = ruleset(
        rule("a", Leaf("unknown.risk_score", "neq", 5)),
        rule("b", Not(Leaf("unknown.risk_score", "neq", 5)), decision="DECLINE"),
        rule("c", Leaf("unknown.risk_score", "is_missing", None), reason="MULE_ACTIVITY"),
    )
    f = Facts({"unknown.risk_score": 99})
    res = evaluate_rules(rs, f)
    assert res.matched_rules == ["b", "c"]
    assert "unknown.risk_score" not in f.calls
    assert res.facts == {}


def test_empty_groups():
    rs = ruleset(rule("a", All(())), rule("b", AnyOf(()), decision="DECLINE"))
    res = evaluate_rules(rs, Facts({}))
    assert res.matched_rules == ["a"]


def test_decline_wins_and_only_decline_reasons_are_returned():
    matched = [
        CompiledRule("x", 1, All(()), Outcome("HOLD", "ACCOUNT_TAKEOVER", False), False),
        CompiledRule("y", 2, All(()), Outcome("DECLINE", "MULE_ACTIVITY", True), False),
        CompiledRule("z", 3, All(()), Outcome("APPROVE", "NONE"), False),
    ]
    decision, reasons, freeze = aggregate_matches(matched, Outcome("APPROVE", "NONE"))
    assert decision == "DECLINE" and freeze is True
    assert reasons == ["MULE_ACTIVITY"]


def test_reason_codes_dedup_and_none_dropped():
    matched = [
        CompiledRule("x", 1, All(()), Outcome("HOLD", "NONE"), False),
        CompiledRule("y", 2, All(()), Outcome("HOLD", "CARD_TESTING"), False),
        CompiledRule("z", 3, All(()), Outcome("HOLD", "CARD_TESTING"), False),
    ]
    assert aggregate_matches(matched, Outcome("APPROVE", "NONE")) == ("HOLD", ["CARD_TESTING"], False)


def test_none_is_returned_when_the_winning_rule_has_no_reason():
    matched = [
        CompiledRule("x", 1, All(()), Outcome("HOLD", "CARD_TESTING"), False),
        CompiledRule("y", 2, All(()), Outcome("DECLINE", "NONE"), False),
    ]
    assert aggregate_matches(matched, Outcome("APPROVE", "NONE")) == ("DECLINE", ["NONE"], False)


def test_priority_then_id_codepoint_order_and_disabled_excluded():
    raw = {
        "version": "V",
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [
            {"id": "b", "priority": 1, "enabled": True,
             "text": "If the amount is 1 or more, hold it as mule activity and keep checking the rest."},
            {"id": "B", "priority": 1, "enabled": True,
             "text": "If the amount is 1 or more, hold it as card testing and keep checking the rest."},
            {"id": "a", "priority": 2, "enabled": True,
             "text": "If the amount is 1 or more, approve it with no fraud reason and keep checking the rest."},
            {"id": "off", "priority": 0, "enabled": False,
             "text": "If the customer could still spend less than 5 Taka, decline it as mule activity and don't check any further rules."},
        ],
    }
    rs = asyncio.run(compile_ruleset(raw, use_fallback=False))
    res = evaluate_rules(rs, Facts({"event.amount": 5, "account.balance": 1}))
    assert res.matched_rules == ["B", "b", "a"]  # "B" (U+0042) < "b" (U+0062)
    assert res.reason_codes == ["CARD_TESTING", "MULE_ACTIVITY"]
    assert res.facts == {}  # disabled rule's account.balance is not echoed


def test_explanation_is_deterministic_and_faithful():
    rs = ruleset(rule("R", Leaf("f.out_count_10m", "gte", 0)))
    res = evaluate_rules(rs, Facts({"f.out_count_10m": 0}))
    text = explain(res)
    assert text == explain(res)
    assert "R" in text and "f.out_count_10m=0" in text
    assert "rules said HOLD" in explain(res, "APPROVE", ["HOLD_CAPACITY_EXCEEDED"])
