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


def extract_outcome(s: str, *, need_condition: bool = True) -> tuple[Outcome, bool, str]:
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
    if not need_condition:
        return Outcome(decision, reason, freeze), stop, ""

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
    # "city or district" names one place (home_geo / geo), not two conditions.
    s = re.sub(r"\b(city|town|district|area)\s*(?:,\s*)?(?:or|/)\s*(?:the\s+)?(?:city|town|district|area)\b", r"\1", s)
    # A time window set off by commas (", in the 90 minutes before this one,") belongs to
    # its subject; keep the commas when an outcome or a connective follows.
    s = re.sub(
        r"\s*,\s*(" + _WINDOW_RE.pattern + r")\s*,(?!\s*(?:then|hold|decline|approve|and|or|but|either|both)\b)\s*",
        lambda m: " " + m.group(1) + " ",
        s,
    )

    def _vl(m: re.Match) -> str:
        items = re.split(r"\s*,\s*(?:and\s+|or\s+)?|\s+(?:and|or)\s+", m.group("items").strip())
        cue = re.sub(r"[,:]", " ", m.group("cue"))
        return cue + store.add("l", [i.strip() for i in items if i.strip()])

    s = re.sub(r"\s*,?\s*\bignoring\s+(?:the\s+)?(?:upper\s+and\s+lower\s+)?case\b\s*,?", " ignoring_case ", s)
    s = _VALUE_LIST_RE.sub(_vl, s)
    # current-exclusion remarks first, so "not counting this one" never reads as inclusion
    s = re.sub(
        r"\s*,?\s*\b(?:not\s+counting|without\s+counting|excluding|leaving\s+out|apart\s+from|other\s+than|besides)\s+(?:this|the\s+current|the\s+present)(?:\s+(?:one|event|payment|transaction|transfer|cash-?out|card\s+payment))?(?:\s+(?:itself))?\b\s*,?",
        " _exc_ ",
        s,
    )
    s = re.sub(
        r"\s*,?\s*\b(?:with\s+)?(?:this|the\s+current)\s+(?:one|event|payment|transaction|transfer)\s+(?:not\s+included|not\s+counted|excluded|does\s+not\s+count|doesn't\s+count)\b\s*,?",
        " _exc_ ",
        s,
    )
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
    s = re.sub(
        r"\s*,?\s*\b(?:as\s+)?(?:counted\s+)?(?:on|by)\s+(?:a|the)\s+(?:dhaka\s+calendar|calendar\s+in\s+dhaka|clock\s+in\s+dhaka|dhaka\s+clock)\b\s*,?",
        " in_dhaka ",
        s,
    )
    s = re.sub(r"\s*,?\s*\b(?:with\s+)?both\s+ends\s+(?:of\s+the\s+window\s+)?included\b\s*,?", " ", s)
    s = _TYPE_LIST_RE.sub(lambda m: store.add("t", frozenset(types_in(m.group(0)))), s)
    s = _VERB_LIST_RE.sub(lambda m: store.add("t", frozenset(_verb_types(m.group(0)))), s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


# ============================================================ 4. grouping parser

_TOKEN_RE = re.compile(rf"{_PH}[a-z]+\d*{_PE}|[,;:]|\.(?=\s|$)|[^\s,;:]+(?:\.(?!\s|$)[^\s,;:]+)*")

_NOT_PREFIX = (
    ("it", "is", "not", "the", "case", "that"),
    ("it's", "not", "the", "case", "that"),
    ("it", "isn't", "the", "case", "that"),
    ("it", "is", "not", "true", "that"),
)
_LIST_FILLERS = (
    ("on", "top", "of", "both", "of", "those"),
    ("on", "top", "of", "all", "of", "those"),
    ("on", "top", "of", "those"),
    ("on", "top", "of", "that"),
    ("on", "top", "of", "both"),
    ("in", "addition", "to", "that"),
    ("in", "addition"),
    ("additionally",),
    ("also",),
    ("as", "well", "as"),
    ("besides", "that"),
)
_NUMBER_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "both": 2}

_ALL_INTRO = re.compile(
    r"^(?:all\s+(?:of\s+)?(?:these|the\s+following|the\s+next|this)|all\s+(?:two|three|four|five|six)|"
    r"(?:the\s+)?(?:two|three|four|five|six|seven)\s+(?:things|conditions)|both\s+(?:of\s+)?(?:these|the\s+following)|every\s+one\s+of\s+(?:these|the\s+following)|each\s+of\s+(?:these|the\s+following))\b"
)
_ANY_INTRO = re.compile(
    r"^(?:any\s+(?:one\s+)?(?:of\s+)?(?:these|the\s+following)|at\s+least\s+one\s+of\s+(?:these|the\s+following)|"
    r"(?:just\s+)?one\s+of\s+(?:these|the\s+following)|either\s+of\s+(?:these|the\s+following)|any\s+(?:one\s+)?of\s+(?:two|three|four|five|six)|"
    r"one\s+or\s+more\s+of\s+(?:these|the\s+following))\b"
)


