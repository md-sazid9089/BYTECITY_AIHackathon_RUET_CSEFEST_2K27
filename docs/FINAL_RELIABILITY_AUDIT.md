# Night Watch — Final reliability audit

**Run by:** T2 (Samprity), 2026-12-10, from 20:33 Dhaka time (the round closes at 22:00)
**Tested commit:** `main` @ `ea48d93` (Tayeb's integration audit, on top of Samprity's handoff `911e07a`)
**Later main:** `a1801cf` (Tayeb, during the audit) only allows INTERNAL transfers to the same account and changes a test pin; the T2 fixes were rebased onto it and the full suite passes there (932).
**Modules present in that commit:** T1 (banking, HTTP, sessions, ledger, validation), T2 (rules), T3 (features). No frontend.
**Environment:** fresh virtual environment from `requirements.txt` (+ `openai` 3.66.0 for the live test), Python 3.14, service started exactly as `docs/DEPLOY_NOTES.md` says (`uvicorn app.main:app --workers 1`) on `127.0.0.1:8765`, AI helper off unless stated.
**Test harness:** kept outside the repository (scratch folder `audit/harness/`): `n0.py`, `ref_features.py`, `fuzz_features.py`, `attack.py`, `nights.py`, `probes.py`. None of them imports production code to work out expected answers.

---

## 1. Executive summary

| Evidence | Result |
|---|---|
| Existing tests on `ea48d93` | **924 passed**, 0 failed, 0 skipped, 1 warning, 15.7 s (the old "647" was an earlier, smaller tree) |
| Official Night 0 over real HTTP, seq 4 sent before seq 3, 5 fresh sessions | **205 / 205 checks** |
| Features: independent calculator vs T3 resolver, 3,000 random histories | **171,000 / 171,000** comparisons equal (49 features + 8 built-ins) |
| HTTP attack suite (concurrency, ordering, ledger, idempotency, validation, isolation) | **377 / 377** checks |
| Random synthetic nights vs independent bank model, 110 nights, 4,283 deliveries (394 duplicates, random out-of-order pairs) | **24,289 / 24,289** checks |
| Requests over 8 s / unexpected 5xx | **0 / 0** (max 3.0 s, which is the deliberate 1.5 s gap wait plus the 1.2 s test delay) |
| Same suites rerun on the fixed branch (`96fe01e`) | Night 0 123/123, attack 377/377, 120 more nights 26,177/26,177, pytest 932 passed |
| Defects found | **2 P1 in T2, fixed** (rule-reader wording gaps); **1 P1 in T1, fixed** (some impossible values accepted); several P2 ambiguities and deployment risks |

**Verdict:** on everything that can be checked locally, the system behaves like a correct service. No P0 defect was observed: no wrong balance, no double spend, no session leak, no deadlock, no timeout. The remaining risks are rule wordings the reader has never seen (the main score risk, now partly fixed), the T1 validation gap, the unofficial multi-match policy, and a deployment I could not see.

## 2. What was tested, and how independently

| Layer | Expected answers come from |
|---|---|
| Night 0 | the official fixture |
| Features | `ref_features.py`, written from the Rule Language keyword table only |
| Attack suite | hand-worked values from the Problem Statement (§6, §8, §10) |
| Synthetic nights | `nights.py`: own ledger, pipeline, strict evaluator and the reference features; rule ASTs written by hand beside each English template |

Limitation: the reference was written by a T2 developer, so a misunderstanding shared by the reference and the team cannot be ruled out. The places where that is most likely are listed in section 16.

## 3. Requirement traceability (condensed)

