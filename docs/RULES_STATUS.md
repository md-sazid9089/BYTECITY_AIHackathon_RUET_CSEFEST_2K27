# T2 — Rule Intelligence status

**Owner:** Samprity Haque (`feature/rule-intelligence`, code as of `ee3ba34`, based on `main@9fa5948`)
**Scope:** `app/rules/**`, `tests/rules/**`, this file. No other owner's files were touched, and no dependency was added.

## 1. Implementation status

| File | What it does |
|---|---|
| `app/rules/ast.py` | Typed, immutable AST (`Leaf`, `All`, `AnyOf`, `Not`, `Outcome`, `CompiledRule`, `CompiledRuleset`), shape validation, strict JSON→AST for untrusted candidates |
| `app/rules/operators.py` | The 10 operators. Strict JSON typing (`True != 1`); missing, null or mismatched → false, including `neq`/`not_in`; NFC + lower-case substring for `contains_any`; arbitrary-size ints; never raises |
| `app/rules/semantics.py` | Keyword table: 36 event paths, 8 built-ins, 49 feature descriptors (agg, types, key, window, filter, inc); enums; outcome vocabulary |
| `app/rules/grammar.py` | Deterministic English→AST: quote protection, outcome extraction, phrase protection, recursive descent for both/either/spoken lists/"it is not the case that", leaf grounding. Refuses a leaf rather than dropping part of it. `rule_hints()` exposes outcome, numbers and quotes for cross-checking |
| `app/rules/compiler.py` | `compile_ruleset`, `default_only`, `CompilationError`. All-or-nothing; disabled rules skipped unparsed; `(priority, id)` code-point order; static fact dependencies; content-addressed cache; request-aware deadline, bounded retries, bounded concurrency and single-flight for the fallback |
| `app/rules/evaluator.py` | `evaluate_rules(ruleset, resolve_fact) -> RuleResult`, central `aggregate_matches()`, memoised fact callback, `explain()` |
| `app/rules/llm_fallback.py` | Optional compile-time-only model fallback, **off by default**. Structured output (unrolled JSON schema), strict validation and semantic cross-check |

### Defects fixed in the hardening pass

| Priority | Defect | Fix and regression test |
|---|---|---|
| P0 | "the number of days ago, **on a Dhaka calendar**, that…" failed to compile (`counterparty.first_seen_days`) | The calendar/clock remark is protected even between commas · `test_keyword_coverage` |
| P0 | "the account **saved as a payee**" grounded to `counterparty.mins_since_beneficiary_add` instead of `event.beneficiary.account_id` | The minutes keyword now needs the word "minutes" · `test_keyword_coverage` |
| P0 | "the **seq** of the earlier event the verdict is about" grounded to `event.verdict` instead of `event.ref_seq` | `ref_seq` is matched before `verdict` · `test_keyword_coverage` |
| P0 | A leaf holding two numeric comparisons, or a stray enum word, could silently drop a clause | The leaf is refused, so the rule fails or goes to the fallback instead · whole suite |
| P0 | The model fallback trusted any schema-valid answer | Cross-check against the text: outcome and stop, every number, every quoted literal, and every leaf the grammar already read · `test_llm_fallback` |
| P1 | No deadline propagation; the fallback could use 5 s regardless of time already spent | `compile_ruleset(raw, budget_s=…)`; no call is started with < 0.75 s left; 0.25 s headroom kept |
| P1 | No retry, no concurrency cap, duplicate calls for identical texts | One retry on 408/409/429/5xx, connection errors and bad replies; none on auth or request errors; 8 parallel calls per event loop; single-flight per text, shielded against cancellation |
| P1 | A degraded result (provider down) was cached for good | Not cached while the fallback is configured; provider failures are never cached |
| P1 | Cache key ignored the keyword table | Key = compiler version + keyword-table digest + exact text; oldest entry evicted at 4096 |
| P1 | NaN or infinity from model JSON crashed the converter | Rejected as `AstError` |

### Keyword coverage