class _Parser:
    def __init__(self, tokens: list[str], ground):
        self.t = tokens
        self.i = 0
        self.ground = ground

    # -- token helpers
    def peek(self, k: int = 0) -> str | None:
        j = self.i + k
        return self.t[j] if j < len(self.t) else None

    def at(self, seq: tuple[str, ...]) -> bool:
        return tuple(self.t[self.i : self.i + len(seq)]) == seq

    def eat(self, seq: tuple[str, ...]) -> bool:
        if self.at(seq):
            self.i += len(seq)
            return True
        return False

    def done(self) -> bool:
        return self.i >= len(self.t)

    def skip_fillers(self) -> None:
        moved = True
        while moved:
            moved = False
            for f in _LIST_FILLERS:
                if self.eat(f):
                    moved = True
            if self.peek() in (",",) and moved:
                self.i += 1

    # -- grammar
    def parse_all(self) -> Condition:
        node = self.parse_seq(frozenset(), None)
        while self.peek() in (".", ";"):
            self.i += 1
        if not self.done():
            raise GrammarError(f"unparsed trailing words: {' '.join(self.t[self.i:])!r}")
        return node

    def parse_seq(self, terms: frozenset, forced: str | None, expect: int | None = None) -> Condition:
        """Items joined by commas / and / or.  ``forced`` is 'all' or 'any'."""
        items = [self.parse_item(terms | {",", "and", "or", ";", "."})]
        conns: set[str] = set()
        while not self.done() and self.peek() not in terms:
            save = self.i
            sep = None
            if self.peek() in (",", ";"):
                self.i += 1
                sep = ","
                if self.peek() in ("and", "or"):
                    sep = self.t[self.i]
                    self.i += 1
            elif self.peek() in ("and", "or"):
                sep = self.t[self.i]
                self.i += 1
            elif self.peek() == ".":
                # sentence break inside a condition: treat as "and"
                self.i += 1
                if self.done() or self.peek() in terms:
                    break
                sep = "and"
            if sep is None:
                self.i = save
                break
            if sep in ("and", "or"):
                conns.add(sep)
            self.skip_fillers()
            if self.done():
                break
            items.append(self.parse_item(terms | {",", "and", "or", ";", "."}))
        if len(items) == 1:
            if forced and expect not in (None, 1):
                raise GrammarError("spoken list shorter than announced")
            return AllOrSingle(items[0], forced)
        if expect is not None and expect != len(items):
            raise GrammarError(f"spoken list announced {expect} items, found {len(items)}")
        if forced == "all":
            if "or" in conns:
                raise GrammarError("'or' inside an all-list")
            return All(tuple(items))
        if forced == "any":
            if "and" in conns:
                raise GrammarError("'and' inside an any-list")
            return AnyOf(tuple(items))
        if conns == {"or"}:
            return AnyOf(tuple(items))
        if conns <= {"and"}:
            return All(tuple(items))
        raise GrammarError("ambiguous mix of 'and' and 'or' without grouping words")

    def parse_item(self, terms: frozenset) -> Condition:
        self.skip_fillers()
        tok = self.peek()
        if tok is None:
            raise GrammarError("condition ended unexpectedly")
        if tok == f"{_PH}eall{_PE}":
            self.i += 1
            return All(())
        if tok == f"{_PH}eany{_PE}":
            self.i += 1
            return AnyOf(())
        for pre in _NOT_PREFIX:
            if self.eat(pre):
                return Not(self.parse_item(terms))
        # Spoken list with an introduction ending in ':'
        intro = self._list_intro()
        if intro is not None:
            kind, expect = intro
            outer = frozenset(t for t in terms if t not in {",", "and", "or", "."})
            return self.parse_seq(outer, kind, expect)
        if tok == "both" and self.peek(1) not in ("of", "ends"):
            self.i += 1
            a = self.parse_item(frozenset(terms | {"and"}))
            if self.at((",", "and")):
                self.i += 1
            if not self.eat(("and",)):
                raise GrammarError("'both' without 'and'")
            self.skip_fillers()
            b = self.parse_item(terms)
            return All((a, b))
        if tok == "either" and self.peek(1) not in ("of",):
            self.i += 1
            a = self.parse_item(frozenset(terms | {"or"}))
            if self.at((",", "or")):
                self.i += 1
            if not self.eat(("or",)):
                raise GrammarError("'either' without 'or'")
            b = self.parse_item(terms)
            return AnyOf((a, b))
        # Leaf: words up to the next terminator.
        start = self.i
        while not self.done() and self.peek() not in terms:
            self.i += 1
        if self.i == start:
            raise GrammarError(f"empty condition near {tok!r}")
        return self.ground(" ".join(self.t[start : self.i]))

    def _list_intro(self) -> tuple[str, int | None] | None:
        # find a ':' ahead within a short window; the words before it are the intro
        for k in range(0, 14):
            if self.peek(k) is None or self.peek(k) in (",", ";", "."):
                return None
            if self.peek(k) == ":":
                words = " ".join(self.t[self.i : self.i + k])
                kind = None
                if _ANY_INTRO.search(words):
                    kind = "any"
                elif _ALL_INTRO.search(words) or re.search(r"\bcome\s+together\b|\ball\s+(?:hold|apply|are\s+true)\b", words):
                    kind = "all"
                if kind is None:
                    return None
                expect = None
                for w in words.split():
                    if w in _NUMBER_WORDS and w != "both":
                        expect = _NUMBER_WORDS[w]
                        break
                if words.startswith("both"):
                    expect = 2
                self.i += k + 1
                return kind, expect
        return None


def AllOrSingle(node: Condition, forced: str | None) -> Condition:
    if forced == "all":
        return All((node,))
    if forced == "any":
        return AnyOf((node,))
    return node


# ============================================================ 5. leaf grounding

_N = r"(-?\d+)"
_UNIT = r"(?:\s+(?:taka|tk|bdt|minutes?|mins?|ago|times?|days?|percent|per\s+cent|%|o'clock|hours?|in\s+total|altogether|of\s+them|or\s+so))*"
_WINDOW_RE = re.compile(
    r"\b(?:in|during|over|across|inside|for)\s+the\s+(?:last\s+|past\s+|previous\s+|preceding\s+|prior\s+)?(?P<w>\d+)\s+minutes?"
    r"(?P<tail>(?:\s+(?:just\s+|right\s+|immediately\s+)?(?:before|prior\s+to|preceding|leading\s+up\s+to|up\s+to(?:\s+and\s+including)?|ending\s+(?:at|with))"
    r"\s+(?:this|it|that|the\s+current|now|the\s+time\s+of\s+this)(?:\s+(?:one|event|payment|transaction|transfer|login|attempt|card\s+payment|cash-?out|bill\s+payment|request))?)?"
    r"(?:\s*,?\s*(?:with\s+)?both\s+ends\s+(?:of\s+the\s+window\s+)?included)?)"
)
_INC_RE = re.compile(
    r"\b(?:including|counting|plus|together\s+with|as\s+well\s+as|and\s+also)\s+(?:this|the\s+current|the\s+present)\s*(?:one|event|payment|transaction|transfer|cash-?out|card\s+payment)?\b"
    r"|\b(?:this|the\s+current)\s+(?:one|event|payment|transaction|transfer|cash-?out|card\s+payment)\s+(?:included|counted|also\s+counts|counts\s+too|counts\s+as\s+well|counts)\b"
    r"|\bup\s+to\s+and\s+including\b|\bthis\s+one\s+too\b|\bincluding\s+itself\b"
)
_EXC_RE = re.compile(
    r"\b(?:not\s+counting|excluding|apart\s+from|other\s+than|besides)\s+(?:this|the\s+current)\b|\b(?:this|the\s+current)\s+(?:one|event|payment)\s+(?:does\s+not|doesn't)\s+count\b"
)
_FILTER_BIG = re.compile(
    r"\b(?:of|worth|for|amounting\s+to|each\s+(?:of|for|worth)?|whose\s+amount\s+(?:is|was)|with\s+(?:an?\s+)?amounts?\s+(?:of\s+)?|that\s+(?:were|was|are|is)(?:\s+for)?)\s*"
    r"(?:at\s+least\s+10000(?:\s+taka)?|10000(?:\s+taka)?\s+_or_more)"
    r"|\b(?:at\s+least\s+10000|10000(?:\s+taka)?\s+_or_more)\s+(?:taka\s+)?(?:each|apiece)\b"
)
_FILTER_SMALL = re.compile(
    r"\b(?:of|worth|for|amounting\s+to|each\s+(?:of|for|worth)?|whose\s+amount\s+(?:is|was)|with\s+(?:an?\s+)?amounts?\s+(?:of\s+)?|that\s+(?:were|was|are|is)(?:\s+for)?)\s*"
    r"(?:at\s+most\s+100|no\s+more\s+than\s+100|100(?:\s+taka)?\s+_or_less)(?:\s+taka)?\b"
    r"|\b(?:at\s+most\s+100|no\s+more\s+than\s+100|100(?:\s+taka)?\s+_or_less)\s+(?:taka\s+)?(?:each|apiece)\b"
)


