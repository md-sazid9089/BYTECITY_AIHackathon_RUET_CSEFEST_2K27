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


# ============================================================ 2. outcome

_DEC_ACTIVE = re.compile(
    r"(?:\bthen\s+)?(?:\b(?:we|you)\s+)?(?:\b(?:should|must|will|to)\s+)?"
    r"\b(?P<v>approv(?:e|es|ing)|hold(?:s|ing)?|declin(?:e|es|ing))\s+"
    r"(?:it|this(?:\s+one)?|that|the\s+(?:event|payment|transaction|transfer|request))\b"
    r"(?:\s+for\s+(?:the\s+)?analysts?(?:'s?)?(?:\s+(?:to\s+)?(?:review|look\s+at|check))?)?"
    r"(?:\s+for\s+(?:analyst\s+)?review)?"
)
_DEC_PASSIVE = re.compile(
    r"(?:\bthen\s+)?\b(?:it|this(?:\s+one)?|that|the\s+(?:event|payment|transaction|transfer))\s+"
    r"(?:should|must|will|is\s+to|gets?)\s+(?:be\s+)?(?:get\s+)?"
    r"(?P<v>approved|held|declined)"
    r"(?:\s+for\s+(?:the\s+)?analysts?(?:'s?)?(?:\s+(?:to\s+)?(?:review|look\s+at|check))?)?"
)
_REASON = re.compile(
    r"\b(?:as|for)\s+(?:an?\s+)?(?:case\s+of\s+|suspected\s+)?"
    r"(?P<r>account\s+takeovers?|money\s+mule\s+activity|mule\s+activity|social\s+engineering\s+scams?|"
    r"social\s+engineering|card\s+testing|dormant\s+(?:account\s+)?reactivations?)\b"
    r"|\b(?:with|giving|for)\s+(?:no|without\s+a|without\s+any)\s+fraud\s+reason\b"
    r"|\bwith(?:out)?\s+(?:a\s+|any\s+)?(?:no\s+)?fraud\s+reason\b"
)
_FREEZE = re.compile(
    r"\b(?:and\s+)?(?:also\s+)?freez(?:e|es|ing)\s+(?:the\s+|their\s+|its\s+|this\s+|that\s+)?"
    r"(?:customer's\s+|source\s+|sending\s+)?account\b"
    r"|\b(?:and\s+)?the\s+account\s+(?:should|must|will|is\s+to)\s+(?:also\s+)?be\s+frozen\b"
)
_STOP_TRUE = re.compile(
    r"\b(?:and\s+)?(?:then\s+)?(?:do\s+not|don't|dont)\s+check\s+any\s+(?:further|more|other|later|remaining)\s+rules?\b"
)
_STOP_FALSE = re.compile(
    r"\b(?:and\s+)?(?:then\s+)?keep\s+(?:on\s+)?checking\s+(?:the\s+rest(?:\s+of\s+the\s+rules)?|"
    r"the\s+(?:other|remaining|later|further)\s+rules|(?:any\s+)?further\s+rules|the\s+others)\b"
)
_FILLERS = re.compile(
    r"\b(?:once|when|if|after)\s+(?:that|this|it|the\s+rule)\s+(?:matches|has\s+matched|happens|is\s+the\s+case|applies)\b"
    r"|\bin\s+that\s+case\b|\bif\s+so\b|\bwhen\s+it\s+does\b"
)

_REASON_MAP = (
    ("account takeover", "ACCOUNT_TAKEOVER"),
    ("mule", "MULE_ACTIVITY"),
    ("social engineering", "SOCIAL_ENGINEERING_SCAM"),
    ("card testing", "CARD_TESTING"),
    ("dormant", "DORMANT_REACTIVATION"),
)


def _decision_word(v: str) -> str:
    if v.startswith("approv"):
        return "APPROVE"
    if v.startswith("hold") or v == "held":
        return "HOLD"
    return "DECLINE"


