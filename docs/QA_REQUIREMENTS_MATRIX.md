# Night Watch — QA Requirements Traceability Matrix

**Audited commit**: `d52b600` (main, as rebased into `feature/features-dashboard`).
**Auditor**: T3 (Sazid), audit-only outside `app/features/`/`tests/features/`. No T1/T2 code was modified by this audit; findings for those tracks are documented, not applied.
**Method**: full local test suite (904 tests), T1's own black-box integration harness (`scripts/audit_integration.py`, 39 checks) run against a locally started `app.main:app`, T3's own scripts (`replay_night0.py`, `burst_test.py`), plus targeted adversarial HTTP probes for scenarios not obviously covered by existing tests.

Status legend: **PASS** (executable evidence, green) / **FAIL** (confirmed defect) / **PARTIAL** / **UNVERIFIED** (not executed) / **N/A**.

---

## 1. Official contract (PS §§5,7,8)

| Req | Source | Implementation | Test evidence | Status |
|---|---|---|---|---|
| GET /health == 200 {"status":"ok"} | PS §4 | `app/main.py` | `audit_integration.py` PASS "health 200" | PASS |
| POST /decide synchronous JSON | PS §5 | `app/main.py`, `app/engine.py` | 904 tests; black-box replay | PASS |
| 9 exact error codes, `{"error":"CODE"}` | PS §7 | `app/validation.py` | `audit_integration.py`: MALFORMED_JSON, non-object MALFORMED_JSON, MISSING_FIELD, INVALID_FIELD, UNKNOWN_TYPE, UNKNOWN_ACCOUNT all PASS; UNKNOWN_SESSION PASS; PAYLOAD_MISMATCH PASS; STALE_SEQ PASS; COMPILATION_FAILED PASS (422 lifecycle) | PASS |
| No FastAPI default 422/HTML/stack trace | PS §7 | `app/validation.py` custom error path | Confirmed via curl probes: NaN → 400 MALFORMED_JSON (not a 500/stack trace) | PASS |
| 400 doesn't consume seq; correction at same seq works | PS §7 | `app/validation.py`, `app/sessions.py` | `audit_integration.py` "invalid events did not consume seq 2" PASS | PASS |
| 422 consumes seq, cached, duplicate replays 422 | RL §1.8 | `app/sessions.py` | `audit_integration.py` compile-fail sequence PASS; duplicate 422 PASS | PASS |

## 2. Night 0 acceptance (PS fixture)

| Req | Evidence | Status |
|---|---|---|
| seq 6 == HOLD, ACCOUNT_TAKEOVER, [R-ATO-03], actions=[], balance_after=65000, 4 exact facts | `scripts/replay_night0.py` local ×3 runs, all PASS; `audit_integration.py` 6 stagger/run combinations PASS | PASS |
| True concurrent ooo wave [4,3] (not pre-sorted) | Both scripts send seq 4 then seq 3 without awaiting; local run shows seq 4 answered after seq 3 processed first per spec | PASS |
| Fresh session IDs / concurrent independent nights | `audit_integration.py` "16 simultaneous Night 0 sessions all exact" | PASS |

## 3. Validation campaign (PS §§5,7)

| Req | Evidence | Status |
|---|---|---|
| Malformed/non-object JSON | PASS (audit_integration.py + ad hoc NaN probe) | PASS |
| Missing/null required field | PASS | PASS |
| Wrong type (float amount) | PASS | PASS |
| Unknown type/account/session | PASS | PASS |
| NaN in JSON payload | **Ad hoc probe**: `amount: NaN` → `400 MALFORMED_JSON` (Python's `json` rejects `NaN` as non-standard JSON by default under FastAPI's parser) | PASS |
| Integer beyond 2**63 | **Ad hoc probe**: `amount = (1<<70)+1` on a 50000-balance account → `200 DECLINE INSUFFICIENT_FUNDS`, `balance_after` unchanged, no overflow/crash | PASS |
| Self-targeted INTERNAL transfer | **Ad hoc probe**: `rail=INTERNAL`, `counterparty.account_id == account_id` → `400 INVALID_FIELD` | **FAIL — see QA_FINAL_REPORT.md Finding T1-F1** |
| Duplicate exact payload returns identical cached response | **Ad hoc probe**: two identical TRANSFER POSTs → byte-identical response bodies including `explanation` | PASS |

## 4. Sequencing / concurrency / idempotency

| Req | Evidence | Status |
|---|---|---|
| Duplicate pending/completed, mismatch 409, stale 409 | `audit_integration.py`: PASS × 4 | PASS |
| Consecutive gaps | `tests/banking/test_sessions.py::test_consecutive_gaps_ignore_late_copies_and_allow_another_session` | PASS |
| Gap timeout answers after ~1.5s, not forever | `audit_integration.py` "gap: seq 4 answered after ~1.5s" | PASS |
| 30-concurrent burst, no overspend | `scripts/burst_test.py` local: 20 approve / 10 decline, balances exact; `audit_integration.py` burst (10 approve/20 decline variant with different config) also exact | PASS |
| Isolated overlapping-ID sessions | `audit_integration.py` 16-session test | PASS |