@dataclass
class _Cmp:
    op: str
    raw: str | None  # raw value text (for eq/neq), or None
    num: int | None = None
    lst: list[str] | None = None
    span: tuple[int, int] = (0, 0)
    since: bool = False  # "N minutes ago" style


def _find_comparator(s: str) -> _Cmp | None:
    """Locate the comparison phrase of a leaf. Returns the last strong match."""
    cands: list[_Cmp] = []

    def add(op, m, num=None, raw=None, lst=None, since=False):
        cands.append(_Cmp(op, raw, num, lst, m.span(), since))

    for m in re.finditer(r"\b(?:is\s+|was\s+|are\s+|were\s+|be\s+)?missing_or_null\b|\bis\s+missing\b", s):
        add("is_missing", m)
    for m in re.finditer(rf"\b(?:is\s+|was\s+|are\s+|has\s+been\s+)?no\s+more\s+than\s+{_N}{_UNIT}", s):
        add("lte", m, int(m.group(1)), since="ago" in m.group(0))
    for m in re.finditer(rf"\b(?:is\s+|was\s+|are\s+|has\s+been\s+)?(?:no\s+less|no\s+fewer|not\s+less|not\s+fewer)\s+than\s+{_N}{_UNIT}", s):
        add("gte", m, int(m.group(1)), since="ago" in m.group(0))
    for m in re.finditer(rf"\b(?:is\s+|was\s+|are\s+|of\s+|has\s+been\s+)?at\s+least\s+{_N}{_UNIT}", s):
        add("gte", m, int(m.group(1)), since="ago" in m.group(0))
    for m in re.finditer(rf"\b(?:is\s+|was\s+|are\s+|of\s+|has\s+been\s+)?at\s+most\s+{_N}{_UNIT}", s):
        add("lte", m, int(m.group(1)), since="ago" in m.group(0))
    for m in re.finditer(rf"(?<!no\s)(?<!not\s)\b(?:is\s+|was\s+|are\s+|has\s+been\s+)?more\s+than\s+{_N}{_UNIT}", s):
        if re.search(r"\bno\s+$|\bnot\s+$", s[: m.start()]):
            continue
        add("gt", m, int(m.group(1)), since="ago" in m.group(0))
    for m in re.finditer(rf"\b(?:is\s+|was\s+|are\s+|has\s+been\s+)?(?:less|fewer)\s+than\s+{_N}{_UNIT}", s):
        if re.search(r"\bno\s+$|\bnot\s+$", s[: m.start()]):
            continue
        add("lt", m, int(m.group(1)), since="ago" in m.group(0))
    for m in re.finditer(rf"(?<![\w.]){_N}((?:\s+[a-z'%-]+){{0,4}}?)\s+_or_(more|less)\b", s):
        mid = m.group(2) or ""
        add("gte" if m.group(3) == "more" else "lte", m, int(m.group(1)), since="ago" in mid)
    for m in re.finditer(r"\b(?:is|are|was|were)?\s*(?P<neg>not\s+)?(?:one|none|any)\s+of\b[^" + _PE + r"]*?" + _PH + r"l(\d+)" + _PE, s):
        word = re.search(r"\b(one|none|any)\s+of", m.group(0)).group(1)
        idx = int(m.group(2))
        if "contain" in s[: m.start()][-40:] or word == "any":
            continue  # handled by contains_any below
        op = "not_in" if (word == "none") != bool(m.group("neg")) else "in"
        add(op, m, lst=idx)
    for m in re.finditer(
        r"\b(?:contains?|includes?|has|mentions?)\b[^" + _PE + r"]*?" + _PH + r"l(\d+)" + _PE, s
    ):
        add("contains_any", m, lst=int(m.group(1)))
    for m in re.finditer(
        r"\b(?:is\s+not\s+equal\s+to|is\s+something\s+other\s+than|does\s+not\s+equal|doesn't\s+equal|is\s+not\s+the\s+same\s+as|is\s+other\s+than)\s+(?P<v>.+)$",
        s,
    ):
        add("neq", m, raw=m.group("v"))
    for m in re.finditer(r"\b(?:is\s+equal\s+to|equals|is\s+exactly|is\s+set\s+to|is\s+the\s+same\s+as)\s+(?P<v>.+)$", s):
        add("eq", m, raw=m.group("v"))
    if not cands:
        # plain "is V" / "was V" with an explicit typed value at the end
        m = re.search(
            rf"\b(?:is|was|are|were|equal)\s+(?P<v>(?:the\s+(?:number|string)\s+)?(?:-?\d+|true|false|null|{_PH}q\d+{_PE}))\s*$",
            s,
        )
        if m:
            add("eq", m, raw=m.group("v"))
    if not cands:
        return None
    # Prefer is_missing/in/contains, else the right-most numeric comparator.
    cands.sort(key=lambda c: (c.span[0], c.span[1]))
    return cands[-1]


def _parse_scalar(raw: str, store: Store, fact: str) -> Any:
    raw = raw.strip().rstrip(".,;")
    m = re.fullmatch(rf"the\s+string\s+{_PH}q(\d+){_PE}", raw)
    if m:
        return store.quotes[int(m.group(1))]
    m = re.fullmatch(rf"{_PH}q(\d+){_PE}", raw)
    if m:
        return store.quotes[int(m.group(1))]
    m = re.fullmatch(r"(?:the\s+number\s+)?(-?\d+)(?:\s+(?:taka|tk|minutes?|days?|percent))?", raw)
    if m:
        return int(m.group(1))
    if raw in ("true", "the boolean true"):
        return True
    if raw in ("false", "the boolean false"):
        return False
    if raw in ("null", "the value null"):
        return None
    ev = enum_value(fact, raw)
    if ev is not None:
        return ev
    raise GrammarError(f"cannot read value {raw!r} for {fact}")


