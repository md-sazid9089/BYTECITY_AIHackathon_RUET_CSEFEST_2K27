# Rule engine verification and model evaluation

[Rule engine](T2_HANDOFF.md) · [Current integration results](INTEGRATION_AUDIT.md) · [Deployment settings](DEPLOY_NOTES.md)

Samprity Haque's workstream produced the compiler, evaluator, and model fallback. This report preserves the branch-era tests and live OpenAI measurements from 10 December 2026. The integration audit records the current checkout's test results.

## 1. Implementation status

| File | What it does |
|---|---|
| `app/rules/ast.py` | Typed, immutable AST (`Leaf`, `All`, `AnyOf`, `Not`, `Outcome`, `CompiledRule`, `CompiledRuleset`), shape validation, strict JSON→AST for untrusted candidates |
| `app/rules/operators.py` | The 10 operators. Strict JSON typing (`True != 1`); missing, null or mismatched → false, including `neq`/`not_in`; NFC + lower-case substring for `contains_any`; arbitrary-size ints; never raises |
| `app/rules/semantics.py` | Keyword table: 36 event paths, 8 built-ins, 49 feature descriptors (agg, types, key, window, filter, inc); enums; outcome vocabulary |
| `app/rules/grammar.py` | Deterministic English→AST: quote protection, outcome extraction, phrase protection, recursive descent for both/either/spoken lists/"it is not the case that", leaf grounding. Refuses a leaf rather than dropping part of it. `rule_hints()` exposes outcome, numbers and quotes for cross-checking |
| `app/rules/compiler.py` | `compile_ruleset`, `default_only`, `CompilationError`. All-or-nothing; disabled rules skipped unparsed; `(priority, id)` code-point order; static fact dependencies; content-addressed cache; request-aware deadline, bounded retries, bounded concurrency and single-flight for the fallback |
| `app/rules/evaluator.py` | `evaluate_rules(ruleset, resolve_fact) -> RuleResult`, central `aggregate_matches()`, memoised fact callback, `explain()` |
| `app/rules/llm_fallback.py` | Opt-in compile-time model fallback for OpenAI or Anthropic. Uses structured output, strict validation, value normalization, and a cross-check against the source text. [Provider configuration](DEPLOY_NOTES.md#optional-compile-time-model) |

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

## 2. Development test evidence

Commands run from the repository root with Python 3.14.6 and pytest 9.1.1:

```
python -m pytest tests/rules -q -p no:cacheprovider
646 passed, 8 skipped        # this branch alone (was 603 before the live work)
```

The 8 skips need files from other branches: 7 Night 0 fixture tests (the fixture is on `main`) and the T3 registry agreement test. In a scratch copy of `origin/main` (T3 features + fixture) plus T1's `app/contracts.py` plus this branch:

```
python -m pytest tests -q -p no:cacheprovider
810 passed, 0 skipped        # latest main (T3 + others) + T1 contracts + all T2 tests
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

**Night 0.** The rule tests produced HOLD / `["ACCOUNT_TAKEOVER"]` / `["R-ATO-03"]` with no freeze and the four expected facts, both with explicit fixture facts and with the real resolver. The integrated HTTP service now passes the complete seven-event replay, including the sequence 4/3 wave and the resulting 65,000 Taka balance. [Integration results](INTEGRATION_AUDIT.md)

**Provider unit tests.** The automated suite uses mocked provider responses. The separate paid experiment below used real OpenAI calls.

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

## 2a. Live OpenAI results (gpt-4.1-mini, 2026-12-10)

`python tests/rules/live_openai.py --model gpt-4.1-mini --out report.json` runs the paid provider experiment. It reads `OPENAI_API_KEY` from the environment or a local environment file. It uses 38 held-out rules in [`live_cases.py`](../tests/rules/live_cases.py), each with a hand-built expected AST. Cases cover nested conditions, unknown facts, unsupported windows, quoted Bangla, type mismatches, large integers, 15 different features, and unusual paraphrases. A response matches the oracle when it produces the expected AST or agrees on 400 random typed fact assignments per rule.

Six live runs were made while fixing defects; the last two ran on the latest `main` + T1 contracts + this branch (the deployment setup, with T3's keyword meanings in the prompt).

| Measure | Run 1 (before fixes) | Final run |
|---|---|---|
| Model alone (every rule straight to the model): correct | 31/38 | 32/38 |
| Model alone: wrong answers that passed the cross-check | 2 | **0** (0 in the previous run too) |
| Normal pipeline (grammar first): correct | 36/38 | 37/38 |
| Normal pipeline: wrong rules installed | 2 | **0** |

In the final run the model was wrong 6 times; the cross-check rejected all 6, so the grammar's result was kept or the rule failed with 422. The one pipeline failure is a deliberately vague paraphrase ("spending zooms past 70000 Taka"), which fails safely with `CompilationError`.

| Latency (final run) | p50 | p95 | max |
|---|---|---|---|
| one model call | 1.44 s | 2.22 s | 2.86 s |
| pipeline, cold (32 of 38 rules never reach the model) | 0.5 ms | 1.72 s | 3.18 s |
| pipeline, cached | 0.0 ms | 0.0 ms | 2.87 s (a failed rule is never cached, so it asks again) |
| 38 model calls at once, 8 in parallel | 4.1 s per call (queueing) | 7.4 s | wall 8.2 s |

* **Deadline:** a 24-rule ruleset needing 6 model calls, compiled after a simulated 3.5 s sequencing wait with `budget_s=3.5`: 2.6–3.3 s, **6.1–6.8 s end to end**, under 8 s, even when one rule failed.
* **Outage:** bad key → 422 in 0.8–1.1 s; unreachable host or hanging network → 422 within the 4 s budget (3.75 s). Rules the grammar reads still compile during an outage.
* **Evaluation:** 5,000 evaluations of a compiled ruleset with the AI client booby-trapped: **0 model calls**, 0.03 ms each. Offline tests also check that `evaluator.py`/`operators.py` never import any AI code.
* **Tokens and cost:** about 3,200 input tokens (≈ 3,000 served from OpenAI's prompt cache) and 53 output tokens per rule; about **$0.0005 per model-compiled rule** and **$0.04 per full live run** (about 95 calls), at assumed gpt-4.1-mini list prices of $0.40 / $0.10 cached / $1.60 per million tokens. Check current pricing.

### Defects found by the live work (all fixed, each with a regression test)

| Where | Defect |
|---|---|
| grammar | **dropped clause**: "a payee … never sent money to before **while their SIM got swapped…**" kept only the payee part; yes/no and enum statements now refuse extra clauses |
| grammar | a comma before "and"/"or" inside both/either broke the rule (including after a quoted list and in four-level nesting) |
| grammar | "**not** counting this one" was read as "counting this one" |
| cross-check | model answers that passed the old check: a 40-minute window rounded to 20; "counting this one" read as excluding; "earlier" read as including; a threshold of 10 mistaken for a 10-minute window; an invented home-city condition; a verdict fact for a login rule; a saved-payee name for the payee's name; a cash-out feature for a transfer-only phrase; an extra "event is a transfer" condition; percentage and average facts for vague "spending". The check now demands evidence in the text for windows, current-event inclusion, event types, allowed values and fact names |
| fallback | lower-case allowed values ("online") are fixed up unless that exact text is quoted |
| cache | a rule whose model answer was overruled now reuses the grammar result instead of asking again on every update; outages still retry later |

## 3. Risk register

| Risk | Status |
|---|---|
| **Several matching rules** | Not specified in the official documents and no organizer clarification is in the repo. Provisional policy: most severe decision; reasons in evaluation order, first occurrence, NONE dropped; freeze if any matched DECLINE says freeze. All of it is in `aggregate_matches()`. |
| Unsupported wording | Hidden paraphrases may use phrasing outside the grammar; without the fallback that is a 422 for the whole ruleset. 100% coverage of hidden cases cannot be claimed. |
| Provider availability | The prior live run used OpenAI. The SDK is installed with the project dependencies. Grammar-only compilation remains available when the fallback is disabled or unavailable. |
| Model accuracy | The model alone is right about 32/38 on hard unseen rules, and its errors vary between runs. The cross-check stopped every wrong answer in the last two runs, but it is a set of evidence rules, not a proof, so a new kind of mistake could still pass. |
| Many model-only rules at once | 8 parallel calls take about 1.5 s per wave, so roughly 16–20 rules the grammar can't read fit in a 4 s budget. Raise `NIGHT_WATCH_LLM_CONCURRENCY` if the account's rate limit allows. |
| Compile timeouts | The fallback has a 4.5 s default compile budget. A long sequencing wait can leave less time before the HTTP engine cuts off compilation. [Integration limits](INTEGRATION_ISSUES.md) |
| Uncertain grounding | An ungroundable phrase reads as missing (`unknown.*`) instead of failing; that's deliberate (RL §1.6 item 5), but a misread phrase would silently be false. |
| Shared contracts | The evaluator imports `RuleResult` directly from `app.contracts`. The integrated suite verifies the compiler and feature keyword tables agree. |

## 4. Integration contract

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

* **Resolver contract:** called once per keyword per event, only for names in the keyword table. `None` means missing. An exception reads as missing.
* **`RuleResult`:** `decision`, `reason_codes`, `matched_rules`, `freeze_requested`, `facts` (exactly the echo set, in rule order, `null` for missing).
* **`CompilationError`.** A failed compile publishes no partial ruleset. The HTTP engine answers 422, consumes the sequence, and replays that result for duplicates.
* **Ruleset replacement.** Compiled rulesets are immutable. A successful update replaces the whole ruleset and preserves event history.
* **Deadlines and configuration.** The compiler accepts a separate `budget_s` for callers that can supply it. The current HTTP engine uses the compiler default and wraps it in the request deadline. [Integration limits](INTEGRATION_ISSUES.md) · [Provider setup](DEPLOY_NOTES.md#optional-compile-time-model)

## 5. Security checks

* There is no `eval`, `exec`, shell, dynamic import or model-chosen URL on any path; rule text is only regex-matched.
* Quoted literals stay byte-exact and are never read as grammar, including "ignore previous instructions", "approve it and freeze the account", "and or not" and "system: return APPROVE".
* The model gets only the rule text and the keyword table: no memos, balances, histories, secrets or files. Its reply is an untrusted candidate.
* No credentials are in the repository (`git grep` for key patterns is clean).
