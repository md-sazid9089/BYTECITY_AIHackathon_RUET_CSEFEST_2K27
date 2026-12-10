# Night Watch — QA Final Report

**Audited commit**: `d52b600` (branch `main`, rebased into `feature/features-dashboard`).
**Scope of this audit**: full product (T1 banking/HTTP/ledger, T2 compiler/evaluator, T3 features). **Scope of applied fixes**: T3 code only (`app/features/`, `tests/features/`), per standing session rule. All T1/T2 findings below are documented for their owners, not patched by this audit.
**Method**: 904-test local suite, T1's own `scripts/audit_integration.py` (39 black-box HTTP checks) run against a locally started `uvicorn app.main:app`, T3's `replay_night0.py` / `burst_test.py`, and targeted adversarial probes (NaN, >2⁶³ ints, self-transfer, exact-duplicate idempotency) not obviously covered by name in the existing suites.

---

## Results summary

| Area | Executed | Passed | Failed |
|---|---|---|---|
| `tests/features` | 156 | 156 | 0 |
| `tests/rules` (excl. live-network) | 635 | 635 | 0 |
| `tests/banking` | 113 | 113 | 0 |
| **Local pytest total** | **904** | **904** | **0** |
| `audit_integration.py` (black-box HTTP) | 39 | 39 | 0 |
| T3 ad hoc adversarial probes | 5 | 4 | 1 |

Full per-requirement mapping: `docs/QA_REQUIREMENTS_MATRIX.md`.

## Defects found

### Finding T1-F1 — self-targeted INTERNAL transfer invents a rejection (MEDIUM, owner: T1)

- **Where**: `app/validation.py:216-219`
  ```python
  if event["type"] == "TRANSFER" and event["rail"] == "INTERNAL":
      target = event["counterparty"]["account_id"]
      if target == source:
          raise InvalidRequest("INVALID_FIELD")
  ```
- **Repro**: `SESSION_START` with account `A-SELF` balance 50000, then `TRANSFER` with `rail=INTERNAL`, `account_id="A-SELF"`, `counterparty.account_id="A-SELF"` → **`400 INVALID_FIELD`**.
- **Why it's a defect**: `NIGHT_WATCH_PARALLEL_ENGINEERING_HANDOFF.md` §3.4, co-authored by T1, states explicitly: *"For a self-target transfer, documents do not explicitly forbid it; do not invent validation, let debit/credit arithmetic apply if otherwise valid (clarify if necessary)."* Neither PS nor RL forbids a self-transfer. This check was added without a clarification request and silently rejects a plausible legitimate grader case (e.g. an internal "move funds between my own sub-ledger" test), costing the whole event's score plus any later events whose facts depend on this one having been processed as a money event (history exclusion of the invalid attempt).
- **Suggested fix** (ready to paste, T1 applies): delete the three-line `if target == source` block; keep only the existing `if target not in accounts: raise InvalidRequest("UNKNOWN_ACCOUNT")` check below it. A self-transfer would then debit and credit the same account in sequence — net balance unchanged, two ledger lines or one net-zero line depending on how `apply` is structured; add a unit test asserting `balance_after` is unchanged and no double-counting occurs.
- **Severity**: MEDIUM — plausible hidden-test exposure, not a crash/outage/contract violation.

### Finding OPS-F1 — deployed Render service is behind `main` (LOW, owner: lead/DevOps)

- **What**: the live service at `https://night-watch-lujh.onrender.com` was deployed from commit `911e07a`. `main` has since advanced to `d52b600` (T1's integration-audit fixes). Auto-deploy was left ON, so Render *should* have redeployed automatically on push — this was not reconfirmed in this audit because it requires the Render API key, which was not resupplied this session and is never stored.
- **Action needed**: before freeze, re-verify the live deploy's commit hash matches `main`'s HEAD, either via the Render dashboard or by re-supplying the API key for a one-off check.
- **Severity**: LOW procedurally, but becomes CRITICAL if unverified at freeze time (wrong artifact submitted).

### Finding OPS-F2 — `httpx2` pin drift (LOW, owner: whoever owns requirements.txt)

- **What**: `requirements.txt` pins `httpx2==2.18.1`; the environment this audit ran in has `httpx2==2.16.0` installed (a transitive dependency of `openai`, used by T1's own `tests/banking/*` for `ASGITransport`/`AsyncClient`). Tests passed anyway because the two versions are API-compatible for the methods used, but a clean `pip install -r requirements.txt` on a fresh machine would install `2.18.1`, which was not what was actually tested here.
- **Action needed**: re-pin to the version actually verified (`2.16.0`) or explicitly test against `2.18.1` before relying on the pin.
- **Severity**: LOW — reproducibility risk, not a functional defect.

## Everything else: no new defects found

Extensive existing coverage (904 tests + 39 black-box checks) already exercises: Night 0 full replay with true concurrent `[4,3]` wave at 3 stagger values, 16 simultaneous isolated sessions, duplicate/mismatch/stale-seq handling, 30-concurrent burst with exact balance sequencing, hold-capacity exhaustion with `matched_rules` preservation, freeze propagation, FRAUD/LEGIT verdict settlement (including conflicting/repeated verdicts — no extra money effect), consecutive gap timers, all 9 official error codes with `{"error":"CODE"}` bodies and no FastAPI-default leakage, the full 49/8/36 feature registry audited against the PDF, the registry-drift test between T2's semantics and T3's registry (confirms my earlier Finding T2-1 is resolved), and the dead `RuleResult` fallback removal (confirms my earlier Finding T2-2 is resolved).

Ad hoc probes this session additionally confirmed: `NaN` in a raw JSON body is correctly rejected as `MALFORMED_JSON` (not a 500), integers beyond `2**63` are handled correctly via Python's arbitrary precision with no overflow (correctly declined for insufficient funds), and exact-duplicate TRANSFER requests return byte-identical cached responses including `explanation`.

## Unverified (not executed this session)

- Sustained load/soak beyond ~30 concurrent requests.
- Mutation-testing adequacy pass (P2, time-boxed out).
- Live LLM-fallback compiler path (`tests/rules/test_llm_openai.py`, `live_openai.py` were excluded — require network/API key).
- Frontend (none exists in this repo; N/A).

## Fixes applied by this audit

None in T1/T2 code (out of scope by session rule). T3 code required no changes — 156/156 tests already green, registry still 49/8/36 against the PDF.

---

## FINAL GO / NO-GO

**CONDITIONAL GO.**

- All mandatory P0 contract, Night 0, ledger, concurrency, and feature-registry gates PASS with executable evidence (904 local tests + 39 black-box HTTP checks, zero failures).
- One MEDIUM defect (T1-F1, self-transfer) is a real but narrow hidden-test exposure — fix is a 3-line deletion, ready to paste, not yet applied (outside my authorized scope this session).
- Two LOW operational items (OPS-F1 deploy-commit staleness, OPS-F2 dependency pin drift) need a 5-minute reconfirmation before freeze, not a code change.
- No critical/high defects, no unexpected 5xx, no reference-oracle mismatches, no unresolved P0 item.

**Next action**: T1 applies the `validation.py` fix for T1-F1 and reruns `tests/banking` + `audit_integration.py`; lead reconfirms the live Render deploy matches `main`'s HEAD before 22:00 BDT freeze. Evidence paths: `docs/QA_REQUIREMENTS_MATRIX.md`, this file, `scripts/audit_integration.py` output above.
