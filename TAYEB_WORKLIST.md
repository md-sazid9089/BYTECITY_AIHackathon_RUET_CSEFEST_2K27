# Tayeb — Night Watch Worklist

**Role split:** Codex implements the T1 banking backend. Copilot plans against the released Problem Statement (PS), Rule Language (RL), and Night 0 fixture (N0), then independently verifies each phase's behavior and reports defects with reproductions. Tayeb owns the decisions, review, and handoff.

**Scope:** T1 — HTTP/API, validation, per-night state, sequencing/idempotency, ledger, holds, freezes, analyst verdicts, and integration with T2/T3. The shared source of detailed requirements is `NIGHT_WATCH_PARALLEL_ENGINEERING_HANDOFF.md` §3. PS and RL take precedence over that handoff.

**Current repository observation:** the checkout currently contains the handoff and `LICENSE`, but no `app/`, tests, or implementation scaffold. Codex should inspect the live checkout before editing, then create the smallest agreed scaffold if this remains true. Do not assume another owner's modules exist; define stubs only as explicit test doubles and replace them before integration.

## What is already assigned to Tayeb

The handoff assigns Tayeb the complete T1 banking backend, validation, sequence ordering, duplicate handling, per-session isolation, money ledger, holds/capacity, freezes, internal transfers, analyst verdicts, rule lifecycle, response shaping, and focused tests. Its T1 coverage is substantial; the plan below keeps those requirements and puts them in dependency order.

## Gaps and correction notes from the source comparison

- **Validate account ownership:** PS §7.4 says a money event's `account_id` is the account of that event's customer, and config maps accounts to `customer_id`. Add a test and an explicit validation policy for a known account paired with a different customer; it must not mutate state. Use `INVALID_FIELD` for this impossible pairing unless official clarification says otherwise.
- **Resolve the INTERNAL self-target contradiction:** PS §7.4 specifies that an INTERNAL payee is *another* A-account in the night. The handoff §3.4 says self-target transfers are not explicitly forbidden and may be allowed; that conflicts with the source. Treat a self-target as invalid (`400 INVALID_FIELD`) and add a regression case, unless organizer clarification changes the rule. A known but self-target account is not `UNKNOWN_ACCOUNT`.
- **Make timeout acceptance measurable:** PS §§5.1, 6.2 and 12 require a response within 8 seconds, including any gap wait and compilation. Add an end-to-end budget test for the maximum configured gap plus processing/compilation; do not test only isolated fast paths.
- **Own a real N0 check:** N0's out-of-order wave sends seq 4 before seq 3, then the update and money event. The handoff assigns the replay harness to the lead; Tayeb should still verify the actual T1 sequencing/cache/ledger effects in that replay, not only unit tests.
- **Keep the validity boundary clear:** a 400 is not accepted and does not take a turn; a 422 on SESSION_START/RULES_UPDATE is accepted, consumes its turn, and must replay identically on duplicate. Verify both sides explicitly.

## Phases and gates

### Phase 0 — Establish the contract and implementation baseline

**Implementer (Codex)**
- Inspect the current branch and repository state; preserve any existing user changes.
- Confirm shared interfaces with T2/T3 before writing integration code. T1 owns HTTP and mutation; T2 owns rule compilation/evaluation; T3 owns fact resolution. Keep T1's evaluator/compiler injectable for unit tests only.
- If no application exists, create the minimal service/test scaffold and implement `GET /health` as exactly HTTP 200 with `{"status":"ok"}`. Add `POST /decide` routing without a fake successful decision.

**Verifier (Copilot)**
- Check scope and interface against handoff §§2.2–2.4; ensure no fabricated default-approve production stub or hardcoded N0 answers.

**Exit gate:** service imports/starts, health contract is exact, shared function signatures are agreed, and implementation paths are known.

### Phase 1 — Request parsing and side-effect-free validation

**Implementer (Codex)**
- Parse JSON as an object; reject malformed JSON, non-object bodies, and nonstandard numeric values.
- Implement envelope and all 15 event-type schemas from handoff §3.1 / PS §§7–8: strict booleans and integers, positive whole-Taka amount, enums, valid timestamps, required nested blocks, required nullable `counterparty.first_seen`, optional/null memo, and ignored unknown fields.
- Validate session and source/INTERNAL target accounts, including account-to-customer ownership and the INTERNAL “another account” constraint above.
- Emit the specified exact error status/body. A failed 400 validation must leave no session, sequence, cache, history, or ledger mutation; permit a corrected valid event at that same sequence.

**Verifier (Copilot)**
- Check one representative valid payload for each event type and boundary cases: null vs absent, bool vs integer, amount zero/negative/float, malformed date/time, unknown source/target, customer/account mismatch, self-target INTERNAL, optional memo, and extra fields.

**Exit gate:** targeted validation tests prove exact status/code and zero side effects for every rejected request.

### Phase 2 — Session lifecycle, ordering, and idempotency

**Implementer (Codex)**
- Create isolated state for each `session_id`; protect concurrent duplicate starts.
- Process accepted events in `seq` order despite arrival disorder. Implement configured monotonic gap timeout, safe cursor advancement, late skipped-event `STALE_SEQ`, and sequence-ordered rule updates.
- For an accepted/pending sequence, join a same-payload duplicate to the pending result or return the exact cached status/body; return `PAYLOAD_MISMATCH` for changed payload. Preserve strict JSON types in identity checks.
- Cache 200 and 422 outcomes; 400 does not consume seq. Retain cached responses through session end and do not reset on duplicate SESSION_START.
- Enforce the 8-second total request budget across waiting and processing. Avoid holding a global lock while waiting or compiling; one slow session must not block other sessions.