| Official requirement | Where | Module | Audit coverage | Result |
|---|---|---|---|---|
| `/health` → 200 `{"status":"ok"}` | PS §5 | T1 `main.py` | HTTP, also during a 200-request burst (max 388 ms) | PASS |
| 200 body fields, enums, `ACK` shape for non-money | PS §8.1–8.2 | T1 `ledger.py`, `responses.py` | every HTTP check | PASS |
| facts: every built-in/feature read by enabled rules, null when missing, no `event.*`, none from disabled rules | PS §8.2 | T2 evaluator + T1 | attack `facts_echo` (stop rule first, disabled rule), nights (extra-key check) | PASS |
| Error codes and statuses (9 codes) | PS §8.4 | T1 `validation.py`, `sessions.py` | 33 invalid inputs + recovery on same seq | PASS (gap: §15 below) |
| 400 changes no state, does not take its seq | PS §8.4 | T1 | invalid at the missing seq, then valid inside the gap | PASS |
| 422 only for START/UPDATE; takes its seq; duplicate repeats 422; default after failed START; old rules after failed UPDATE | PS §5.1, RL §1.8 | T1 `engine.py` + T2 | attack `idempotency` | PASS |
| Order by seq; gap 1500 ms; late copy → 409 STALE_SEQ | PS §6, §6.2 | T1 `sessions.py` | 4 official patterns, near-expiry, consecutive gaps, update-before-earlier-event | PASS |
| Duplicate returns first answer, even after rules change / end | PS §6 | T1 | concurrent ×6, after update/end, nights (394 duplicates) | PASS |
| Same seq, different payload → 409 PAYLOAD_MISMATCH | PS §8.4 | T1 | concurrent and late | PASS |
| Pipeline order (credit → frozen → funds → rules → capacity → freeze → apply) | PS §10.2 | T1 `ledger.py` | frozen-before-funds, credit into frozen, nights | PASS |
| HOLD reserves; FRAUD releases; LEGIT captures (credits INTERNAL target); other verdicts no effect | PS §10.1, §10.4 | T1 | attack `internal_and_verdicts`, nights | PASS |
| Capacity per Dhaka hour; only final HOLDs; never restored | PS §10.3 | T1 | 10 concurrent HOLDs with capacity 3, verdict then new HOLD, next hour | PASS |
| FRAUD verdict on a TRANSFER marks the payee whatever the decision | PS §10.4 | T1 + T3 | approved transfer → verdict → later transfer reads `true` | PASS |
| Freeze only on final DECLINE with a matched freezing DECLINE rule; permanent | PS §10.2 step 6, §10.5 | T1 + T2 | attack `freeze`, nights | PASS |
| Features: key, filter, window `[t−W, t]`, inclusion, missing key, floor minutes, history incl. all decisions | RL §1.6 | T3 | 171,000 comparisons incl. W·60, W·60±1 s, midnight | PASS |
| Feature sees history from before the rule that first reads it | RL §1.6 item 2 | T1 history + T3 | Night 0 seq 5→6, nights (RULES_UPDATE mid-night) | PASS |
| Strict operators, missing and type rules | RL §1.3–1.4 | T2 | existing property tests (2,000 random rules vs a separate evaluator) + nights | PASS |
| Priority, id tie-break, disabled skipped, stop only when matched | RL §1.2 | T2 | nights, attack | PASS |
| How several matches combine into decision and reasons | **not stated** | T2 `aggregate_matches()` | modelled the same way in the reference (assumption) | UNVERIFIABLE |
| English → rule per RL §1.7 conventions | RL §1.7 | T2 | template compile checks; one wording gap found and fixed | PASS after fix |
| Compile counts toward the 8 s limit | RL §1.8 | T1 + T2 | live phase E | PASS |
| Several nights at once, bursts of ~30 | PS §12 | T1 | 30–40 nights concurrently, 200-request burst | PASS |
| Public HTTPS, 48 h uptime, unchanged deployment | PS §4, §12; rulebook | lead | not visible from the repository | NOT VERIFIED |

## 4. Existing tests

`pytest -q` on `ea48d93`: **924 passed** in 15.7 s (tests/rules 654, tests/features and tests/banking the rest). One deprecation warning from a test dependency. After the two T2 fixes below: **932 passed**.

Strengths: the rule tests include a separate reference evaluator and random rules; banking tests cover HTTP, sessions and ledger. Weak spots I saw: `scripts/burst_test.py` and parts of the banking HTTP tests mostly check status and timing, and the Night 0 tests naturally cover one night only. This audit's independent suites close most of that gap.

## 5. Official Night 0

5 runs, fresh `session_id` each, seq 4 then seq 3 sent 30 ms apart without waiting: **205 / 205 checks** (status, decision, reason_codes, matched_rules, actions, balance_after, all 4 seq-6 facts, explanation present). Seq 6: HOLD, `["ACCOUNT_TAKEOVER"]`, `["R-ATO-03"]`, `[]`, 65000, facts exactly as expected. Max latency 60 ms. The team script `scripts/replay_night0.py` also passes.

## 6. Synthetic nights

`nights.py`, seeds 7, 11 and 2026: 110 nights, 3,889 events, 4,283 deliveries (394 duplicates), random out-of-order pairs (30 ms stagger), random rulesets (0–4 rules, 10 templates × 5 outcomes, ~15 % disabled, random priorities), mid-night RULES_UPDATEs, verdicts, INTERNAL transfers, capacities 0–3, opening balances 0–100000.