_ENUM_PARAPHRASE: dict[str, tuple[tuple[str, str], ...]] = {
    "event.customer.segment": (
        (r"students?", "STUDENT"),
        (r"salaried(?:\s+(?:customers?|people|workers?|employees?))?", "SALARIED"),
        (r"business(?:es)?(?:\s+(?:customers?|accounts?|owners?))?", "BUSINESS"),
        (r"elderly(?:\s+(?:customers?|people))?", "ELDERLY"),
        (r"expat[\s_-]famil(?:y|ies)(?:\s+customers?)?", "EXPAT_FAMILY"),
        (r"general(?:\s+(?:customers?|public))?", "GENERAL"),
    ),
    "event.customer.age_band": (
        (r"18\s*(?:-|to)\s*25", "18-25"),
        (r"26\s*(?:-|to)\s*35", "26-35"),
        (r"36\s*(?:-|to)\s*45", "36-45"),
        (r"46\s*(?:-|to)\s*59", "46-59"),
        (r"60\s*(?:\+|_or_more|plus)", "60+"),
    ),
    "event.rail": (
        (r"rtgs", "RTGS"),
        (r"npsb", "NPSB"),
        (r"beftn", "BEFTN"),
        (r"internal(?:ly)?(?:\s+(?:one|transfer|payment))?|within\s+the\s+(?:same\s+)?bank|inside\s+the\s+bank", "INTERNAL"),
    ),
    "event.entry_mode": (
        (r"online", "ONLINE"),
        (r"pos|point\s+of\s+sale|in\s+person|in\s+store|at\s+a\s+(?:shop|store|terminal)", "POS"),
    ),
    "event.verdict": ((r"fraud(?:ulent)?", "FRAUD"), (r"legit(?:imate)?", "LEGIT")),
}


def enum_value(fact: str, raw: str) -> str | None:
    raw = re.sub(r"^(?:an?\s+|the\s+)", "", raw.strip())
    if fact == "event.type":
        t = types_in(raw)
        if len(t) == 1 and re.fullmatch(rf"(?:an?\s+)?(?:{_TYPE_ALT})", raw):
            return t[0]
        up = raw.upper().replace(" ", "_")
        return up if up in ENUM_VALUES["event.type"] else None
    for pat, val in _ENUM_PARAPHRASE.get(fact, ()):
        if re.fullmatch(pat, raw):
            return val
    if fact in ENUM_VALUES:
        up = raw.upper()
        if up in ENUM_VALUES[fact]:
            return up
    return None


# -------- subject detection

_KEY_CUES = (
    ("card", r"\b(?:same|this|that|the)\s+card\b|\bcard\s+used\b|\bon\s+(?:this|the\s+same)\s+card\b"),
    ("device", r"\b(?:same|this|that|the)\s+device\b|\bdevice\s+used\b"),
    ("payee", r"\b(?:same|this|that|the)\s+payee(?:'s)?(?:\s+account)?\b|\bpayee\s+account\b|\b(?:to|into)\s+(?:this|that|the\s+same)\s+payee\b|\breceiving\s+account\b"),
    ("account", r"\b(?:same|this|that|the|their|its)\s+(?:source\s+|sending\s+|customer's\s+)?account\b|\baccount\s+has\b|\bfrom\s+(?:the|this)\s+account\b"),
    ("customer", r"\b(?:same|this|that|the)\s+customer\b|\bcustomer\s+has\b|\bthey\b|\btheir\b|\bcustomer's\b|\bthis\s+person\b"),
)


def _key_of(s: str) -> str | None:
    for key, pat in _KEY_CUES:
        if re.search(pat, s):
            return key
    return None


def _agg_of(s: str) -> str | None:
    if re.search(r"\b(?:different|distinct|separate|unique)\b", s):
        return "distinct"
    if re.search(r"\b(?:largest|biggest|highest|maximum|max|single\s+largest|top)\b", s):
        return "max"
    if re.search(r"\b(?:minutes?\s+(?:since|have\s+passed|had\s+passed|ago|elapsed|after)|how\s+long\s+ago|since\s+the\s+(?:latest|last|most\s+recent))\b", s):
        return "since"
    if re.search(r"\b(?:total|sum|summed|added\s+up|combined|altogether|in\s+all|together\s+(?:came|add))\b", s):
        return "sum"
    if re.search(r"\b(?:memo|note|method|new\s+device)\b", s) and re.search(r"\b(?:latest|last|most\s+recent|previous)\b", s):
        return "latest"
    if re.search(r"\b(?:number\s+of|how\s+many|times|count)\b", s):
        return "count"
    return None


def _types_for_feature(s: str, store: Store) -> frozenset | None:
    types: set[str] = set()
    for m in re.finditer(_PH + r"t(\d+)" + _PE, s):
        types |= store.typelists[int(m.group(1))]
    if re.search(r"\boutgoing\s+(?:payments?|transactions?)\b|\bpayments?\s+out\b|\bmoney-?\s*out\b", s):
        types |= OUT_TYPES
    plain = re.sub(_PH + r"[a-z]\d+" + _PE, " ", s)
    plain = re.sub(r"\boutgoing\s+(?:payments?|transactions?)\b", " ", plain)
    # verbs that imply an event type
    if re.search(r"\blog(?:ged)?\s*-?\s*in\b|\blog-?ins?\b|\blogins?\b", plain):
        types.add("LOGIN")
    if re.search(r"\bsim\b", plain):
        types.add("SIM_SWAP")
    if re.search(r"\bpassword\b|\breset\b", plain):
        types.add("PASSWORD_RESET")
    if re.search(r"\bdevice\s+change|\bchanged\s+(?:their\s+|the\s+)?device|\bmoved\s+(?:the\s+account\s+)?to\s+a\s+new\s+device|\bswitched\s+devices?\b", plain):
        types.add("DEVICE_CHANGE")
    if re.search(r"\bcash(?:ed)?[\s-]*outs?\b", plain):
        types.add("MFS_CASHOUT")
    if re.search(r"\bcard\s+(?:payments?|transactions?|purchases?|charges?)\b|\bpaid\s+by\s+card\b", plain):
        types.add("CARD_TXN")
    if re.search(r"\bbill\s+payments?\b|\bbills?\b", plain):
        types.add("BILL_PAY")
    if re.search(r"\btransfers?\b|\btransferred\b", plain):
        types.add("TRANSFER")
    return frozenset(types) if types else None