All 93 official keywords (36 + 8 + 49, checked against RL §2 and T3's `REGISTRY`) compile from a desk-style phrase written from the meaning column, in both condition-first and outcome-first form: **186 of 186**. The near-collisions stay apart (`out_count_10m`/`out_sum_15m`/`out_count_30m`/`out_sum_30m`). Unsupported windows (17, 45 and 50 minutes) become `unknown.*`, never the nearest real feature. Matrix: `tests/rules/test_keyword_coverage.py::PHRASES`.

### Remaining unsupported wording

* A spoken list nested inside another spoken list without both/either wording: the inner list runs to the end of the outer one.
* A bare `and` inside one fact description that isn't a list of event types or verbs.
* Unquoted value lists made of words that aren't official enum values (the conventions say open text is quoted).
* Paraphrases far from the desk conventions ("zooms past 70000"): `CompilationError`, unless the fallback is enabled.

## 2. Test evidence

Commands run from the repository root with Python 3.14.6 and pytest 9.1.1:

```
python -m pytest tests/rules -q -p no:cacheprovider
603 passed, 8 skipped        # this branch alone
```

The 8 skips need files from other branches: 7 Night 0 fixture tests (the fixture is on `main`) and the T3 registry agreement test. In a scratch copy of `origin/main` (T3 features + fixture) plus T1's `app/contracts.py` plus this branch:

```
python -m pytest tests -q -p no:cacheprovider
647 passed, 0 skipped        # 36 T3 tests + all 611 T2 tests
```

| File | Count | Covers |
|---|---|---|
| `test_operators.py` | 73 | per-operator truth tables × missing/null/bool/int/huge/negative/string/list; NFC Bengali; no casefold; the brief's 22-row truth table |
| `test_evaluator.py` | 11 | default, stop, post-stop and short-circuit fact echo, memoisation, unknown facts, empty groups, freeze, reason dedup, ordering, explanation |
| `test_compiler.py` | 62 | hand-written English→AST cases, quoted literals, type mismatches, unknown facts, atomic failure |
| `test_keyword_coverage.py` | 194 | all 93 keywords × 2 shapes, near-collisions, unsupported windows |
| `test_property_based.py` | 153 | 2,000 random AST × fact pairs vs an independent reference evaluator; 500 algebraic-law trials; 150 random nested English rules (generated from expected ASTs, compared by behaviour on 8 fact assignments each) |
| `test_llm_fallback.py` | 38 | **mocked** provider: timeout, 429, 500, 529, connection, invalid/truncated JSON, cut-off reply, 14 kinds of bad candidate, no credentials, budget, bounded retries and concurrency, single-flight, cancellation, no failure caching |
| `test_lifecycle_and_cache.py` | 18 | non-APPROVE defaults, all-or-nothing, disabled gibberish, immutability, replacement, cache keys, concurrent compiles, Unicode id order, provisional aggregation |
| `test_night0_fixture.py` | 7 | reads `Night_Watch_Night_0.json`: R-1/R-2 ASTs equal the RL p8 reference; seq 6 exact; seq 6 again through **T3's real `resolve_fact`**; mutated thresholds, ids, priorities, outcomes, defaults and facts |
| `test_night0_rules.py` | 2 | the same Night 0 checks without the fixture file |
| `test_security_and_regressions.py` | 53 | injection-like literals (incl. the brief's four), quoted grammar words, untrusted candidates, 32 held-out paraphrases |

**Night 0:** seq 6 gives HOLD / `["ACCOUNT_TAKEOVER"]` / `["R-ATO-03"]` / no freeze, with facts `{f.mins_since_sim_swap: 15, counterparty.is_new: true, f.out_count_10m: 0, f.failed_logins_45m: 2}`, both from the fixture's facts and from T3's resolver over the fixture history. The final balance and the HTTP replay (seq 4 before seq 3, concurrently) belong to T1 and were not run: there is no T1 service yet.

**Provider tests:** all mocked. Live provider reliability is **not** measured: no credentials are configured and the SDK isn't installed.

**Performance** (`python tests/rules/bench_rules.py`, laptop, includes `asyncio.run` overhead):

| Measure | p50 | p95 | max |
|---|---|---|---|
| compile 10 rules, cold | 4.7 ms | 29.6 ms | 31.0 ms |
| compile 50 rules, cold | 13.5 ms | 33.9 ms | 35.3 ms |
| compile 30 rules, cached | 2.3 ms | 4.0 ms | 4.2 ms |
| 20 concurrent 30-rule compiles, cold | 18.8 ms | 29.9 ms | 29.9 ms |
| evaluate five-level condition | 0.002 ms | 0.002 ms | 0.10 ms |
| evaluate 50-rule ruleset (17 facts) | 0.042 ms | 0.051 ms | 0.41 ms |

There is no global lock around evaluation. Facts are resolved once per event and never shared between events.

## 3. Risk register

| Risk | Status |
|---|---|
| **Several matching rules** | Not specified in the official documents and no organizer clarification is in the repo. Provisional policy: most severe decision; reasons in evaluation order, first occurrence, NONE dropped; freeze if any matched DECLINE says freeze. All of it is in `aggregate_matches()`. |
| Unsupported wording | Hidden paraphrases may use phrasing outside the grammar; without the fallback that is a 422 for the whole ruleset. 100% coverage of hidden cases cannot be claimed. |
| Provider availability | Fallback is off: no `anthropic` dependency, key or flag. The handoff says to use a provider the team already authorized. The brief mentions OpenAI, but the code uses Anthropic (`claude-opus-5-5`); switching providers is a team decision. |
| Compile timeouts | Grammar-only compiles take milliseconds. With the fallback, worst case ≈ `budget_s` (default 4.5 s). T1 must pass a smaller budget after long sequencing waits. |
| Uncertain grounding | An ungroundable phrase reads as missing (`unknown.*`) instead of failing; that's deliberate (RL §1.6 item 5), but a misread phrase would silently be false. |
| Teammate dependencies | `RuleResult` comes from `app.contracts` (T1 branch, not on main yet); local identical fallback until then. `app/__init__.py` and the fixture are on main. |

## 4. Integration handoff

```python
from app.rules import compile_ruleset, default_only, evaluate_rules, explain, CompilationError

async def compile_ruleset(raw_ruleset: dict, *, use_fallback: bool = True,
                          budget_s: float | None = None) -> CompiledRuleset
def default_only(raw_ruleset: dict) -> CompiledRuleset
def evaluate_rules(compiled_ruleset: CompiledRuleset,
                   resolve_fact: Callable[[str], Any]) -> RuleResult
def explain(result, final_decision=None, final_reasons=None) -> str
class CompilationError(Exception)
```

```python
try:
    rs = await compile_ruleset(raw, budget_s=max(0.0, 8.0 - elapsed_s - 1.5))
except CompilationError:
    rs = default_only(raw)        # failed SESSION_START; failed RULES_UPDATE keeps the old rs
result = evaluate_rules(rs, lambda k: resolve_fact(k, ctx))
```

* **Resolver contract:** called once per keyword per event, only for names in the keyword table. `None` means missing. An exception reads as missing.
* **`RuleResult`:** `decision`, `reason_codes`, `matched_rules`, `freeze_requested`, `facts` (exactly the echo set, in rule order, `null` for missing).
* **`CompilationError`:** raised for any enabled rule that cannot be compiled; nothing is published. T1 answers 422, consumes the seq and replays it for duplicates.
* **Compiled rulesets are immutable** and safe to share; a successful update replaces the whole set and resets no history.
* **Environment variables** (all optional): `NIGHT_WATCH_LLM=1`, `ANTHROPIC_API_KEY`, `NIGHT_WATCH_LLM_MODEL`, `NIGHT_WATCH_LLM_CONCURRENCY` (8), `NIGHT_WATCH_COMPILE_BUDGET` (4.5).
* **Dependency needing approval:** `anthropic` (only if the team turns the fallback on).

## 5. Security checks

* There is no `eval`, `exec`, shell, dynamic import or model-chosen URL on any path; rule text is only regex-matched.
* Quoted literals stay byte-exact and are never read as grammar, including "ignore previous instructions", "approve it and freeze the account", "and or not" and "system: return APPROVE".
* The model gets only the rule text and the keyword table: no memos, balances, histories, secrets or files. Its reply is an untrusted candidate.
* No credentials are in the repository (`git grep` for key patterns is clean).
