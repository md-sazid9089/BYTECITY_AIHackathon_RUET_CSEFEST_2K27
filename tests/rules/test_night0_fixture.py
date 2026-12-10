"""Night 0 read from the official fixture file, then mutated.

The fixture lives at the repository root (``Night_Watch_Night_0.json``) on
main; set NIGHT_WATCH_FIXTURE to point elsewhere.  Nothing here is copied
into production code: rule texts, thresholds and answers come from the file.
"""
import json
import os
import pathlib

import pytest

from app.rules.compiler import clear_cache, compile_ruleset_sync
from app.rules.evaluator import evaluate_rules

ROOT = pathlib.Path(__file__).resolve().parents[2]
FIXTURE = pathlib.Path(os.environ.get("NIGHT_WATCH_FIXTURE", ROOT / "Night_Watch_Night_0.json"))

pytestmark = pytest.mark.skipif(not FIXTURE.exists(), reason="Night 0 fixture not in this checkout (it is on main)")

# Reference ASTs from Rule Language p8, written independently of the compiler.
ATO02 = {
    "all": [
        {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},
        {"fact": "counterparty.is_new", "op": "eq", "value": True},
        {"any": [
            {"fact": "event.amount", "op": "gte", "value": 50000},
            {"fact": "f.out_count_10m", "op": "gte", "value": 1},
        ]},
    ]
}
ATO03 = {
    "all": [
        {"fact": "f.failed_logins_45m", "op": "gte", "value": 2},
        {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},
    ]
}


def load():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def rulesets(doc):
    out = []
    for d in doc["deliveries"]:
        e = d["event"]
        if e["type"] == "SESSION_START":
            out.append((e["seq"], e["config"]["rules"]))
        elif e["type"] == "RULES_UPDATE":
            out.append((e["seq"], e["rules"]))
    return out


def scored_money_events(doc):
    return [d for d in doc["deliveries"] if "facts" in d["body"]]


def active_ruleset(doc, seq):
    return [rs for s, rs in rulesets(doc) if s < seq][-1]


def compiled(raw):
    clear_cache()
    return compile_ruleset_sync(raw, use_fallback=False)


def facts_resolver(facts):
    return lambda k: facts.get(k)


def test_both_versions_of_ato02_and_ato03_match_the_reference():
    doc = load()
    (_, r1), (_, r2) = rulesets(doc)
    c1, c2 = compiled(r1), compiled(r2)
    by_id1 = {r.id: r for r in c1.rules}
    by_id2 = {r.id: r for r in c2.rules}
    for rule in (by_id1["R-ATO-02"], by_id2["R-ATO-02"]):
        assert rule.when.to_dict() == ATO02
        assert (rule.then.decision, rule.then.reason, rule.then.freeze, rule.stop) == ("DECLINE", "ACCOUNT_TAKEOVER", True, True)
    r = by_id2["R-ATO-03"]
    assert r.when.to_dict() == ATO03
    assert (r.then.decision, r.then.reason, r.then.freeze, r.stop) == ("HOLD", "ACCOUNT_TAKEOVER", False, False)


def test_scored_money_events_match_the_fixture():
    doc = load()
    events = scored_money_events(doc)
    assert events, "fixture has no scored money event"
    for d in events:
        body = d["body"]
        rs = compiled(active_ruleset(doc, d["event"]["seq"]))
        res = evaluate_rules(rs, facts_resolver(body["facts"]))
        # Night 0 has no capacity or funds override, so the rule result is final.
        assert (res.decision, res.reason_codes, res.matched_rules) == (body["decision"], body["reason_codes"], body["matched_rules"])
        assert res.freeze_requested is False
        assert res.facts == body["facts"]
        assert list(res.facts) == list(rs.fact_dependencies)


def _t3():
    try:
        from app.contracts import FactContext
        from app.features import resolve_fact
    except Exception:
        return None
    return FactContext, resolve_fact