def extract_outcome(s: str) -> tuple[Outcome, bool, str]:
    """Return (outcome, stop, condition_text) for a normalised rule text."""
    spans: list[tuple[int, int]] = []

    decs = [(m, _decision_word(m.group("v"))) for m in _DEC_ACTIVE.finditer(s)]
    decs += [(m, _decision_word(m.group("v"))) for m in _DEC_PASSIVE.finditer(s)]
    if not decs:
        raise GrammarError("no decision (approve/hold/decline) found")
    kinds = {d for _, d in decs}
    if len(kinds) != 1:
        raise GrammarError(f"conflicting decisions {sorted(kinds)}")
    decision = kinds.pop()
    spans += [m.span() for m, _ in decs]

    reasons = list(_REASON.finditer(s))
    if not reasons:
        raise GrammarError("no reason found")
    codes = set()
    for m in reasons:
        r = m.group("r")
        if r is None:
            codes.add("NONE")
        else:
            r = re.sub(r"\s+", " ", r)
            codes.add(next(code for key, code in _REASON_MAP if key in r))
        spans.append(m.span())
    if len(codes) != 1:
        raise GrammarError(f"conflicting reasons {sorted(codes)}")
    reason = codes.pop()

    freezes = list(_FREEZE.finditer(s))
    freeze = bool(freezes)
    spans += [m.span() for m in freezes]
    if freeze and decision != "DECLINE":
        raise GrammarError("freeze stated on a non-decline rule")

    st = list(_STOP_TRUE.finditer(s))
    sf = list(_STOP_FALSE.finditer(s))
    if bool(st) == bool(sf):
        raise GrammarError("stop flag missing or contradictory")
    stop = bool(st)
    spans += [m.span() for m in st + sf]
    spans += [m.span() for m in _FILLERS.finditer(s)]

    # Cut every outcome span out, then keep the one substantive remainder.
    chars = list(s)
    for a, b in spans:
        for i in range(a, b):
            chars[i] = "\x01"
    pieces = [p for p in "".join(chars).split("\x01")]
    pieces = [_clean_condition(p) for p in pieces]
    pieces = [p for p in pieces if p]
    if len(pieces) != 1:
        raise GrammarError(f"could not isolate one condition: {pieces!r}")
    return Outcome(decision, reason, freeze), stop, pieces[0]


_EDGE_JUNK = re.compile(
    r"^(?:[\s,.;:!-]|\band\b|\bthen\b|\bso\b|\bif\b|\bwhen(?:ever)?\b|\bwhere\b|\bprovided\s+(?:that\s+)?\b"
    r"|\bin\s+case\b|\bas\s+soon\s+as\b|\bonly\s+if\b|\bfor\s+any\s+event\s+where\b|\bany\s+time\b)+"
)
_EDGE_JUNK_END = re.compile(r"(?:[\s,.;:!-]|\band\b|\bthen\b|\bso\b|\bit\b|\balso\b)+$")


def _clean_condition(p: str) -> str:
    prev = None
    while prev != p:
        prev = p
        p = _EDGE_JUNK.sub("", p)
        p = _EDGE_JUNK_END.sub("", p)
        p = p.strip()
    # A piece made only of glue words is not a condition.
    if not re.search(r"[a-z0-9" + _PH + r"]", p):
        return ""
    return p


# ============================================================ 3. protections

_TYPE_ALT = "|".join(f"(?:{pat})" for pat, _ in EVENT_TYPE_WORDS)
_TYPE_ONE = rf"(?:an?\s+)?(?:{_TYPE_ALT})"
_TYPE_LIST_RE = re.compile(
    rf"\b{_TYPE_ONE}(?:\s*,\s*(?:or\s+|and\s+)?{_TYPE_ONE}|\s+(?:or|and)\s+{_TYPE_ONE})+\b"
)


def types_in(text: str) -> list[str]:
    found: list[tuple[int, str]] = []
    taken: list[tuple[int, int]] = []
    for pat, code in EVENT_TYPE_WORDS:
        for m in re.finditer(rf"\b(?:{pat})\b", text):
            if any(a <= m.start() < b for a, b in taken):
                continue
            taken.append(m.span())
            found.append((m.start(), code))
    found.sort()
    out: list[str] = []
    for _, c in found:
        if c not in out:
            out.append(c)
    return out


_VERBS = (
    (r"logged\s+in|tried\s+to\s+log\s+in|made\s+(?:a\s+)?log-?ins?", "LOGIN"),
    (r"(?:made|sent)\s+(?:a\s+|any\s+)?transfers?|transferred(?:\s+money)?", "TRANSFER"),
    (r"cashed\s+out|made\s+(?:a\s+|any\s+)?(?:mfs\s+)?cash-?outs?", "MFS_CASHOUT"),
    (r"made\s+(?:a\s+|any\s+)?card\s+payments?|paid\s+by\s+card", "CARD_TXN"),
    (r"paid\s+(?:a\s+)?bills?|made\s+(?:a\s+|any\s+)?bill\s+payments?", "BILL_PAY"),
)
_VERB_ALT = "|".join(f"(?:{v})" for v, _ in _VERBS)
_VERB_LIST_RE = re.compile(rf"\b(?:{_VERB_ALT})(?:\s*,\s*(?:or\s+|and\s+)?(?:{_VERB_ALT})|\s+(?:or|and)\s+(?:{_VERB_ALT}))+\b")


def _verb_types(text: str) -> list[str]:
    return [code for pat, code in _VERBS if re.search(pat, text)]


