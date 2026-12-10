# Banking engine

[Project home](../README.md) · [HTTP API](API.md) · [Verification](QA_FINAL_REPORT.md)

Tayeb's banking workstream owns validation, session sequencing, response replay, ledger effects, and history. It integrates the rule compiler and fact resolver through the shared types in [`app/contracts.py`](../app/contracts.py).

## Request lifecycle

1. [`app/main.py`](../app/main.py) reads one JSON object and applies a 7.9-second request budget to leave room for sending the response. [`app/validation.py`](../app/validation.py) checks the envelope, event fields, session, and money-account ownership.
2. [`app/sessions.py`](../app/sessions.py) buffers the event by sequence, then processes one event at a time for that session. Independent sessions can make progress concurrently. The gap timer uses a monotonic clock. When it expires, the sequencer advances to the lowest buffered sequence and starts a new timer if another gap appears.
3. [`app/engine.py`](../app/engine.py) prepares the result. A session start or rules update compiles its ruleset. A money event follows the ledger pipeline. An analyst verdict prepares any settlement and fraud-payee addition.
4. The sequencer commits prepared state changes, the history entry, and its stored response in one event-loop turn. Requests for an identical pending sequence share the result. Completed duplicates return the exact stored status and body, including a cached 422, even after later rule changes or session end.

An HTTP 400 leaves its slot open for correction. Duplicate delivery identity uses the session ID, sequence, and type-strict JSON payload, including extra fields. The comparison ignores object key order and the top-level `received_at`. A differing payload for a buffered or stored sequence returns `409 PAYLOAD_MISMATCH`. A skipped slot returns `409 STALE_SEQ` on a late arrival. A compile failure returns HTTP 422 and advances the sequencer. A failed start keeps its configured accounts and default. A failed update retains the previous rules or default.

## Money and analyst verdicts

[`app/ledger.py`](../app/ledger.py) applies this order.

| Step | Effect |
| --- | --- |
| Credit incoming funds | Salary and remittances are credited even to frozen accounts. |
| Check source freeze | A frozen account's outgoing payment is declined with `ACCOUNT_FROZEN`. |
| Check available funds | Outgoing amounts above the available balance are declined with `INSUFFICIENT_FUNDS`. |
| Evaluate enabled rules | The evaluator reads the pre-event available balance, policy rules, and facts from earlier processed history. |
| Apply hold capacity | When analyst capacity for the event's Dhaka hour is exhausted, HOLD becomes APPROVE with `HOLD_CAPACITY_EXCEEDED`. Matched rules and facts are retained. |
| Apply freeze and money effects | A qualifying DECLINE can freeze the source. APPROVE debits the source and credits an internal destination immediately. HOLD reserves the source amount and consumes hourly capacity. |

A `LEGIT` verdict captures the reservation and credits any internal destination once. `FRAUD` releases the reservation and restores the source's available balance. Settlements never restore consumed hourly capacity. A FRAUD verdict on an earlier processed transfer records the payee for the whole night, including when that transfer was declined. Unknown references acknowledge with no ledger effect. The first verdict settles an open hold. A later FRAUD verdict can still mark the transfer's payee.

## State boundaries

- A session's rules, balances, holds, frozen accounts, fraud payees, event history, and stored responses are isolated from other sessions.
- The fact resolver sees the earlier processed events in sequence order, including held and declined attempts. Invalid, duplicate, and skipped events never enter history. A rules update preserves earlier history.
- State and replay records are held in memory for the life of the process. Use one worker and one deployed instance. [Deployment runbook](DEPLOY_NOTES.md)
- A new sequence after session end receives `501 NOT_IMPLEMENTED`. The request budget is 7.9 seconds, including sequence and compilation waits. [Response codes](API.md#errors-and-retries)

Banking tests cover validation, reordering, cache replay, gap expiry, isolation, freeze and funds precedence, internal credits, holds, Dhaka-midnight capacity, verdicts, and concurrency. Run `python -m pytest tests/banking -q` or use the [full HTTP integration commands](QA_FINAL_REPORT.md#reproduce-the-checks).
