"""Deterministic English -> rule AST translation (Rule Language §1.7).

Pipeline for one rule text:
  1. protect double-quoted literals (kept byte-exact) and lower-case the rest
  2. extract the outcome (decision, reason, freeze, stop) by its fixed words
  3. protect multi-word constructs that contain grammar words
     ("2 or more", "missing or null", lists of event types, value lists,
     parentheticals, empty groups)
  4. recursive-descent parse of grouping (both/either/lists/not)
  5. ground each leaf phrase to exactly one keyword + operator + typed value

Nothing is evaluated or executed; text is only pattern-matched.
Any construct that cannot be understood raises ``GrammarError``.
Leaves that were grounded with low confidence are reported in
``ParseReport.uncertain`` so the compiler can ask the optional fallback.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .ast import All, AnyOf, Condition, Leaf, Not, Outcome
from .semantics import (
    ENUM_VALUES,
    EVENT_TYPE_WORDS,
    FEATURES,
    OUT_TYPES,
    UNKNOWN_PREFIX,
    FeatureSpec,
)


class GrammarError(ValueError):
    pass


@dataclass
class ParseReport:
    condition: Condition
    outcome: Outcome
    stop: bool
    uncertain: list[str] = field(default_factory=list)


# ============================================================ 1. literals

_QUOTE_RE = re.compile(r'"([^"]*)"|“([^”]*)”')
_PH = "⟪"  # ⟪
_PE = "⟫"  # ⟫


class Store:
    """Holds protected spans; placeholders look like ⟪q3⟫, ⟪t1⟫, ⟪l0⟫, ..."""

    def __init__(self) -> None:
        self.quotes: list[str] = []
        self.typelists: list[frozenset] = []
        self.valuelists: list[list[str]] = []
        self.parens: list[str] = []

    def add(self, kind: str, value: Any) -> str:
        bucket = {"q": self.quotes, "t": self.typelists, "l": self.valuelists, "p": self.parens}[kind]
        bucket.append(value)
        return f" {_PH}{kind}{len(bucket) - 1}{_PE} "

    def expand_parens(self, s: str) -> str:
        return re.sub(_PH + r"p(\d+)" + _PE, lambda m: " " + self.parens[int(m.group(1))] + " ", s)


def _protect_quotes(text: str, store: Store) -> str:
    out, pos = [], 0
    for m in _QUOTE_RE.finditer(text):
        out.append(text[pos : m.start()])
        lit = m.group(1) if m.group(1) is not None else m.group(2)
        out.append(store.add("q", lit))
        pos = m.end()
    out.append(text[pos:])
    return "".join(out)


def normalize(text: str, store: Store) -> str:
    s = _protect_quotes(text, store)
    s = s.replace("’", "'").replace("‘", "'").replace("–", "-").replace("—", " - ")
    s = s.lower()
    s = re.sub(r"\s+", " ", s).strip()
    return s