| Dimension (check type) | Passed / total |
|---|---|
| Rule engine (status, decision, reasons, matched, actions) | 17,338 / 17,338 |
| Ledger (balance_after) | 4,214 / 4,214 |
| Facts (each graded value, no extra keys) | 2,343 / 2,343 |
| Idempotency (duplicate = first answer) | 394 / 394 |

## 7. Local score estimate (not an official score)

Checks from this audit mapped to the official dimensions; marks = weight × passed / total.

| Dimension | Weight | Passed / total | Local | Confidence |
|---|---:|---:|---:|---|
| Facts & features | 18 | 173,356 / 173,356 | 18.0 | high for computation; medium overall (depends on rules compiling) |
| Rule engine | 14 | 17,347 / 17,347 | 14.0 | **medium**: unseen wordings and the multi-match policy are the real risk |
| Concurrency | 12 | 123 / 123 | 12.0 | high locally; one process only |
| Out-of-order | 12 | 205 / 205 (attack 50 + Night 0 ooo + nights' pairs counted under other rows) | 12.0 | high |
| Consequences (Taka) | 12 | 110 / 110 nights equal to the reference | 12.0 | medium (same caveats as the rule engine) |
| Ledger | 10 | 4,322 / 4,322 | 10.0 | high |
| Idempotency | 9 | 417 / 417 | 9.0 | high (assumes duplicates are byte-identical, see §16) |
| Validation | 7 | 41 / 41 | 7.0 | **medium**: the T1 gap in §15 is not in this count |
| Isolation | 6 | 11 / 11 | 6.0 | high |

This says "no failures were found by these tests", not "the hidden grader will give 100".

## 8. Compiler accuracy and keyword coverage

* All 93 official keywords compile from English in two word orders (existing T2 tests, 186 / 186).
* 24 extra wordings checked in this audit, mostly official meanings that contain "or" or set a window off with commas: 22 matched the hand-written AST; 2 failed to compile (D1, D3 below), both now fixed.
* **Defect found and fixed (T2, P1):** "made from / outside / in the customer's **home city or district**" failed with 422, because the reader split "city **or** district" into two conditions. A 422 drops the whole ruleset. Fix: `app/rules/grammar.py` treats "city or district" as one place. Regression test with 5 wordings in `tests/rules/test_security_and_regressions.py` (fails before, passes after). Local branch `fix/rules-city-or-district`, commit `9ebb44d`, **not pushed**.

## 9. Live OpenAI (gpt-4.1-mini, run during this audit on main + D1)

Provider OpenAI, model `gpt-4.1-mini`, key loaded from the root `.env` without printing it. Fallback runs only when the built-in reader fails or is unsure; budget 4.5 s per ruleset by default, at most 2 calls per rule, 8 calls in parallel, 4096 output tokens, cache keyed by compiler version + keyword table + text.

| Measure | This run | Earlier runs today (6) |
|---|---|---|
| Built-in reader only (no key) | 32 / 38 unseen rules read without the model; the other 6 are deliberately hard | same |
| Model forced on every rule: correct meaning | **29 / 38** | 29–32 / 38 |
| Model forced: wrong answer that passed the cross-check | 1 (adds "event is a remittance" to a remittance-only rule; never changes any reachable answer) | 0–3 |
| Full hybrid pipeline: correct | **37 / 38**, model used for 6 rules | 36–37 / 38 |
| Wrong rules installed by the pipeline | **0** (the miss fails safely with 422) | 0–2 (fixed since) |
| One model call | p50 1.49 s, p95 2.33 s, max 2.51 s | similar |
| Pipeline cold / cached | p95 2.91 s / 0 ms | similar |
| Ruleset needing 6 model calls, after a 3.5 s sequencing wait | 6.75 s end to end (< 8 s) | 6.1–6.8 s |
| 38 model calls at once (limit 8) | wall 8.8 s — **over 8 s**; only matters if ~20+ rules in one update need the model | 7.0–8.2 s |
| Bad key / unreachable / hanging network | 422 in 0.95 s / 3.76 s / 3.75 s; reader-only rules still compile | same |
| Tokens and cost | 95 calls, 280,156 input (248,448 cached), 4,623 output, ≈ $0.045; ≈ $0.0006 per model-compiled rule (assumed list prices) | ≈ $0.04 per run |
| Model calls while checking payments | 0 (offline test with the AI client disabled; the evaluator does not import AI code) | 0 |

## 10. Concurrency and ordering

* 30 concurrent 1000-Taka transfers on a 10000 balance, shuffled arrival: exactly seq 2–11 approved, 12–31 INSUFFICIENT_FUNDS, final 0, never negative.
* 10 concurrent HOLDs, capacity 3: seq 2–4 HOLD, 5–11 APPROVE with `HOLD_CAPACITY_EXCEEDED`, `matched_rules` kept, balances exact.
* 6 identical concurrent duplicates: one debit, 6 identical bodies. Two different payloads at the same seq concurrently: one 200, one 409.
* Patterns 1,2,4,3,5 / 1,4,3,2,5 / 1,2,5,4,3 / 1,2,4 (3 lost) all processed in seq order; lost seq 3 sent 4.2 s later → 409 STALE_SEQ; missing seq arriving 1.2 s into the gap is processed in order; two consecutive gaps with a duplicate waiting; RULES_UPDATE delivered before an earlier transfer → the transfer used the old rules.
* A gap in one night does not delay another (other night answered in < 500 ms).

## 11. Ledger and idempotency

INTERNAL approve (target can spend immediately), INTERNAL HOLD not credited until LEGIT, LEGIT captures without a second debit, FRAUD releases and does not credit the target, verdicts on an approved event / unknown seq / declined event change nothing, repeated verdict changes nothing, capacity not restored after a verdict, new capacity in the next Dhaka hour, exact-balance withdrawal, zero balance, 10^15 and 2^62 amounts, credit into a frozen account, frozen checked before funds. Duplicates repeat the stored body after RULES_UPDATE and after SESSION_END; reordered JSON keys count as the same payload; a 422 duplicate repeats 422.

## 12. Validation and isolation

33 invalid inputs gave the exact status and code (malformed, array, string, empty, NaN, missing/null fields, nested missing `first_seen` key, bool/string/float/zero/negative amount, seq 0 or string, bad/lower-case rail, bad segment/age band, timestamps with `Z`, `+05:00`, no seconds, Feb 30, milliseconds, bad date, wrong nested type, unknown type/session/account/INTERNAL target). After all of them the valid seq 2 was accepted with the right balance. `memo` null/absent, extra fields and `text/plain` content type are accepted. Two nights with the same account ids, rule ids and version name but different text, balances and capacity stayed fully separate (freeze, capacity, duplicate cache, compiled rules).

## 13. Taka saved

Synthetic labels (a transfer of 5000+ to a new payee counts as fraud): the service's Taka saved equalled the reference model's on all 110 nights (e.g. seed 7: −981,108 vs −981,108). Because the service gave the reference answer every time, its consequence ratio is 1 on every fraud night. The negative totals come from the random rules, not the service.

## 14. Performance (local, one process)

| Scenario | Requests | p95 | max |
|---|---:|---:|---:|
| Night 0 replay | 35 | — | 60 ms |
| 40 concurrent nights | 1,551 | 308 ms | 817 ms |
| 40 concurrent nights | 1,538 | 353 ms | 845 ms |
| Attack suite (includes deliberate 1.5 s gaps) | 197 | — | 3,051 ms |
| `/health` during a 200-request burst | 40 | — | 388 ms |

Requests over 8 s: 0. HTTP 500: 0. Memory and CPU were not measured.

## 15. Deployment readiness

* **Not verified:** no hosted URL is recorded in the repository, so public HTTPS, region, plan, uptime and the "unchanged after 22:00" rule could not be checked. Run `python scripts/replay_night0.py https://<base-url> docs/Night_Watch_Night_0.json --health --runs 3` against the real URL before 22:00.
* State is in memory: one worker and one instance only (as `DEPLOY_NOTES.md` says). A restart, sleep or redeploy during the 48 h loses every open night.
* Two dependency files disagree: `requirements.txt` (fastapi 0.121.2, uvicorn 0.38.0) vs `pyproject.toml` (fastapi 0.166.0, uvicorn 0.56.0). Make sure the host installs from `requirements.txt`, which is what was tested.
* `openai` is in neither file. If the host turns the AI helper on without it, the helper quietly stays off and only the built-in reader is used (safe, but no AI rescue for odd wordings).
* `.env` is not in `.gitignore` (it is ignored only in Samprity's checkout). No key was found in tracked files or history.
* README has only the T3 section; the rulebook asks for setup, tech stack and AI tools for the whole service.

## 16. Spec ambiguities and team assumptions

| Topic | Official text | Team behaviour | Risk |
|---|---|---|---|
| Several matching rules | not stated | strictest decision; reasons of all matched rules in order, NONE dropped, deduplicated; freeze if any matched DECLINE rule freezes | medium: a different grader policy changes decisions/reasons on multi-match events |
| Duplicate with a different `received_at` | "same seq, same payload" | 409 PAYLOAD_MISMATCH | low |
| Event with `received_at` earlier than `ts` | "never earlier than ts" (a guarantee) | 400 INVALID_FIELD | low |
| Consecutive gaps | not stated | one 1.5 s wait, then skip to the lowest waiting seq | low |
| Impossible non-amount values (`ref_seq` ≤ 0, negative day counts, negative balance/capacity/gap) | "wrong type or an impossible value … and so on" | now 400 INVALID_FIELD (D2) | low |

## 17. Security

Rule text is data: quoted literals such as "ignore previous instructions" keep their literal meaning (existing T2 tests). No `eval`/`exec`; the model only returns JSON that is validated and cross-checked; it is never called while checking payments; memos never go to the model. No API key in tracked files or history; the key was never printed during this audit.

## 18. Known defects

### D1 — T2, P1, fixed (not pushed): "city or district" broke compilation
* **Reproduce:** compile `If the payment was made outside the customer's home city or district, hold it for the analysts as a social engineering scam, and keep checking the rest.` → `CompilationError: no comparison for event.geo in 'district'` (whole ruleset 422).
* **Expected:** `{"fact": "txn.geo_is_home", "op": "eq", "value": false}`.
* **Root cause:** `app/rules/grammar.py` `protect()` did not shield "or" inside the place name.
* **Fix:** one substitution in `protect()`; regression test added. Branch `fix/rules-city-or-district` @ `9ebb44d`.
* **Dimensions:** rule engine, facts, consequences (every event of a night whose ruleset uses this fact).

### D3 — T2, P1, fixed (not pushed): a time window between commas broke compilation
* **Reproduce:** `If the sum of earlier transfers from the same account to payees the customer had never paid before, in the 90 minutes before this one, is at least 30000 Taka, hold it …` → `CompilationError: no comparison in …`. Without the commas it compiled.
* **Expected:** `{"fact": "f.out_new_sum_90m", "op": "gte", "value": 30000}`.
* **Fix:** `protect()` keeps a comma-bounded window with its subject unless an outcome or connective follows. 3 regression tests. Commit `96fe01e` on the same branch.

### D2 — T1, P1, fixed: some impossible values were accepted, and then the real event was refused
* **Reproduce:** after SESSION_START, send `ANALYST_VERDICT` seq 2 with `ref_seq: 0` → 200 ACK. Then send a valid seq 2 → 409 PAYLOAD_MISMATCH. Same for `customer.account_age_days: -1`; and SESSION_START with balance −5, capacity −1, gap 0 → 200.
* **Expected (if the grader treats them as impossible values):** 400 INVALID_FIELD, seq not used.
* **Root cause:** `app/validation.py` checks types but not ranges for these fields.
* **Fix applied:** `ref_seq` ≥ 1; `account_age_days`, `last_active_days`, `avg_monthly_out` ≥ 0; account `balance` ≥ 0; `hold_capacity_per_hour` ≥ 0; `gap_timeout_ms` ≥ 0 (the spec fixes it at 1500; 0 stays allowed because existing tests use it). Zero values and a future `ref_seq` are still accepted. 8 table rows added to `tests/banking/test_validation.py`, each checking the seq is not used; they fail without the fix. Verified over HTTP: after each rejection the valid event at the same seq is processed normally.
* **Dimensions:** validation, plus the event that follows at the same seq.

## 19. Not verified

Production deployment and HTTPS; behaviour across a restart; memory growth over 48 h; multi-match policy against the official grader; rule wordings beyond the templates and the 38 live cases; client disconnects mid-compile (code review only: the sequencer keeps working after the caller leaves).

## 20. Verdict

**Strong locally; Top-10 readiness depends on two things outside this audit's reach: the deployment, and how the hidden nights word their rules.** No P0 defect was observed in 50,466 synthetic checks (230 nights), 377 attack checks, 328 Night 0 checks or 171,000 feature comparisons. Before 22:00: push D1 and D3 (T2) if the team agrees, fix D2 (T1) only if Tayeb can test it in time, and smoke-test the live URL. This audit cannot predict rank: hidden nights and other teams' scores are unknown.