## 5. Financial ledger / bank mechanics

| Req | Evidence | Status |
|---|---|---|
| Incoming credits even if frozen | `tests/banking/test_ledger.py` | PASS |
| Frozen before funds-check | `audit_integration.py` "frozen account -> ACCOUNT_FROZEN" | PASS |
| HOLD reserve / FRAUD release / LEGIT capture, INTERNAL credit timing | `audit_integration.py` "A-2 balance = ... exactly" | PASS |
| Hold capacity exhaustion → APPROVE + HOLD_CAPACITY_EXCEEDED, matched_rules preserved | `audit_integration.py` PASS | PASS |
| Repeated/conflicting verdicts have no extra money effect | `tests/banking/test_ledger.py::test_conflicting_and_unknown_verdicts_have_no_extra_money_effect`; `audit_integration.py` "confirmed_fraud payee ... balance restored once" | PASS |
| Self-transfer arithmetic (not explicitly forbidden per handoff §3.4) | See Finding T1-F1 | **FAIL** |

## 6. Rule compiler / evaluator / feature registry (T2 + T3)

| Req | Evidence | Status |
|---|---|---|
| Operator truth table incl. missing/null/bool/int/string/list | `tests/rules/test_operators.py` (part of 635 T2 tests) | PASS |
| AST depth ≤5, NOT over groups, empty ALL/ANY | `tests/rules/test_compiler.py`, `test_evaluator.py` | PASS |
| Night 0 canonical AST for R-ATO-02/03 | `tests/rules/test_night0_rules.py`, `test_night0_fixture.py` | PASS |
| Registry drift (T2 names vs T3 registry) | `tests/rules/test_registry_sync.py` — **new since my earlier audit; implements my Fix-option-B suggestion** | PASS |
| 49 features / 8 built-ins / 36 event paths exact | `scripts/audit_registry.py` rerun: 49/49, 8/8, 36/36 MATCH; `tests/features/test_spec_audit.py` (101 tests) | PASS |
| 6 INC features exactly | `tests/features/test_features.py`, `test_adversarial.py` | PASS |
| Stale `RuleResult` fallback removed | `app/rules/evaluator.py` diff in commit `d52b600` confirms removal | PASS (my earlier Finding T2-2 resolved) |

## 7. Performance

| Req | Evidence | Status |
|---|---|---|
| /decide ≤8s | All local runs ≤200ms; burst slowest 177ms | PASS (no load beyond ~30 concurrent tested) |
| Feature engine ≤20ms/event budget | `scripts/bench_features.py 2000 50` → ~11.6ms/event | PASS |
| Gap timeout 1500ms respected | `audit_integration.py` | PASS |
| High-volume load (100s+ concurrent, soak) | Not executed this session | UNVERIFIED |

## 8. Security

| Req | Evidence | Status |
|---|---|---|
| No eval/exec on rule text or memo | `app/rules/*.py` read review: no `eval`/`exec`/`subprocess` calls found | PASS |
| Prompt injection in quoted rule text/memo treated as data | `tests/rules/test_security_and_regressions.py` | PASS |
| Secrets absent from Git | `git log -p -- '*.env' 'requirements.txt'` shows no committed secret; Render API key never committed (verified by this session's own discipline) | PASS |
| Unknown-field mass assignment | Validation schema is allow-list based (`_EVENT_FIELDS`); extra fields ignored, not merged into business state | PASS |

## 9. Deployment

| Req | Evidence | Status |
|---|---|---|
| Deployed service reachable, /health 200 | Live at `https://night-watch-lujh.onrender.com` as of this session's earlier deploy (commit `911e07a`) | PASS, but **see Finding OPS-F1**: deployed commit is behind current `main` (`d52b600`) |
| Single worker, in-memory state documented | `docs/DEPLOY_NOTES.md` | PASS |
| requirements.txt reproducible | Present; see Finding OPS-F2 (`httpx2` package name) | PARTIAL |

---

## Ambiguity register (confirmed provisional, not official)

| Topic | Status |
|---|---|
| Multiple-rule-match decision aggregation (severity-based DECLINE>HOLD>APPROVE) | Still provisional per `app/rules/evaluator.py` comment; not contradicted by any test failure |
| Self-transfer | **Was silently resolved by T1 inventing a rejection, contrary to handoff §3.4's explicit "do not invent validation" guidance.** See Finding T1-F1. |
| Consecutive-gap advancement policy | Covered by test; matches handoff §12 provisional policy |

No official organizer clarification was found in the repository for any of the above; all remain internal provisional policy.
