# T1 banking backend status

## Phase 0

The FastAPI entry point is [`app.main:app`](../app/main.py). `GET /health`
returns HTTP 200 with the exact JSON body `{"status":"ok"}`.

Run these commands from the repository root with Python 3.12.

```sh
python -m pip install -e ".[test]"
python -m pytest -q
python -m uvicorn app.main:app
```

Verified on Python 3.12.9 on branch `feature/banking-engine` (base
`9fa5948`, local changes). Pytest reported 2 passed, 0 failed, and
0 skipped. `python -m pip check` passed, and a live Uvicorn smoke test
confirmed both response statuses and exact JSON bodies.

## Shared integration contract

[`app/contracts.py`](../app/contracts.py) defines the shared `FactContext`
and `RuleResult`. The contract was pushed to `origin/feature/banking-engine`
in commit `ba673cb`. T1 owns HTTP and state mutation, T2 owns ruleset
compilation and evaluation, and T3 owns read-only fact resolution.
Compiler and evaluator doubles belong in banking tests.

The contract import and field layout checks passed on Python 3.12.9.
Copilot's independent Phase 0 review is pending.

## Phase 1

[`app/validation.py`](../app/validation.py) implements the request schema
and HTTP 400 errors from the [Problem Statement](../Night_Watch_Problem_Statement.pdf)
Â§Â§7â€“8.4. It validates the session and account ownership against a read-only
lookup. Ruleset objects pass through to the later compiler as specified by
[Rule Language Â§1.1](../Night_Watch_Rule_Language.pdf).

All seven official Night 0 events passed schema and account validation.
Current tests register isolated session metadata through `SESSION_START`.

## Phase 2

[`app/sessions.py`](../app/sessions.py) implements the ordering and duplicate
handling in Problem Statement Â§Â§6, 8.4 and 12. Each session processes one event
at a time and retains exact HTTP 200 and 422 responses through `SESSION_END`.
Clients waiting on duplicates share the original outcome. A rejected HTTP 400
leaves that sequence slot available for correction.

The gap policy follows handoff Â§3.3. It uses a monotonic clock, advances to the
smallest buffered sequence when a gap expires, and starts a fresh timer for
each new gap. Payload identity includes `received_at` and extra fields, and
ignores JSON object key order. The request budget is 7.9 seconds to allow
time to send the HTTP response. Budget expiry outside compilation returns
HTTP 504 with `{"error":"REQUEST_TIMEOUT"}`. Budgets assume the async processor
yields control to the event loop.

[`app/engine.py`](../app/engine.py) calls the T2 compiler as a start or rules
update takes its turn. The T2 module is currently absent, so those events
return HTTP 422 and a failed start retains its configuration and accounts.
Tests cover successful compilation, the default-only result for a failed
start, and preservation of the prior rules on a failed update.

A live Uvicorn smoke check confirmed buffering for the Night 0 delivery wave
`[4, 3]`, replay of HTTP 422, and a stale retry after a 1.516-second gap.
A separate live request stalled on a deliberately long configured gap
returned HTTP 504 after 7.907 seconds. Its missing sequence was still
accepted. Full Night 0 decision replay and Copilot's independent review
are pending.

## Phase 3

[`app/ledger.py`](../app/ledger.py) implements the decision order and state
changes in Problem Statement Â§Â§8.1â€“8.2 and 10.1â€“10.5. The sequencer initializes
opening balances, then commits prepared ledger effects, history, and the
cached response together. Incoming credits, system declines, internal
transfers, freezes, and hourly hold capacity use the current night's state.
LEGIT captures a reservation and credits an internal payee once. FRAUD
releases a reservation. Neither verdict restores hourly capacity.

`python -m pytest -q` reported 106 passed, 0 failed, and 0 skipped. Tests cover
exact funds, a concurrent 30-debit burst, duplicate payment and settlement
replay, freeze precedence, midnight capacity rollover, and retry after
response preparation fails.

The normal evaluator and fact resolver are still unavailable together in this
checkout. Tests exercise their contract with doubles. When the compiler is
absent, the failed-start path uses the supplied ruleset default.

## Phase 4

An analyst verdict looks up the referenced processed sequence. A FRAUD
verdict on any processed transfer records its payee for the current night,
including transfers declined by the system. The next evaluation sees this
set and the full earlier processed history, including across rules updates.
Money, fraud-payee state, history, and the response cache commit in sequence.

A failed start uses its configured default even if the evaluator and fact
resolver are unavailable. A failed update retains the previous rules or
default. Both failures consume their sequence and replay the original 422.

The first verdict that settles an open hold determines the money effect.
Pending organizer clarification on conflicting later verdicts, a later
FRAUD verdict still records the payee without reopening settlement. Rule
aggregation stays with T2 and remains subject to the ambiguity in handoff Â§12.