def _filter_of(s: str, types: frozenset | None) -> str | None:
    if re.search(r"\bfail(?:ed|ing|ure|ures|s)?\b|\bunsuccessful\b|\bdid\s*n[o']t\s+work\b|\bwrong\s+password\b", s):
        return "failed"
    if re.search(r"\bsuccessful(?:ly)?\b|\bsucceeded\b|\bworked\b", s):
        return "success"
    if "_big_" in s:
        return "big10000"
    if "_small_" in s:
        return "small100"
    if re.search(r"\bnever\s+paid\b|\bnew\s+payees?\b|\bfirst[-\s]time\s+payees?\b|\bnot\s+paid\s+before\b|\bfirst[\s_-]seen\b", s):
        return "newpayee"
    return None


def _field_of(s: str, agg: str) -> str | None:
    if agg == "distinct":
        m = re.search(r"\b(?:different|distinct|separate|unique)\s+((?:[a-z'-]+\s+){0,2}[a-z'-]+)", s)
        if m:
            # the counted noun is the first recognisable word after "different"
            for w in m.group(1).split():
                if re.fullmatch(r"agents?", w):
                    return "agent"
                if re.fullmatch(r"devices?|phones?", w):
                    return "device"
                if re.fullmatch(r"customers?|people|persons?|users?", w):
                    return "customer"
                if re.fullmatch(r"send(?:ing|er)s?|accounts?|payers?|sources?", w):
                    return "sender"
        if re.search(r"\bagents?\b", s):
            return "agent"
        if re.search(r"\b(?:send(?:ing|er)s?|sent\s+from|source\s+accounts?|accounts?)\b", s):
            return "sender"
        if re.search(r"\b(?:customers?|people|persons?|users?)\b", s):
            return "customer"
        if re.search(r"\bdevices?\b", s):
            return "device"
    if agg == "latest":
        if re.search(r"\bnew\s+device\b", s):
            return "new_device"
        if re.search(r"\bmemo|note\b", s):
            return "memo"
        if re.search(r"\bmethod\b", s):
            return "method"
    return None


def _match_feature(s: str, store: Store, window: int | None, inc: bool | None) -> tuple[str | None, bool]:
    """Return (feature_name_or_unknown, confident). None if no feature cue."""
    agg = _agg_of(s)
    types = _types_for_feature(s, store)
    if agg is None and window is not None and types:
        agg = "count"  # "made 2 or more transfers in the 30 minutes before"
    if agg is None and types and re.search(r"\b(?:sent|made|had|did|tried|attempted|failed)\b", s) and window is not None:
        agg = "count"
    if agg is None:
        return None, True
    if agg in ("since", "latest") and types is None:
        return None, True
    if agg == "count" and types is None and window is None:
        return None, True
    key = _key_of(s)
    filt = _filter_of(s, types)
    fld = _field_of(s, agg)

    def ok(f: FeatureSpec, use_inc: bool, use_key: bool, use_types: bool) -> bool:
        if f.agg != agg or f.window != window:
            return False
        if use_types and types is not None and f.types != types:
            return False
        if (f.filter or None) != filt:
            return False
        if use_key and key is not None and f.key != key:
            return False
        if fld is not None and f.field is not None and f.field != fld:
            return False
        if use_inc and inc is not None and f.inc != inc:
            return False
        if use_inc and inc is None and f.inc:
            return False  # default reading: "before this one" = current excluded
        return True

    for use_inc, use_key, use_types in (
        (True, True, True),
        (False, True, True),
        (True, False, True),
        (False, False, True),
    ):
        hits = [f for f in FEATURES if ok(f, use_inc, use_key, use_types)]
        if len(hits) == 1:
            confident = use_inc and use_key
            return hits[0].name, confident
        if len(hits) > 1:
            if not use_inc:
                # several features differ only by current inclusion and the
                # text did not say: prefer the excluding one if unique
                exc = [h for h in hits if not h.inc]
                if len(exc) == 1:
                    return exc[0].name, False
            raise GrammarError(f"ambiguous feature: {[h.name for h in hits]}")
    # Feature-shaped phrase with no table entry (e.g. an undefined window):
    # RL §1.6 item 5 -- it reads a missing fact.
    desc = f"{agg}:{'/'.join(sorted(types or []))}:{key}:{window}:{filt}"
    return UNKNOWN_PREFIX + desc, False


