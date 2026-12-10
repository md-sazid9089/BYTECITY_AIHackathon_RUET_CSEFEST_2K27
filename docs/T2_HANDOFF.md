# Night Watch — T2 (Rule Intelligence) handoff

**Owner:** Samprity Haque (T2 — rule compiling and rule checking)
**Branch:** `feature/rule-intelligence`, fully merged into `main` (PR #2 and PR #5)
**Written:** 2026-12-10, against `main` at `6378311`
**Detailed status report:** [`docs/RULES_STATUS.md`](RULES_STATUS.md)

---

## 1. In plain English

The bank's risk desk writes its fraud rules in ordinary English, for example *"If the customer's SIM was swapped 60 minutes ago or less and it's a transfer to a payee they have never paid before, decline it as an account takeover."* My part of Night Watch does two jobs:

1. **Reading the rules.** When a night starts or the rules change, it turns each English rule into an exact, machine-checkable rule. A built-in rule reader handles the desk's standard wording in milliseconds. For unusual wording it can optionally ask an AI model (OpenAI), and every AI answer is checked against the original text before it is trusted. If any rule cannot be read safely, the whole update is refused (a 422 error) rather than installing a wrong rule.
2. **Checking each payment.** For every payment it runs the rules in the right order and reports the decision (approve, hold or decline), the reasons, which rules matched, whether to freeze the account, and the facts it looked at. This step never uses AI and takes well under a millisecond.

It does **not** move money, freeze accounts or build HTTP replies; Tayeb's banking engine (T1) does that with the result. The facts about past activity come from Sazid's feature engine (T3).

## 2. What I delivered, in order

| Stage | What happened |
|---|---|
| 1. First build | Rule format, the 10 comparison checks, the full keyword table (36 event fields, 8 built-ins, 49 history features), the English rule reader, the rule checker, an optional AI helper (off by default), tests and a status report. 25 commits. |
| 2. Hardening | Tested every one of the 93 official keywords in English (found and fixed 3 misreadings), stopped the reader from silently dropping part of a condition, added 2,000 random-rule checks against a separate answer key, gave the AI helper time limits, one retry, a cap on parallel calls and a strict answer check, and tested Night 0 straight from the official file. Merged in PR #2. |
| 3. OpenAI and live testing | Added OpenAI as a provider, tested it live with `gpt-4.1-mini` on 38 new rules over six runs, and fixed every problem found: 3 rule-reader bugs (including one that dropped a whole clause) and 10 kinds of wrong AI answer that used to slip through. Merged in PR #5. |

All 53 commits are authored by Samprity Haque. Only T2 files were changed: `app/rules/`, `tests/rules/`, `docs/RULES_STATUS.md` and this file.

## 3. Results

| Check | Result |
|---|---|
| Rule tests on `main` | `pytest tests/rules -q` → **654 passed** |
| Whole suite on `main` except banking | **810 passed** (`tests/banking` needs `fastapi` installed) |
| Night 0, seq 6 | HOLD / `ACCOUNT_TAKEOVER` / `R-ATO-03`, facts exactly `{f.mins_since_sim_swap: 15, counterparty.is_new: true, f.out_count_10m: 0, f.failed_logins_45m: 2}`, both from the fixture and through T3's real resolver |
| All 93 keywords in English | 186 of 186 (two word orders each) |
| Live AI, final runs | rule reader + AI: 37/38 right, **0 wrong rules installed** (the 1 miss safely refuses); AI alone: 32/38 right, every wrong answer caught |
| Speed | rule check 0.03 ms; 50 rules read in about 35 ms; AI call about 1.4 s; 24-rule update with 6 AI calls finished 6.1–6.8 s end to end after a 3.5 s wait |
| AI during payment checks | 0 calls (tested with the AI client disabled) |
| Cost | about $0.0005 per AI-read rule (assumed gpt-4.1-mini list prices) |

## 4. How the rest of the system uses it

```python
from app.rules import compile_ruleset, default_only, evaluate_rules, explain, CompilationError

# SESSION_START / RULES_UPDATE
try:
    rs = await compile_ruleset(raw_rules, budget_s=seconds_left - 0.5)
except CompilationError:
    rs = default_only(raw_rules)   # failed start; a failed update keeps the old ruleset instead

# each money event that reaches the rules
result = evaluate_rules(rs, lambda name: resolve_fact(name, ctx))
# result.decision, .reason_codes, .matched_rules, .freeze_requested, .facts
```

* `result.facts` is already the exact set the grader expects; T1 must not filter it.
* Compiled rulesets are read-only and safe to share; compiling is all or nothing.
* `RuleResult` comes from `app/contracts.py`.

## 5. Settings for deployment

The AI helper is off unless all of the first four are set. Without it, the built-in reader still handles the desk's standard wording.

| Variable | Value |
|---|---|
| `NIGHT_WATCH_LLM` | `1` |
| `NIGHT_WATCH_LLM_PROVIDER` | `openai` |
| `OPENAI_API_KEY` | the team key, from the host's secret store, never committed |
| `NIGHT_WATCH_LLM_MODEL` | `gpt-4.1-mini` |
| `NIGHT_WATCH_COMPILE_BUDGET` | optional, default `4.5` seconds |
| `NIGHT_WATCH_LLM_CONCURRENCY` | optional, default `8` |

The `openai` Python package (tested with 3.66.0) must be installed for the AI helper to run.

## 6. Open items

| # | Owner | Item |
|---|---|---|
| 1 | Lead | Add `openai` to `requirements.txt` / `pyproject.toml` if the AI helper will be used in deployment. |
| 2 | Lead | Add `.env` to `.gitignore`. It is not ignored today; my checkout ignores it only locally. |
| 3 | T1 | `app/engine.py` calls `compile_ruleset(rules)` inside `asyncio.timeout_at(deadline - 0.05)` without `budget_s`. Passing `budget_s` (time left minus a margin) lets the compiler stop the AI cleanly and keep the safe result, instead of the whole compile being cut off. |
| 4 | T2 (me) | `INTEGRATION_ISSUES.md` T2-1: build T2's keyword sets from T3's registry instead of keeping a copy (they match today; a test checks it). |
| 5 | T2 (me) | `INTEGRATION_ISSUES.md` T2-2: remove the now-unused local `RuleResult` fallback in `evaluator.py`. |
| 6 | Team | How several matching rules combine is not stated in the official documents. Current policy (strictest decision wins) lives in one function, `aggregate_matches()`, so it is easy to change if the organizers clarify. |
| 7 | Team | The AI is still wrong about 1 time in 6 on hard wording, and its mistakes vary. The answer check caught every one in testing, but it is a set of evidence rules, not a proof. |
| 8 | Team | About 16–20 rules needing the AI fit in one 4-second update; raise `NIGHT_WATCH_LLM_CONCURRENCY` if the account's rate limit allows. |

## 7. Where things are

| Path | What it is |
|---|---|
| `app/rules/grammar.py` | the English rule reader |
| `app/rules/compiler.py` | compiling a whole ruleset: order, time limits, AI fallback, cache |
| `app/rules/evaluator.py` | checking a payment against the rules |
| `app/rules/operators.py` | the 10 comparison checks |
| `app/rules/semantics.py` | the keyword table and allowed values |
| `app/rules/ast.py` | the rule format |
| `app/rules/llm_fallback.py` | the optional AI helper and its answer check |
| `tests/rules/` | all rule tests; `live_openai.py` is the paid live AI test (not run by pytest); `bench_rules.py` is the speed test |
