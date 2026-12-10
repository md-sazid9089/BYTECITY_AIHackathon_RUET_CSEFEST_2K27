"""Property-based and differential tests (fixed seeds, reproducible).

1. Random ASTs x random typed facts: production evaluator vs an independent
   reference evaluator written here from RL §1.3-1.4 (it imports nothing from
   app.rules.operators).
2. Algebraic laws of pure condition evaluation.
3. Compiler round trip: random expected ASTs are rendered into desk-style
   English by templates written here, compiled, and compared by behaviour on
   random fact assignments.  The production compiler never produces its own
   expected answers.
"""
import asyncio
import random
import unicodedata

import pytest

from app.rules.ast import All, AnyOf, Leaf, Not
from app.rules.compiler import clear_cache, compile_rule_text
from app.rules.evaluator import eval_condition

SEED = 20261210


# ------------------------------------------------------------- reference model
def ref_kind(v):
    if v is None:
        return "null"
    if type(v) is bool:
        return "bool"
    if type(v) is int:
        return "int"
    if type(v) is str:
        return "str"
    return "other"


def ref_leaf(op, fact, value):
    if op == "is_missing":
        return fact is None
    kf = ref_kind(fact)
    if kf in ("null", "other"):
        return False
    if op in ("eq", "neq"):
        if ref_kind(value) != kf:
            return False
        return (fact == value) if op == "eq" else (fact != value)
    if op in ("gt", "gte", "lt", "lte"):
        if kf != "int" or ref_kind(value) != "int":
            return False
        return {"gt": fact > value, "gte": fact >= value, "lt": fact < value, "lte": fact <= value}[op]
    if op in ("in", "not_in"):
        hit = any(ref_kind(x) == kf and x == fact for x in value)
        return hit if op == "in" else not hit
    if op == "contains_any":
        if kf != "str":
            return False
        hay = unicodedata.normalize("NFC", fact).lower()
        return any(type(x) is str and unicodedata.normalize("NFC", x).lower() in hay for x in value)
    raise AssertionError(op)


def ref_eval(node, facts):
    if "fact" in node:
        return ref_leaf(node["op"], facts.get(node["fact"]), node.get("value"))
    if "all" in node:
        return all(ref_eval(c, facts) for c in node["all"])
    if "any" in node:
        return any(ref_eval(c, facts) for c in node["any"])
    return not ref_eval(node["not"], facts)


# ------------------------------------------------------------- random generators
FACTS = ["f.a", "f.b", "f.c", "event.memo", "event.amount"]
SCALARS = [None, True, False, 0, 1, -1, 7000, 2**40, -(2**70), "", "7000", "Cash", "cash", " Cash", "café",
           unicodedata.normalize("NFD", "CAFÉ"), "লটারি", "a and b"]


def rand_scalar(rng):
    return rng.choice(SCALARS)


def rand_leaf(rng):
    op = rng.choice(["eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing"])
    if op in ("in", "not_in", "contains_any"):
        value = [rand_scalar(rng) for _ in range(rng.randint(0, 3))]
    elif op == "is_missing":
        value = None
    else:
        value = rand_scalar(rng)
    return {"fact": rng.choice(FACTS), "op": op, "value": value}


def rand_ast(rng, depth=0):
    if depth >= 4 or rng.random() < 0.35:
        return rand_leaf(rng)
    kind = rng.choice(["all", "any", "not"])
    if kind == "not":
        return {"not": rand_ast(rng, depth + 1)}
    return {kind: [rand_ast(rng, depth + 1) for _ in range(rng.randint(0, 3))]}


def to_node(d):
    if "fact" in d:
        v = tuple(d["value"]) if isinstance(d["value"], list) else d["value"]
        return Leaf(d["fact"], d["op"], v)
    if "all" in d:
        return All(tuple(to_node(c) for c in d["all"]))
    if "any" in d:
        return AnyOf(tuple(to_node(c) for c in d["any"]))
    return Not(to_node(d["not"]))


def rand_facts(rng):
    return {f: rand_scalar(rng) for f in FACTS if rng.random() < 0.85}


def test_differential_against_reference_evaluator():
    rng = random.Random(SEED)
    checked = 0
    for _ in range(400):
        ast = rand_ast(rng)
        node = to_node(ast)
        for _ in range(5):
            facts = rand_facts(rng)
            assert eval_condition(node, facts.get) == ref_eval(ast, facts), (ast, facts)
            checked += 1
    assert checked == 2000


def test_algebraic_laws():
    rng = random.Random(SEED + 1)
    for _ in range(500):
        a, b = to_node(rand_ast(rng)), to_node(rand_ast(rng))
        f = rand_facts(rng).get
        ev = lambda n: eval_condition(n, f)  # noqa: E731
        assert ev(Not(Not(a))) == ev(a)
        assert ev(All((a,))) == ev(a) and ev(AnyOf((a,))) == ev(a)
        assert ev(All(())) is True and ev(AnyOf(())) is False
        assert ev(All((a, b))) == ev(All((b, a)))
        assert ev(AnyOf((a, b))) == ev(AnyOf((b, a)))
        assert ev(Not(All((a, b)))) == ev(AnyOf((Not(a), Not(b))))


def test_five_level_nesting():
    leaf = Leaf("f.x", "eq", 1)
    node = Not(All((AnyOf((Not(All((leaf,))),)),)))  # 6 nodes deep incl. leaf
    assert eval_condition(node, {"f.x": 1}.get) is True
    assert eval_condition(node, {"f.x": 2}.get) is False
    assert eval_condition(node, {}.get) is False


# ------------------------------------------------------------- compiler round trip
OUT = "(transfers, MFS cash-outs, card payments or bill payments)"