`python -m pytest -q` reported 112 passed. Tests cover verdict references,
cross-customer fraud-payee visibility, session isolation, replay, history
through failed and successful rules updates, and response shape. Full Night 0
decision replay with the real compiler and fact resolver remains pending.

## Phase 5

Imported the T3 resolver and its tests from merged revision `1a0f4b2`.
The real resolver reproduces all four expected Night 0 facts from the
banking service's processed history, including the login delivered after
the SIM swap.

Run the HTTP replay against local Uvicorn in a second terminal.

```sh
python -m uvicorn app.main:app
python scripts/replay_night0.py --base-url http://127.0.0.1:8000
```

The live replay sent `[1, 2, 4, 3, 5, 6, 7]` with a fresh session ID.
Responses for seq 2, 3, 4, and 7 matched. Seq 1 and 5 returned
`422 COMPILATION_FAILED` because the real T2 compiler was unavailable.
Seq 6 therefore used the configured default `APPROVE`, with balance 65000
and empty facts, instead of the expected `HOLD`. The slowest request in
this run was seq 4 at 0.038 seconds. This replay exits nonzero.

The T2 compiler and evaluator are absent from the checkout and the
published branches and PR refs of the configured remote. The Phase 5 gate
remains open until those modules are available and the replay passes.

## Final verification handoff (2026-12-10, ~19:58 UTC+06:00)

Verified revision: `origin/main` `f5cbd0f` (real T2 from PR #2, real T3 from
PR #3) plus the T1 banking files in this integration branch
(`integration/banking-t2`). The submission lock (22:00) had not passed.

### Reproduce
```sh
python -m pip install -e ".[test]"
python -m pytest -q
python -m pip install httpx   # needed by the T3 replay script only`npython -m uvicorn app.main:app --port 8123
python scripts/replay_night0.py http://127.0.0.1:8123 Night_Watch_Night_0.json
```

### Results (real compiler, evaluator and resolver)
| Check | Result |
|---|---|
| `python -m pytest -q` (Python 3.12.9) | PASSED: 880 passed, 0 failed, 0 skipped |
| Night 0 live replay, fresh session; 1, 2, then 4 sent 30 ms before 3, then 5, 6, 7 | PASSED 7/7 (status and every scored field) |
| Seq 1 / 2 / 3 / 4 / 5 / 6 / 7 | PASS / PASS / PASS / PASS / PASS / PASS / PASS |
| Seq 6 | HOLD, ACCOUNT_TAKEOVER, R-ATO-03, balance_after 65000, facts f.mins_since_sim_swap=15, counterparty.is_new=true, f.out_count_10m=0, f.failed_logins_45m=2 |
| Seq 6 explanation | "Rules R-ATO-03 returned HOLD." Faithful but terse |
| Synthetic night (IDs C-901/A-901, opening 200000, seq 6 amount 90000) | Ran: seq 6 DECLINE/ACCOUNT_TAKEOVER, R-ATO-02, FREEZE A-901, balance 200000, same four facts. Expected output was not independently derived |
| Deployed HTTPS smoke checks | NOT RUN |

### Timings (local Uvicorn)
- Ordinary events 2–13 ms; SESSION_START with compile 172 ms; buffered seq 4 awaiting 3: 38 ms.
- Official 1500 ms gap wait plus RULES_UPDATE compilation: 1.522 s total (request budget 7.9 s).
- A late copy after gap expiry returns 409 STALE_SEQ; a stalled request returns 504 REQUEST_TIMEOUT at 7.907 s.

### Audit
No defect was confirmed against the Problem Statement §§5–10 and Rule Language
§1.8, so no production code changed. Exact 400/409/422 codes, no-side-effect
validation, isolation, duplicates (including after SESSION_END), gap expiry,
ledger, holds, Dhaka-hour capacity, freeze, internal transfers, verdict
settlement and fraud-payee tracking are covered by tests/banking.

### Provisional policies
- A new seq after SESSION_END returns 501 NOT_IMPLEMENTED (spec silent).
- Budget 7.9 s; timeout body `504 {"error":"REQUEST_TIMEOUT"}` (spec silent on body).
- 400 INVALID_FIELD for received_at < ts, INTERNAL self-transfer, or customer not owning account_id.
- First verdict settles a hold; a later FRAUD still records the payee (organizer clarification pending, handoff §12).
- Compile exceeding the deadline returns 422 and consumes the seq.
- Explanations are generated from matched rules and decision.

### Pending for the lead
Deployed HTTPS smoke checks (/health, Night 0 replay) on a single process, without restarts, before 22:00.