# Values that may appear in spoken lists (quoted, numbers, booleans, enums).
_ENUM_WORDS = (
    r"rtgs|npsb|beftn|internal|online|pos|point\s+of\s+sale|fraud|legit|legitimate|students?|salaried|"
    r"business(?:es)?|elderly|expat[\s_]famil(?:y|ies)|general|18-25|26-35|36-45|46-59|60\+|"
    + _TYPE_ALT
)
_VALUE_ITEM = (
    rf"(?:the\s+(?:number|string)\s+)?(?:{_PH}q\d+{_PE}|-?\d+|true|false|null|(?:{_ENUM_WORDS}))"
)
_VALUE_LIST_RE = re.compile(
    rf"(?P<cue>\b(?:is\s+|are\s+|was\s+)?(?:not\s+)?(?:one|none|any)\s+of(?:\s+(?:these|the\s+following|this))?"
    rf"(?:\s+(?:values?|words?|strings?|texts?|categories|countries|options|items|things))?(?:\s*ignoring_case)?"
    rf"(?:\s*ignoring_case)?\s*:?\s*)"
    rf"(?P<items>{_VALUE_ITEM}(?:\s*,\s*(?:and\s+|or\s+)?{_VALUE_ITEM}|\s+(?:and|or)\s+{_VALUE_ITEM})*)"
)
_EMPTY_VALUES_RE = re.compile(
    r"\b(?P<neg>is\s+none|none|is\s+one|one|any)\s+of\s+an\s+empty\s+list(?:\s+of\s+(?:values|words|strings|items))?"
    r"(?:\s*,?\s*which\s+is\s+(?:never|always)\s+true)?"
)
_EMPTY_ALL_RE = re.compile(
    r"\ball\s+(?:of\s+)?an\s+empty\s+list\s+of\s+conditions(?:\s+(?:are|is)\s+(?:met|true))?"
    r"(?:\s*,?\s*which\s+is\s+always\s+true)?"
)
_EMPTY_ANY_RE = re.compile(
    r"\b(?:any|at\s+least)\s+(?:one\s+)?(?:of\s+)?an\s+empty\s+list\s+of\s+conditions(?:\s+(?:is|are)\s+(?:met|true))?"
    r"(?:\s*,?\s*which\s+is\s+never\s+true)?"
)


def protect(s: str, store: Store) -> str:
    # Parentheticals carry descriptions ("(transfers, MFS cash-outs, ...)").
    s = re.sub(r"\(([^()]*)\)", lambda m: store.add("p", m.group(1)), s)
    s = _EMPTY_ALL_RE.sub(f" {_PH}eall{_PE} ", s)
    s = _EMPTY_ANY_RE.sub(f" {_PH}eany{_PE} ", s)

    def _empty_vals(m: re.Match) -> str:
        cue = m.group("neg")
        word = "none of" if cue.endswith("none") else ("any of" if cue == "any" else "one of")
        return f" {word} " + store.add("l", [])

    s = _EMPTY_VALUES_RE.sub(_empty_vals, s)
    # Threshold phrases that contain "or".
    s = re.sub(r"\bmissing\s+or\s+null\b", "missing_or_null", s)
    s = re.sub(r"\bnull\s+or\s+missing\b", "missing_or_null", s)
    s = re.sub(r"\s+or\s+(more|greater|higher|above|longer|later|over)\b", " _or_more", s)
    s = re.sub(r"\s+or\s+(less|fewer|lower|below|shorter|earlier|under|sooner)\b", " _or_less", s)
    s = re.sub(r"\b(\d+)\s+and\s+(?:over|above|up)\b", r"\1 _or_more", s)

    def _vl(m: re.Match) -> str:
        items = re.split(r"\s*,\s*(?:and\s+|or\s+)?|\s+(?:and|or)\s+", m.group("items").strip())
        cue = re.sub(r"[,:]", " ", m.group("cue"))
        return cue + store.add("l", [i.strip() for i in items if i.strip()])

    s = re.sub(r"\s*,?\s*\bignoring\s+(?:the\s+)?(?:upper\s+and\s+lower\s+)?case\b\s*,?", " ignoring_case ", s)
    s = _VALUE_LIST_RE.sub(_vl, s)
    # current-inclusion remarks are often set off by commas
    s = re.sub(
        r"\s*,?\s*\b(?:including|counting|plus|together\s+with)\s+(?:this|the\s+current|the\s+present)(?:\s+(?:one|event|payment|transaction|transfer|cash-?out|card\s+payment))?(?:\s+(?:too|as\s+well|itself))?\b\s*,?",
        " _inc_ ",
        s,
    )
    s = re.sub(
        r"\s*,?\s*\b(?:with\s+)?(?:this|the\s+current)\s+(?:one|event|payment|transaction|transfer)\s+(?:included|counted|also\s+counts|counts\s+too|counts\s+as\s+well)\b\s*,?",
        " _inc_ ",
        s,
    )
    s = re.sub(r"\s*,?\s*\b(?:with\s+)?both\s+ends\s+(?:of\s+the\s+window\s+)?included\b\s*,?", " ", s)
    s = _TYPE_LIST_RE.sub(lambda m: store.add("t", frozenset(types_in(m.group(0)))), s)
    s = _VERB_LIST_RE.sub(lambda m: store.add("t", frozenset(_verb_types(m.group(0)))), s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


