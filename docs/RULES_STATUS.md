# T2 — Rule Intelligence status

**Owner:** Samprity Haque (`feature/rule-intelligence`)
**Scope:** `app/rules/**`, `tests/rules/**`, this file. No other owner's files were touched.

## Modules

| File | What it does |
|---|---|
| `app/rules/ast.py` | Typed, immutable AST (`Leaf`, `All`, `AnyOf`, `Not`, `Outcome`, `CompiledRule`, `CompiledRuleset`), shape validation, strict JSON→AST for untrusted candidates |
| `app/rules/operators.py` | The 10 operators. Strict JSON typing (`True != 1`), missing/mismatch → false (incl. `neq`/`not_in`), NFC+lower substring for `contains_any`, arbitrary-size ints, never raises |
| `app/rules/semantics.py` | Keyword table knowledge for grounding: 36 event paths, 8 built-ins, 49 feature descriptors (agg/types/key/window/filter/inc), enums, outcome vocabulary |
| `app/rules/grammar.py` | Deterministic English→AST: quote protection, outcome extraction (first/last, 1–2 sentences), protection of `X or more`, `missing or null`, type lists, value lists, parentheticals, empty groups; recursive descent for both/either/spoken lists/`it is not the case that`; leaf grounding (window, current inclusion, fixed filters, comparator, typed value) |
| `app/rules/compiler.py` | `async compile_ruleset(raw)`, `default_only(raw)`, `CompilationError`. All-or-nothing, disabled rules skipped unparsed, sort by `(priority, id)` code-point order, static fact dependencies, cache keyed by compiler version + exact text |
| `app/rules/evaluator.py` | `evaluate_rules(ruleset, resolve_fact) -> RuleResult`, central `aggregate_matches()`, memoised fact callback, `explain()` helper |
| `app/rules/llm_fallback.py` | Optional compile-time-only model fallback; **off by default** |

## Interface for T1 (unchanged from handoff §2.3)

```python
from app.rules import compile_ruleset, default_only, evaluate_rules, explain, CompilationError

try:
    rs = await compile_ruleset(raw_ruleset)        # SESSION_START / RULES_UPDATE
except CompilationError:
    rs = default_only(raw_ruleset)                 # failed start; failed update keeps the old one
result = evaluate_rules(rs, lambda k: resolve_fact(k, ctx))   # step 4 only
# result.decision / reason_codes / matched_rules / freeze_requested / facts
text = explain(result, final_decision, final_reasons)          # optional
```

* `RuleResult` is imported from `app.contracts` when it exists; until T1 merges it, an identical local dataclass is used.
* `result.facts` already holds exactly the echo set: every known built-in/feature read by any enabled rule (incl. post-stop and short-circuited leaves), `null` when missing, no `event.*`, no disabled rules, no unknown names.
* `freeze_requested` is true when any matched DECLINE rule says freeze. T1 applies it only if the final decision is DECLINE.
* I did not create `app/__init__.py`: `app` works as a namespace package until T1 adds it.

## Interface used from T3

`resolve_fact(keyword, ctx)` is called only through the evaluator callback, and only for names in the keyword table. Unknown names never reach T3. When `app.features` is importable, `KEYWORDS` is used in the fallback prompt and a test checks that `is_known_fact` agrees with T2's table.

## Tests

```
python -m pytest tests/rules -q
174 passed, 1 skipped
```

The skip is the T3 registry agreement test, which runs once `app.features` is merged.

| File | Covers |
|---|---|
| `test_operators.py` | truth table per operator × missing/null/bool/int/string/list; huge ints; NFC Bengali; no casefold |
| `test_evaluator.py` | default, stop match/non-match, post-stop fact echo, short-circuit echo, memoisation, unknown facts, empty groups, freeze aggregation, reason dedup, priority + code-point id order, disabled-rule facts excluded, explanation |
| `test_compiler.py` | 59 hand-written English→AST cases (official N0 ASTs, outcome first/last, every boundary word, built-ins, enums, quoted literals, type mismatch, 25+ features, NOT, empty groups/lists), undefined window/fact → missing, compile failure atomicity |
| `test_night0_rules.py` | R-1 and R-2 wordings compile to the same rule; seq-6 facts → HOLD / `[ACCOUNT_TAKEOVER]` / `[R-ATO-03]` / exact facts |
| `test_security_and_regressions.py` | injection-like quoted literals, quoted `and/or/decline`, untrusted candidate ASTs, fallback timeout → 422 with nothing published, keyword-table cardinality, 32 held-out paraphrases |

**Performance:** a cold compile of 32 rules takes about 32 ms, and cached compiles are near-instant. Evaluation resolves each fact once per event.

## Provisional interpretations (need organizer confirmation, handoff §12)

1. **Several matching rules.** Decision is the most severe (DECLINE > HOLD > APPROVE). `reason_codes` are the matched rules' reasons in evaluation order, first occurrence only, with NONE dropped, or `["NONE"]` if none are left. All of this is in `aggregate_matches()` and can be changed in one place.
2. **Undefined features or windows** (e.g. "failed logins in the 50 minutes before") compile to an `unknown.*` fact. It always reads missing and is never echoed (RL §1.6 item 5). This is not a 422.
3. **Current inclusion not stated** for a feature that only exists as current-inclusive (e.g. `f.cp_senders_30m`): the parser picks the only feature that fits. When both versions exist, it picks the excluding one.
4. **Negation inside an enum phrase** ("is not sent by RTGS") compiles to `neq`, not to a silent `eq`.

## Known limits / unsupported wording classes

* A spoken list nested inside another spoken list without both/either wording: the inner list runs to the end of the outer one.
* Bare `and` inside a single fact description that isn't a list of event types or verbs ("logged in or made transfers" is handled).
* Value lists made of unquoted words that aren't official enum words. The conventions say open text is always quoted, so this shouldn't occur.
* When grounding is unsure (no exact table match), the rule still compiles, the phrase reads as missing, and the event is logged. If the fallback is enabled, it is asked first.

## Optional model fallback

It is off unless `NIGHT_WATCH_LLM=1` and `ANTHROPIC_API_KEY` are set and the `anthropic` package is installed. The `anthropic` package is **not** in the project dependencies; that is the lead's call. Model: `claude-opus-5-5` (`NIGHT_WATCH_LLM_MODEL` overrides it), effort `low`, 5 s timeout, no retries, no tools.

The model gets only the rule text and the keyword table. Its reply is parsed as JSON and rebuilt through the strict AST validators, and any keyword outside the table is rejected. A timeout or invalid reply means `CompilationError` → 422, and nothing partial is ever installed.

## Security checks performed

* There is no `eval`, `exec`, shell or dynamic import on any path. Rule text is only regex-matched.
* Quoted literals are kept byte-exact and never parsed as grammar.
* Memo and other customer text never reach the compiler or the model.
* Evaluation and resolver failures read as missing and never raise.