@pytest.mark.skipif(_t3() is None, reason="T1 contracts / T3 features not merged into this checkout")
def test_seq6_with_the_real_t3_resolver():
    FactContext, resolve_fact = _t3()
    doc = load()
    processed = sorted((d["event"] for d in doc["deliveries"]), key=lambda e: e["seq"])
    for d in scored_money_events(doc):
        ev = d["event"]
        history = tuple(e for e in processed if e["seq"] < ev["seq"] and e["type"] not in ("SESSION_START", "RULES_UPDATE", "SESSION_END"))
        acct = doc["deliveries"][0]["event"]["config"]["accounts"][0]
        ctx = FactContext(event=ev, history=history, available_balance=acct["balance"], confirmed_fraud_payees=frozenset())
        rs = compiled(active_ruleset(doc, ev["seq"]))
        res = evaluate_rules(rs, lambda k: resolve_fact(k, ctx))
        assert res.facts == d["body"]["facts"]
        assert (res.decision, res.reason_codes, res.matched_rules) == (d["body"]["decision"], d["body"]["reason_codes"], d["body"]["matched_rules"])


# ------------------------------------------------------------------ mutations
def seq6_facts():
    return dict(scored_money_events(load())[0]["body"]["facts"])


def r2_text(rule_id):
    _, r2 = rulesets(load())[-1]
    return next(r for r in r2["rules"] if r["id"] == rule_id)["text"]


def ruleset(*rules, default=("APPROVE", "NONE")):
    return {"version": "MUT", "default": {"decision": default[0], "reason": default[1]},
            "rules": [dict(id=i, priority=p, enabled=True, text=t) for i, p, t in rules]}


def test_mutated_threshold_moves_the_boundary():
    t = r2_text("R-ATO-03").replace("60 minutes ago or less", "14 minutes ago or less")
    rs = compiled(ruleset(("X", 1, t)))
    assert rs.rules[0].when.children[1].value == 14
    assert evaluate_rules(rs, facts_resolver(seq6_facts())).decision == "APPROVE"  # 15 > 14
    t = t.replace("14 minutes", "15 minutes")
    assert evaluate_rules(compiled(ruleset(("X", 1, t))), facts_resolver(seq6_facts())).decision == "HOLD"


def test_mutated_ids_and_priorities():
    rs = compiled(ruleset(("Z-ato-3", 1, r2_text("R-ATO-03")), ("A-ato-2", 2, r2_text("R-ATO-02"))))
    assert [r.id for r in rs.rules] == ["Z-ato-3", "A-ato-2"]
    res = evaluate_rules(rs, facts_resolver(seq6_facts()))
    assert res.matched_rules == ["Z-ato-3"]
    assert list(res.facts) == ["f.failed_logins_45m", "f.mins_since_sim_swap", "counterparty.is_new", "f.out_count_10m"]


def test_mutated_facts_make_the_stop_rule_win_and_still_echo_later_facts():
    f = seq6_facts()
    f["f.out_count_10m"] = 1
    rs = compiled(ruleset(("R-ATO-02", 10, r2_text("R-ATO-02")), ("R-ATO-03", 20, r2_text("R-ATO-03"))))
    res = evaluate_rules(rs, facts_resolver(f))
    assert (res.decision, res.reason_codes, res.matched_rules, res.freeze_requested) == ("DECLINE", ["ACCOUNT_TAKEOVER"], ["R-ATO-02"], True)
    assert res.facts["f.failed_logins_45m"] == 2


def test_mutated_outcome_and_default():
    t = r2_text("R-ATO-03").replace("hold it for the analysts as an account takeover, and keep checking the rest",
                                    "decline it as mule activity, freeze the account, and don't check any further rules")
    rs = compiled(ruleset(("R", 5, t), default=("HOLD", "CARD_TESTING")))
    res = evaluate_rules(rs, facts_resolver(seq6_facts()))
    assert (res.decision, res.reason_codes, res.freeze_requested) == ("DECLINE", ["MULE_ACTIVITY"], True)
    f = seq6_facts()
    f["f.failed_logins_45m"] = 1
    res = evaluate_rules(rs, facts_resolver(f))
    assert (res.decision, res.reason_codes, res.matched_rules, res.freeze_requested) == ("HOLD", ["CARD_TESTING"], [], False)