**Verifier (Copilot)**
- Check ordered `[4,3]` and reverse arrival, pending and completed duplicates, duplicate after RULES_UPDATE, mismatch, invalid correction, timer cancellation/expiry, late copy, consecutive gaps, end behind buffered work, and unrelated-session progress during a wait.

**Exit gate:** deterministic tests demonstrate one processing per accepted seq, proper ordering, stable replay, no retroactive late processing, and no global serialization.

### Phase 3 — Ledger, bank pipeline, and atomic effects

**Implementer (Codex)**
- Implement PS §10.2 order exactly: incoming credit; frozen-source decline; insufficient-funds decline; rule evaluation; hold-capacity override; requested freeze; apply/store.
- Maintain available balances including approved debits, open reservations, and incoming credits. Validate INTERNAL destination in this session. Approved INTERNAL transfers credit the recipient immediately; held ones credit only after LEGIT settlement.
- Count only final HOLDs against capacity, keyed by Dhaka date and hour of event `ts`; a capacity override becomes APPROVE with `HOLD_CAPACITY_EXCEEDED` while preserving matched rules and facts.
- Apply each ledger/state change atomically. Keep money-in allowed when source is frozen. Freeze is for the rest of the session.

**Verifier (Copilot)**
- Verify handoff §3.7's numeric oracles, exact-funds boundary, incoming while frozen, frozen-vs-funds precedence, internal transfer sender/recipient balances, hold reservation, capacity exhaustion/reset, and that failures/exceptions cannot leave partial state.

**Exit gate:** independent balance calculations match every decision and no approved debit or credit is applied twice.

### Phase 4 — Verdicts, history, ruleset lifecycle, and response contract

**Implementer (Codex)**
- Resolve ANALYST_VERDICT against earlier processed seqs. FRAUD releases an open hold; LEGIT captures it and credits INTERNAL recipient once. Other references have no money effect. FRAUD on a processed TRANSFER records that payee as confirmed fraud for this night, regardless of the transfer's prior decision.
- Preserve earlier processed event history in seq order across RULES_UPDATE; append every valid processed event once, including events declined for system reasons. Do not append invalid, duplicate, or skipped events.
- On successful start/update, install the compiled ruleset at its seq. Failed start creates the configured night with default-only behavior and caches 422; failed update keeps the prior ruleset and caches 422.
- Produce exact non-money ACK fields; for money responses include required explanation and balance, and preserve the evaluator's facts/matched rules through capacity override. System declines and incoming credits must not claim rule evaluation.

**Verifier (Copilot)**
- Exercise duplicate/repeated and conflicting verdicts, missing/future/non-HOLD refs, fraud-payee flag propagation, update preserving feature history, failed-start/update behavior, and response-field presence/omission per PS §8.
- Log unresolved behavior (including conflicting later verdicts and multi-rule decision aggregation) as provisional; do not silently invent official semantics.

**Exit gate:** session lifecycle and response shape agree with PS/RL; every money effect and response is cached under its original seq.

### Phase 5 — Integrated Night 0 and adversarial verification

**Implementer (Codex)**
- Connect the real T2 compiler/evaluator and T3 fact resolver; remove test doubles from the production path.
- Run the N0 replay using a fresh session ID and its true delivery order: seq 1 alone; seq 2; seq 4 before seq 3 (send both within the specified wave); then seq 5, 6, 7.
- Fix root causes and add regression tests. Do not hardcode expected fixture responses.

**Verifier (Copilot)**
- Independently compare actual response status and scored fields with N0. Specifically verify seq 6 is HOLD / `ACCOUNT_TAKEOVER`, matched rule `R-ATO-03`, balance 65000, and facts `f.mins_since_sim_swap=15`, `counterparty.is_new=true`, `f.out_count_10m=0`, `f.failed_logins_45m=2`.
- Verify ordered history has the failed logins before SIM_SWAP despite arrival order, and that update rules see prior events. Then test at least one synthetic sequence not copied from N0.
- Report each discrepancy with event seq/order, expected vs actual, source clause, and a minimal repeatable test. Re-run the regression after each fix.

**Exit gate:** actual N0 replay passes all scored fields, synthetic tests cover changed IDs/amounts, and concurrency/gap tests meet the 8-second limit with recorded timings.

### Phase 6 — Release readiness and handoff

**Implementer (Codex)**
- Provide reproducible test commands/results, known defects, assumptions, and current commit hash. Ensure health is independent of session processing and logs expose unexpected failures without returning success-shaped fallbacks.
- Support lead/T3 deployment smoke checks; do not redeploy or commit after the submission lock.

**Verifier (Copilot)**
- Review the T1 acceptance items in handoff §13 against executed evidence, not claimed completion. Distinguish verified, failed, and not run. Confirm submission/deployment remains the lead's responsibility unless explicitly reassigned.

**Exit gate:** clean import, targeted and integration results recorded, no unresolved P0 defect hidden, exact running revision identified, and Tayeb accepts the handoff.

## Priority if the clock is tight

Complete Phases 0–5 in order. Cut UI, optional persistence, polish, and extra diagnostics before cutting validation, state ordering, idempotency, ledger correctness, or the real N0 replay. If an integration dependency is unavailable, report the exact blocker and verify the T1 behavior with injected doubles without claiming end-to-end completion.
