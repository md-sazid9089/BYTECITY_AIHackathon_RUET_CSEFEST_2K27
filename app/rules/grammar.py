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
            if not self.eat(("and",)):
                raise GrammarError("'both' without 'and'")
            self.skip_fillers()
            b = self.parse_item(terms)
            return All((a, b))
        if tok == "either" and self.peek(1) not in ("of",):
            self.i += 1
            a = self.parse_item(frozenset(terms | {"or"}))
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


