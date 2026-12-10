"""Operator truth tables (Rule Language §1.4)."""
import unicodedata

import pytest

from app.rules.operators import apply_operator as op

BIG = 2**80


@pytest.mark.parametrize(
    "name,fact,value,expected",
    [
        # eq / neq: strict JSON types, case-sensitive, no trimming
        ("eq", "Cash", "Cash", True),
        ("eq", "Cash", "cash", False),
        ("eq", "Cash ", "Cash", False),
        ("eq", True, 1, False),
        ("eq", 1, True, False),
        ("eq", 0, False, False),
        ("eq", True, True, True),
        ("eq", 7000, "7000", False),
        ("eq", BIG, BIG, True),
        ("eq", None, None, False),
        ("eq", "", "", True),
        ("neq", "a", "b", True),
        ("neq", "a", "a", False),
        ("neq", None, "a", False),  # missing -> false even for neq
        ("neq", 1, "1", False),  # type mismatch -> false
        ("neq", True, 1, False),
        # numeric
        ("gt", 5, 4, True),
        ("gt", 4, 4, False),
        ("gte", 4, 4, True),
        ("lt", -5, -4, True),
        ("lte", BIG, BIG, True),
        ("gte", BIG + 1, BIG, True),
        ("gt", True, 0, False),  # booleans are not numbers
        ("gte", "5", 4, False),
        ("lt", None, 4, False),
        ("lte", 3, True, False),
        # in / not_in
        ("in", "RTGS", ["NPSB", "RTGS"], True),
        ("in", "rtgs", ["RTGS"], False),
        ("in", 1, [True, "1"], False),
        ("in", True, [1], False),
        ("in", "x", [], False),
        ("not_in", "x", [], True),
        ("not_in", "BD", ["BD"], False),
        ("not_in", "IN", ["BD"], True),
        ("not_in", None, ["BD"], False),  # missing -> false
        ("not_in", 1, [True], True),
        # contains_any: NFC + lower, substring
        ("contains_any", "Invest BONUS now", ["bonus"], True),
        ("contains_any", "abc", ["x", "BC"], True),
        ("contains_any", "abc", [], False),
        ("contains_any", "abc", [""], True),
        ("contains_any", "", [""], True),
        ("contains_any", None, [""], False),
        ("contains_any", 123, ["1"], False),
        ("contains_any", "abc", [1], False),
        # is_missing
        ("is_missing", None, None, True),
        ("is_missing", "", None, False),
        ("is_missing", 0, None, False),
        ("is_missing", False, None, False),
    ],
)
def test_truth_table(name, fact, value, expected):
    assert op(name, fact, value) is expected


def test_contains_any_nfc_bengali_and_composed_forms():
    composed = unicodedata.normalize("NFC", "café")
    decomposed = unicodedata.normalize("NFD", "CAFÉ")
    assert composed != decomposed
    assert op("contains_any", "Paid at " + decomposed, [composed]) is True
    assert op("contains_any", "লটারি জিতেছেন", ["লটারি"]) is True


def test_contains_any_does_not_casefold():
    # "ß".lower() stays "ß"; casefold() would turn it into "ss"
    assert op("contains_any", "STRASSE", ["straße"]) is False


def test_unknown_operator_is_false_not_error():
    assert op("matches_regex", "a", "a") is False


# The hardening brief's mandatory truth table, verbatim.
M = object()  # a missing fact
BRIEF = [
    ("eq", True, 1, False), ("neq", True, 1, False), ("eq", False, 0, False), ("eq", 7000, "7000", False),
    ("neq", 7000, "7000", False), ("eq", "Dhaka", "dhaka", False), ("eq", "Cash", " Cash", False),
    ("gte", True, 1, False), ("gte", 50000, 50000, True), ("gt", 50000, 50000, False), ("lte", 60, 60, True),
    ("lt", 60, 60, False), ("in", True, [1], False), ("not_in", True, [1], True), ("in", 1, [True, 1], True),
    ("in", 1, [], False), ("not_in", 1, [], True), ("neq", M, 100, False), ("not_in", M, [], False),
    ("is_missing", None, None, True), ("is_missing", "", None, False),
]


@pytest.mark.parametrize("op,fact,value,expected", BRIEF)
def test_brief_truth_table(op, fact, value, expected):
    from app.rules.ast import Leaf, Not
    from app.rules.evaluator import eval_condition

    facts = {} if fact is M else {"f.x": fact}
    v = tuple(value) if isinstance(value, list) else value
    assert eval_condition(Leaf("f.x", op, v), facts.get) is expected


def test_brief_not_of_missing_is_true():
    from app.rules.ast import Leaf, Not
    from app.rules.evaluator import eval_condition

    assert eval_condition(Not(Leaf("f.x", "eq", 100)), {}.get) is True