# Patterns for built-ins and event fields, most specific first.
# Each entry: (fact, regex, kind) where kind is the value type.
_SUBJECTS: tuple[tuple[str, str, str], ...] = (
    ("counterparty.mins_since_beneficiary_add", r"^(?=.*\bminutes?\b).*?(?:\bbeneficiar|\b(?:added|saved)\s+(?:this|the|that)\s+payee\b|\bsaved\s+(?:as\s+)?a\s+payee\b)", "int"),
    ("counterparty.confirmed_fraud", r"\bconfirmed\b.*\bfraud|\bfraud\w*\b.*\bconfirmed\b", "bool"),
    ("counterparty.first_seen_days", r"\bdays?\b.*\bfirst\s+(?:paid|seen|sent)|\bfirst\s+(?:paid|seen|sent).*\bdays?\b", "int"),
    ("event.counterparty.first_seen", r"\bdate\b.*\bfirst\s+(?:paid|seen)|\bfirst[\s_-]seen\s+date\b|\bfirst[\s_-]seen\b", "str"),
    ("counterparty.is_new", r"\bnever\s+(?:paid|sent\s+(?:money\s+)?to)\b|\bnew\s+payee\b|\bpayee\s+(?:is|was)\s+new\b|\bfirst\s+time\s+(?:paying|they\s+pay|sending)\b|\b(?:has|have|had)\s+(?:already\s+)?paid\s+before\b|\bpaid\s+(?:this\s+payee\s+)?before\b|\bpayee\s+is\s+new\b|\bwhether\s+the\s+payee\s+is\s+new\b", "bool"),
    ("txn.amount_pct_of_monthly_avg", r"\bper\s*cent|\bpercent|%|\bpercentage\b", "int"),
    ("txn.hour", r"\bhour\b|\bo'clock\b|\bclock\b", "int"),
    ("account.balance", r"\bbalance\b|\bcould\s+still\s+spend\b|\bavailable\s+to\s+spend\b|\bspendable\b", "int"),
    ("event.customer.avg_monthly_out", r"\baverage\s+monthly\b|\bmonthly\s+average\b|\bmonthly\s+outgoing\b|\bspends?\s+per\s+month\b", "int"),
    ("event.customer.account_age_days", r"\baccount\s+(?:was\s+)?opened\b|\baccount\s+age\b|\baccount\s+is\s+.*\bdays?\s+old\b|\bopened\b.*\bdays?\b|\bdays?\b.*\bopened\b|\bage\s+of\s+the\s+account\b", "int"),
    ("event.customer.last_active_days", r"\blast\s+active\b|\binactive\b|\bdormant\s+for\b|\bsince\s+.*\blast\s+(?:used|active)\b", "int"),
    ("event.beneficiary.account_id", r"\b(?:beneficiary|saved\s+payee)(?:'s)?\s+account\b|\baccount\s+(?:saved|added)\s+as\s+(?:a\s+)?payee\b", "str"),
    ("event.beneficiary.bank", r"\b(?:beneficiary|saved\s+payee)(?:'s)?\s+bank\b", "str"),
    ("event.beneficiary.name", r"\b(?:beneficiary|saved\s+payee)(?:'s)?\s+name\b", "str"),
    ("event.counterparty.bank", r"\bpayee(?:'s)?\s+bank\b|\bbank\s+of\s+the\s+payee\b|\breceiving\s+bank\b|\bbank\s+(?:it|the\s+money)\s+(?:is|was|goes)\s+(?:sent\s+)?to\b", "str"),
    ("event.counterparty.name", r"\bpayee(?:'s)?\s+name\b|\bname\s+of\s+the\s+payee\b|\bpayee\s+is\s+called\b", "str"),
    ("event.counterparty.account_id", r"\bpayee(?:'s)?\s+account\b|\baccount\s+(?:of\s+the\s+payee|being\s+paid|it\s+goes\s+to)\b|\bpayee\b", "str"),
    ("event.merchant.category", r"\bmerchant(?:'s)?\s+category\b|\bwhat\s+the\s+merchant\s+sells\b|\bcategory\s+of\s+the\s+merchant\b|\bkind\s+of\s+merchant\b|\bmerchant\s+sells\b", "str"),
    ("event.merchant.country", r"\bmerchant(?:'s)?\s+country\b|\bcountry\s+of\s+the\s+merchant\b|\bmerchant\s+is\s+(?:based|located)\b", "str"),
    ("event.merchant.id", r"\bmerchant\b", "str"),
    ("event.biller_category", r"\bbill(?:er)?\s+category\b|\bkind\s+of\s+bill\b|\bbill\s+(?:type|kind)\b|\bwhat\s+(?:kind\s+of\s+)?bill\b|\bbiller\b|\bcategory\s+of\s+(?:the\s+)?bill\b", "str"),
    ("event.source_country", r"\bcountry\b.*\bremittance\b|\bremittance\b.*\bcountry\b|\bsource\s+country\b|\bcame\s+from\b.*\bcountry\b|\bcountry\s+(?:it|the\s+money)\s+came\s+from\b", "str"),
    ("event.source", r"\bwho\s+paid\s+the\s+salary\b|\bsalary\s+(?:source|payer)\b|\bsource\s+of\s+the\s+salary\b|\bemployer\b|\bsource\b", "str"),
    ("event.method", r"\breset\s+method\b|\bmethod\b|\bhow\s+the\s+password\s+was\s+reset\b", "str"),
    ("event.agent_id", r"\bagent\b", "str"),
    ("event.entry_mode", r"\bentry\s+mode\b|\bhow\s+the\s+card\s+was\s+used\b|\bonline\b|\bpoint\s+of\s+sale\b|\bin\s+person\b", "enum"),
    ("event.card_id", r"\bcard\b", "str"),
    ("event.old_device_id", r"\b(?:old|previous|former)\s+device\b|\bdevice\s+before\s+the\s+change\b", "str"),
    ("event.new_device_id", r"\bnew\s+device\b|\bdevice\s+after\s+the\s+change\b", "str"),
    ("event.customer.segment", r"\bsegment\b|\bstudents?\b|\bsalaried\b|\bbusiness\s+customers?\b|\belderly\b|\bexpat\b|\bgeneral\s+customers?\b", "enum"),
    ("event.customer.age_band", r"\bage\s+band\b|\baged\b|\bage\s+group\b|\bage\b", "enum"),
    ("event.customer.home_geo", r"\bhome\s+(?:city|district|area|town|geo|location|place)\b|\busual\s+(?:city|district|area)\b", "str"),
    ("event.rail", r"\brail\b|\brtgs\b|\bnpsb\b|\bbeftn\b|\binternal\s+(?:transfer|one|payment)\b|\bsent\s+internally\b|\btransfer\s+is\s+internal\b|\bwithin\s+the\s+bank\b", "enum"),
    ("event.memo", r"\bmemo\b|\bnote\b|\bmessage\b|\bdescription\b", "str"),
    ("event.success", r"\blog(?:-|\s)?in\b.*\b(?:worked|succeeded|successful|failed|success)\b|\bsuccess\b", "bool"),
    ("event.ref_seq", r"\bref(?:erence)?[\s_-]?seq\b|\bsequence\s+number\b|\brefers?\s+to\b|\bseq\b|\bearlier\s+event\s+the\s+verdict\s+is\s+about\b|\bevent\s+the\s+verdict\s+(?:is\s+)?(?:about|on|for)\b", "int"),
    ("event.verdict", r"\bverdict\b", "enum"),
    ("event.device_id", r"\bdevice\b", "str"),
    ("event.geo", r"\bwhere\b|\bplace\b|\blocation\b|\bcity\b|\bdistrict\b|\bgeo\b|\bmade\s+from\b|\bmade\s+in\b", "str"),
    ("event.type", r"\bevent\s+type\b|\btype\s+of\s+(?:the\s+)?event\b|\bkind\s+of\s+event\b", "enum"),
    ("event.customer.id", r"\bcustomer(?:'s)?\s+id\b|\bcustomer\s+is\s+" + _PH, "str"),
    ("event.account_id", r"\baccount(?:'s)?\s+id\b|\baccount\s+is\s+" + _PH + r"|\bown\s+account\b", "str"),
    ("event.amount", r"\bamount\b|\btaka\b|\bsum\s+of\s+money\b|\bhow\s+much\b|\bvalue\s+of\s+the\b", "int"),
)

_GEO_HOME_RE = re.compile(
    r"\b(?:in|from|at|is)\s+(?:the\s+)?(?:customer's|their|his|her)\s+(?:own\s+)?(?:home|usual)\s+(?:city|district|area|town|place|geo|location)\b"
    r"|\bhome\s+(?:city|district|area|geo|location)\s+(?:is\s+)?(?:exactly\s+)?(?:the\s+same\s+as|equal\s+to|matches)\b"
    r"|\b(?:where|place|location|geo|city)\b.*\b(?:same\s+as|exactly|matches|equal\s+to)\b.*\bhome\b"
    r"|\bat\s+home\b|\baway\s+from\s+(?:the\s+customer's\s+|their\s+)?home\b|\boutside\s+(?:the\s+customer's\s+|their\s+)?home\b"
    r"|\bgeo\s+is\s+home\b|\bwhether\s+.*\bhome\b"
)


