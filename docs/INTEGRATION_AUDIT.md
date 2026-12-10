# Night Watch Integration Audit

Audited tree: `origin/main` @ 911e07a, in detached worktree `C:\Users\moham\nw-audit`.
The primary checkout (`main` @ 9fa5948) is 68 commits stale and holds no sources, so it was left untouched.
Specs used: Problem Statement PDF, Rule Language PDF, `Night_Watch_Night_0.json` (root and docs copies are identical).

## Component connectivity matrix

| From -> To | Contract checked | Result |
|---|---|---|
| HTTP `/decide` -> validation | `parse_request`, `validate_event`; 400s do not consume seq | PASS |
| validation -> session sequencer | `Sessions.submit`, per-session `_drain` worker, dedupe, 409 STALE_SEQ / PAYLOAD_MISMATCH, gap skip ~1.5s | PASS |
| sequencer -> engine | `engine.process_event` under `asyncio.timeout_at` | PASS |
| engine -> compiler | `await compile_ruleset` (async, LLM fallback is async and off by default); `CompilationError`/timeout -> 422; failed START leaves default-only ruleset, failed RULES_UPDATE keeps previous ruleset | PASS |
| engine -> fact resolver | `FactContext(event, tuple(history), pre-event balance, per-session fraud payees)` -> `resolve_fact(kw, ctx)` memoised per event | PASS |
| resolver -> evaluator -> `RuleResult` | `RuleResult` is imported from `app.contracts` only (dead local fallback removed) | PASS (fixed) |
| evaluator -> ledger | decision/freeze -> capacity override -> freeze -> apply; `event.*` keys stripped from facts | PASS |
| ledger -> history/response cache | history appended in seq order after outcome; duplicates return the stored response | PASS |
| keyword registry (T3) <-> T2 grounding tables | 49 features / 8 built-ins / 36 event paths equal (`scripts/audit_registry.py`, new test) | PASS (drift test added) |
| frontend -> backend | no frontend exists in the repository | N/A |

## Confirmed defects and fixes

1. **Test dependency missing from `requirements.txt`**: `tests/banking` import `httpx2`, which only `pyproject.toml` listed, so a fresh `pip install -r requirements.txt` could not collect the tests. Fix: `requirements.txt` now pins `httpx2==2.18.1`.
2. **Dead duplicate `RuleResult` in `app/rules/evaluator.py`**: a try/except fallback dataclass could silently diverge from `app.contracts.RuleResult`. Fix: removed; the evaluator imports the contract directly.
3. **Duplicated keyword tables with no drift guard** (`app/rules/semantics.py` vs `app/features/registry.py`). They are equal today. Fix: `tests/rules/test_registry_sync.py` fails if they diverge.

No logic defects were found in the pipeline, state boundaries, or the spec's graded Night 0 fields.

## Commands executed and results

| Command | Result |
|---|---|
| `git worktree add --detach C:\Users\moham\nw-audit origin/main` | OK |
| `pip install -r requirements.txt` then `pytest tests -q --ignore=tests/rules/bench_rules.py` (before fixes) | collection failed on `httpx2`; after installing it: 903 passed, 1 skipped |
| `uvicorn app.main:app --port 8123 --workers 1`, `GET /health` | 200 `{"status":"ok"}` |
| `python scripts/audit_integration.py http://127.0.0.1:8123` (before and after fixes) | 39 passed, 0 failed |
| `python scripts/replay_night0.py http://127.0.0.1:8123 Night_Watch_Night_0.json --health --runs 3` | all 3 runs PASSED |
| `python scripts/burst_test.py http://127.0.0.1:8123` | PASS (30 concurrent, slowest 121 ms) |
| `python scripts/audit_registry.py` | OK 49/49, 8/8, 36/36 |
| `pytest tests -q --ignore=tests/rules/bench_rules.py` (after fixes) | 904 passed, 1 skipped |

The harness `scripts/audit_integration.py` covers:
- Night 0 over real HTTP with the concurrent out-of-order wave [4,3] at 0, 30 and 100 ms staggers, 2 runs each, fresh session ids.
- 16 simultaneous independent Night 0 sessions, each exact.
- Duplicates, PAYLOAD_MISMATCH, STALE_SEQ and UNKNOWN_SESSION.
- A FRAUD verdict followed by a later transfer, and a LEGIT verdict.
- A 30-way burst: exactly 10 approvals, balances descending in seq order.
- Hold capacity, freeze and ACCOUNT_FROZEN.
- Failed SESSION_START applying the default and returning the same 422 for a duplicate.
- Gap timeout followed by a late seq getting 409.
- Each validation error code, and that invalid events do not consume the seq.

## Unresolved blockers / notes

- `pyproject.toml` pins (fastapi 0.166.0, uvicorn 0.56.0, pytest 9.2.0) differ from `requirements.txt` pins (0.121.2, 0.38.0, 9.1.1). Tests pass with the `requirements.txt` set; the deploy pins were left unchanged.
- Aggregation of several matching rules (most severe decision wins, reasons in evaluation order) is a provisional policy in `evaluator.aggregate_matches`. The PDFs are silent on it; Night 0 does not exercise it.
- The LLM fallback is untested live (`NIGHT_WATCH_LLM` off, no keys); `openai`/`anthropic` are not in `requirements.txt`.
- No frontend is present, so that boundary could not be verified.
- Changes are uncommitted in the worktree.

## Final verdicts

| Boundary | Verdict |
|---|---|
| HTTP + validation | PASS |
| Session sequencer / ordering / gaps | PASS |
| Ledger prechecks, capacity, freeze, mutation | PASS |
| Compiler async + CompilationError handling | PASS |
| Fact resolver / `FactContext` / `RuleResult` | PASS |
| Keyword registry and AST fact names | PASS |
| History / state boundaries, session isolation, duplicates | PASS |
| Night 0 replay incl. concurrent [4,3] wave | PASS |
| Simultaneous sessions | PASS |
| Dependencies / build | PASS (after fix) |
| Frontend | N/A (absent) |