def leaf_templates(rng):
    """(english, expected leaf dict) pairs built from random parameters."""
    n = rng.randint(1, 90000)
    w = rng.choice([10, 15, 20, 25, 30])
    fw = rng.choice([20, 30, 45, 60])
    k = rng.randint(1, 9)
    word1, word2 = rng.sample(["gift", "Lottery", "লটারি", "and or not", "invest"], 2)
    return [
        (f"the amount is {n} Taka or more", {"fact": "event.amount", "op": "gte", "value": n}),
        (f"the amount is less than {n} Taka", {"fact": "event.amount", "op": "lt", "value": n}),
        (f"what the customer could still spend just before this event is more than {n}", {"fact": "account.balance", "op": "gt", "value": n}),
        (f"the number of earlier outgoing payments {OUT} of the same account in the {w} minutes before this one is {k} or more",
         {"fact": f"f.out_count_{w}m", "op": "gte", "value": k}),
        (f"the customer has failed to log in {k} or more times in the {fw} minutes before this event",
         {"fact": f"f.failed_logins_{fw}m", "op": "gte", "value": k}),
        (f"the customer's latest SIM swap was {k * 10} minutes ago or less", {"fact": "f.mins_since_sim_swap", "op": "lte", "value": k * 10}),
        ("it's a transfer to a payee they have never paid before", {"fact": "counterparty.is_new", "op": "eq", "value": True}),
        (f'the memo contains any of these, ignoring case: "{word1}", "{word2}"', {"fact": "event.memo", "op": "contains_any", "value": [word1, word2]}),
        ("the rail is one of RTGS and NPSB", {"fact": "event.rail", "op": "in", "value": ["RTGS", "NPSB"]}),
        ("the memo is missing or null", {"fact": "event.memo", "op": "is_missing", "value": None}),
        (f'the merchant\'s country is something other than "{word1}"', {"fact": "event.merchant.country", "op": "neq", "value": word1}),
        (f"the hour a clock in Dhaka showed when the event happened is no more than {k}", {"fact": "txn.hour", "op": "lte", "value": k}),
    ]


def rand_rule(rng, depth=0):
    """Return (english, expected_ast) using only unambiguous desk groupings."""
    if depth >= 2 or rng.random() < 0.4:
        return rng.choice(leaf_templates(rng))
    kind = rng.choice(["both", "either", "not"])
    if kind == "not":
        text, ast = rand_rule(rng, depth + 1)
        return f"it is not the case that {text}", {"not": ast}
    (ta, a), (tb, b) = rand_rule(rng, depth + 1), rand_rule(rng, depth + 1)
    if kind == "both":
        return f"both {ta} and {tb}", {"all": [a, b]}
    return f"either {ta} or {tb}", {"any": [a, b]}


def rand_top(rng):
    shape = rng.choice(["single", "list_all", "list_any"])
    if shape == "single":
        return rand_rule(rng)
    parts = [rand_rule(rng, 1) for _ in range(rng.randint(2, 4))]
    joiner = "and" if shape == "list_all" else "or"
    intro = "all of these are true:" if shape == "list_all" else "any one of these is true:"
    body = ", ".join(t for t, _ in parts[:-1]) + f", {joiner} " + parts[-1][0]
    return f"{intro} {body}", {("all" if shape == "list_all" else "any"): [a for _, a in parts]}


OUTCOMES = [
    ("If {c}, decline it as an account takeover, freeze the account, and don't check any further rules.", ("DECLINE", "ACCOUNT_TAKEOVER", True, True)),
    ("Hold it for the analysts as mule activity when {c}. Keep checking the rest.", ("HOLD", "MULE_ACTIVITY", False, False)),
    ("Approve it with no fraud reason if {c}, and keep checking the rest.", ("APPROVE", "NONE", False, False)),
    ("When {c}, hold it as card testing and don't check any further rules.", ("HOLD", "CARD_TESTING", False, True)),
]

FACT_POOL = {
    "event.amount": [None, 0, 1, 500, 50000, 90000, True, "500"],
    "account.balance": [None, 0, 100000, -5],
    "counterparty.is_new": [None, True, False, 1],
    "event.memo": [None, "", "Gift card", "LOTTERY win", "লটারি", "and or not!", 5],
    "event.rail": [None, "RTGS", "NPSB", "rtgs", "INTERNAL"],
    "event.merchant.country": [None, "gift", "BD", "invest"],
    "txn.hour": [None, 0, 3, 9, 23],
}


def rand_assignment(rng, facts):
    vals = {}
    for f in facts:
        pool = FACT_POOL.get(f) or [None, 0, 1, 2, 5, 9, 30, 60, 90, True, "1"]
        vals[f] = rng.choice(pool)
    return vals


def facts_in(ast, acc):
    if "fact" in ast:
        acc.add(ast["fact"])
    for k in ("all", "any"):
        for c in ast.get(k, []):
            facts_in(c, acc)
    if "not" in ast:
        facts_in(ast["not"], acc)
    return acc


@pytest.mark.parametrize("i", range(150))
def test_compiler_round_trip(i):
    rng = random.Random(SEED * 7 + i)
    text, expected = rand_top(rng)
    template, (dec, reason, freeze, stop) = rng.choice(OUTCOMES)
    rule_text = template.format(c=text)
    clear_cache()
    cond, outcome, st = asyncio.run(compile_rule_text(rule_text, use_fallback=False))
    assert (outcome.decision, outcome.reason, outcome.freeze, st) == (dec, reason, freeze, stop), rule_text
    names = facts_in(expected, set())
    assert cond.to_dict() == expected, rule_text
    for _ in range(8):
        facts = rand_assignment(rng, names)
        assert eval_condition(cond, facts.get) == ref_eval(expected, facts), (rule_text, facts)