def _event_type_leaf(s: str) -> Leaf | None:
    """'it's a card payment' / 'the event is a transfer' -> event.type eq."""
    m = re.fullmatch(
        rf"(?:it|this|the\s+(?:event|payment|transaction))\s*(?:'s|is|was)\s+(?P<neg>not\s+)?(?:an?\s+)?(?P<t>{_TYPE_ALT})",
        s,
    )
    if m:
        t = types_in(m.group("t"))
        if len(t) == 1:
            if m.group("neg"):
                return None  # convention never says this; let it fail loudly
            return Leaf("event.type", "eq", t[0])
    return None


def make_grounder(store: Store, uncertain: list[str]):
    def ground(leaf_text: str) -> Condition:
        s = " " + store.expand_parens(leaf_text) + " "
        s = re.sub(r"\s+", " ", s).strip()
        s = re.sub(r"^(?:that|whether)\s+", "", s)
        s = s.replace("’", "'")
        et = _event_type_leaf(s)
        if et:
            return et

        # window & current-inclusion phrases
        window = None
        inc: bool | None = None
        wm = list(_WINDOW_RE.finditer(s))
        if wm:
            window = int(wm[-1].group("w"))
            if "including" in (wm[-1].group("tail") or ""):
                inc = True
            s_now = s[: wm[-1].start()] + " " + s[wm[-1].end() :]
        else:
            s_now = s
        if "_inc_" in s_now or _INC_RE.search(s_now):
            s_now = s_now.replace("_inc_", " ")
            inc = True
            s_now = _INC_RE.sub(" ", s_now)
        elif "_exc_" in s_now or _EXC_RE.search(s_now):
            inc = False
            s_now = _EXC_RE.sub(" ", s_now.replace("_exc_", " "))
        # fixed feature filters that look like thresholds
        s_now = _FILTER_BIG.sub(" _big_ ", s_now)
        s_now = _FILTER_SMALL.sub(" _small_ ", s_now)
        s_now = re.sub(r"\s+", " ", s_now).strip()

        # enum-valued subjects whose values look like numbers ("aged 60 or more")
        if re.search(r"\baged?\b|\bage\s+band\b|\bage\s+group\b", s_now) and not re.search(r"\baccount\b", s_now):
            return _enum_leaf("event.customer.age_band", s_now, store)

        cmp = _find_comparator(s_now)
        _check_single_comparison(s_now, cmp)
        subject = s_now
        if cmp is not None:
            subject = (s_now[: cmp.span[0]] + " " + s_now[cmp.span[1] :]).strip()

        # 1) features (history aggregates)
        feat, confident = _match_feature(s_now, store, window, inc)
        if feat is None and cmp is not None and cmp.since:
            # "the customer's latest SIM swap was 60 minutes ago or less"
            feat, confident = _match_since(s_now, store)
        if feat is not None:
            if cmp is None:
                raise GrammarError(f"no comparison in {leaf_text!r}")
            if not confident:
                uncertain.append(leaf_text)
            return _leaf_from_cmp(feat, cmp, store, "int" if not feat.startswith("f.last") and feat != "f.new_device" else "str")
        if window is not None:
            # a window was named but nothing in the table fits
            uncertain.append(leaf_text)
            if cmp is None:
                raise GrammarError(f"no comparison in {leaf_text!r}")
            return _leaf_from_cmp(UNKNOWN_PREFIX + "window", cmp, store, "int")

        # 2) geo_is_home proposition
        if _GEO_HOME_RE.search(subject) and not (cmp and cmp.raw and _PH + "q" in (cmp.raw or "")):
            if cmp is not None and cmp.op in ("eq", "neq") and cmp.raw and cmp.raw.strip() in ("true", "false"):
                return _leaf_from_cmp("txn.geo_is_home", cmp, store, "bool")
            if cmp is not None and cmp.op == "is_missing":
                return Leaf("txn.geo_is_home", "is_missing", None)
            if cmp is None:
                _check_whole_statement(subject)
            neg = bool(re.search(r"\bnot\b|\baway\b|\boutside\b|\bisn't\b|\bwasn't\b|\bother\s+than\b", subject))
            return Leaf("txn.geo_is_home", "eq", not neg)

        # 3) built-ins and event fields
        for fact, pat, kind in _SUBJECTS:
            if re.search(pat, s_now):
                if fact == "event.amount" and _agg_of(s_now) in ("sum", "max"):
                    continue
                _check_no_stray_enum(fact, s_now)
                return _ground_fact(fact, kind, cmp, s_now, subject, store, uncertain, leaf_text)
        # 4) something the table does not define (risk score, ...)
        if cmp is None:
            raise GrammarError(f"cannot understand condition {leaf_text!r}")
        uncertain.append(leaf_text)
        return _leaf_from_cmp(UNKNOWN_PREFIX + re.sub(r"[^a-z0-9]+", "_", subject)[:40], cmp, store, "any")

    return ground


_NUM_CMP_RE = re.compile(
    rf"\b(?:at\s+least|at\s+most|no\s+more\s+than|no\s+less\s+than|no\s+fewer\s+than|more\s+than|less\s+than|fewer\s+than)\s+{_N}"
    rf"|(?<![\w.]){_N}(?:\s+[a-z'%-]+){{0,4}}?\s+_or_(?:more|less)\b"
)


def _check_single_comparison(s: str, cmp: "_Cmp | None") -> None:
    """A leaf holds exactly one comparison; anything more means a clause
    would be dropped, so refuse instead of guessing."""
    spans = []
    for m in _NUM_CMP_RE.finditer(s):
        if not any(a < m.end() and m.start() < b for a, b in spans):
            spans.append(m.span())
    if len(spans) > 1:
        raise GrammarError(f"more than one comparison in one condition: {s!r}")
    if cmp is not None and cmp.op in ("gt", "gte", "lt", "lte") and spans:
        a, b = spans[0]
        if not (a < cmp.span[1] and cmp.span[0] < b):
            raise GrammarError(f"comparison and threshold disagree in {s!r}")


_ENUM_SIGNALS = {
    "event.rail": r"\b(?:rtgs|npsb|beftn)\b",
    "event.entry_mode": r"\bonline\b|\bpoint\s+of\s+sale\b",
    "event.customer.segment": r"\b(?:students?|salaried|elderly|expat)\b",
}


def _check_no_stray_enum(fact: str, s: str) -> None:
    for owner, pat in _ENUM_SIGNALS.items():
        if owner != fact and re.search(pat, s):
            raise GrammarError(f"{owner} value left over while reading {fact}: {s!r}")


def _match_since(s: str, store: Store) -> tuple[str | None, bool]:
    types = _types_for_feature(s, store)
    if not types:
        return None, True
    filt = _filter_of(s, types)
    key = _key_of(s)
    hits = [f for f in FEATURES if f.agg == "since" and f.types == types and (f.filter or None) == filt]
    if key:
        keyed = [f for f in hits if f.key == key]
        if keyed:
            hits = keyed
    if len(hits) == 1:
        return hits[0].name, True
    if not hits:
        return UNKNOWN_PREFIX + "since", False
    raise GrammarError(f"ambiguous minutes-since feature {[h.name for h in hits]}")


def _enum_leaf(fact: str, s: str, store: Store) -> Leaf:
    m = re.search(_PH + r"l(\d+)" + _PE, s)
    if m:
        items = store.valuelists[int(m.group(1))]
        neg = bool(re.search(r"\bnone\s+of\b|\bnot\s+one\s+of\b", s))
        return Leaf(fact, "not_in" if neg else "in", tuple(_parse_scalar(i, store, fact) for i in items))
    if re.search(r"missing_or_null", s):
        return Leaf(fact, "is_missing", None)
    neg = bool(re.search(r"\bnot\b|n't\b|\bsomething\s+other\s+than\b|\bother\s+than\b", s))
    # strip the subject words, keep the value phrase
    tail = re.sub(
        r"^.*?\b(?:is\s+not\s+equal\s+to|is\s+something\s+other\s+than|does\s+not\s+equal|is\s+equal\s+to|equals|is\s+exactly|is|are|was|aged)\s+",
        "",
        s,
    )
    for cand in (tail, s):
        cand = cand.strip()
        v = None
        try:
            v = _parse_scalar(cand, store, fact)
        except GrammarError:
            # search for an enum phrase inside
            for pat, val in _ENUM_PARAPHRASE.get(fact, ()):
                if re.search(rf"\b(?:{pat})(?:\b|$)", cand):
                    v = val
                    break
        if v is not None or cand in ("null",):
            return Leaf(fact, "neq" if neg else "eq", v)
    raise GrammarError(f"cannot read enum value in {s!r}")


_EXTRA_CLAUSE_RE = re.compile(r"\b(?:while|whilst|whereas|although|though|but|plus|as\s+well\s+as|at\s+the\s+same\s+time)\b")


def _check_whole_statement(s: str) -> None:
    """A yes/no or enum statement with no comparator must not carry another
    clause (a number, or a joining word), or that clause would be dropped."""
    bare = re.sub(_PH + r"\w+" + _PE, " ", s)
    if re.search(r"\d", bare) or _EXTRA_CLAUSE_RE.search(bare):
        raise GrammarError(f"statement carries an extra clause: {s!r}")


def _ground_fact(fact, kind, cmp, s_now, subject, store, uncertain, leaf_text) -> Condition:
    if kind == "enum" and (cmp is None or cmp.op in ("eq", "neq") or cmp.lst is not None):
        if cmp is None or cmp.op in ("in", "not_in") or (cmp.raw and enum_value(fact, cmp.raw.strip().rstrip(".")) is None and not re.search(_PH + "q|\\btrue\\b|\\bfalse\\b|\\bnull\\b|\\d", cmp.raw or "")):
            if cmp is None:
                _check_whole_statement(s_now)
            return _enum_leaf(fact, s_now, store)
    if kind == "bool" and (cmp is None or (cmp.op == "eq" and cmp.raw is None)):
        _check_whole_statement(s_now)
        return Leaf(fact, "eq", _bool_proposition(fact, s_now))
    if cmp is None:
        # "sent by RTGS" handled above; a bare string fact with no comparator
        raise GrammarError(f"no comparison for {fact} in {leaf_text!r}")
    return _leaf_from_cmp(fact, cmp, store, kind)


def _bool_proposition(fact: str, s: str) -> bool:
    if fact == "counterparty.is_new":
        if re.search(r"\bnever\b|\bnew\b|\bfirst\s+time\b|\bnot\s+(?:paid|sent)\b", s):
            return not bool(re.search(r"\bnot\s+new\b|\bisn't\s+new\b", s))
        return False  # "a payee they have paid before"
    if fact == "event.success":
        return not bool(re.search(r"\bfail|\bdid\s*n[o']t\s+work|\bunsuccessful\b", s))
    if fact == "counterparty.confirmed_fraud":
        return not bool(re.search(r"\bnot\b|\bnever\b|\bisn't\b|\bhasn't\b", s))
    raise GrammarError(f"cannot read a yes/no statement for {fact}")


def _leaf_from_cmp(fact: str, cmp: _Cmp, store: Store, kind: str) -> Leaf:
    if cmp.op == "is_missing":
        return Leaf(fact, "is_missing", None)
    if cmp.op in ("in", "not_in", "contains_any"):
        items = store.valuelists[cmp.lst]
        vals = tuple(_parse_scalar(i, store, fact) for i in items)
        if cmp.op == "contains_any":
            vals = tuple(v for v in vals)  # non-strings stay; they never match
        return Leaf(fact, cmp.op, vals)
    if cmp.op in ("gt", "gte", "lt", "lte"):
        return Leaf(fact, cmp.op, cmp.num)
    # eq / neq
    return Leaf(fact, cmp.op, _parse_scalar(cmp.raw or "", store, fact))


# ============================================================ entry point


@dataclass(frozen=True)
class RuleHints:
    """Facts read straight from the text, used to cross-check model output."""

    outcome: Outcome | None
    stop: bool | None
    quotes: tuple[str, ...]
    numbers: frozenset[int]


_NUMBER_RE = re.compile(r"(?<![\w.])-?\d[\d,]*(?![\w.]\d)")


def rule_hints(text: str) -> RuleHints:
    store = Store()
    s = normalize(text, store)
    try:
        outcome, stop, _ = extract_outcome(s, need_condition=False)
    except GrammarError:
        outcome, stop = None, None
    bare = re.sub(_PH + r"\w+" + _PE, " ", s)
    numbers = set()
    for m in _NUMBER_RE.finditer(bare):
        digits = m.group(0).replace(",", "")
        if digits.lstrip("-").isdigit():
            numbers.add(int(digits))
            numbers.add(abs(int(digits)))
    return RuleHints(outcome, stop, tuple(store.quotes), frozenset(numbers))


def parse_rule_text(text: str) -> ParseReport:
    store = Store()
    s = normalize(text, store)
    outcome, stop, cond_text = extract_outcome(s)
    cond_text = protect(cond_text, store)
    tokens = _TOKEN_RE.findall(cond_text)
    if not tokens:
        raise GrammarError("empty condition")
    uncertain: list[str] = []
    parser = _Parser(tokens, make_grounder(store, uncertain))
    cond = parser.parse_all()
    return ParseReport(cond, outcome, stop, uncertain)
