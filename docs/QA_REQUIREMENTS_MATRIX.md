# Night Watch requirements and verification

[Project home](../README.md) · [Executed checks](QA_FINAL_REPORT.md) · [Official problem statement](../Night_Watch_Problem_Statement.pdf) · [Rule language](../Night_Watch_Rule_Language.pdf)

## HTTP, sequencing, and ledger

| Requirement | Verification |
| --- | --- |
| Health, event shapes, and response fields | Loopback health, official Night 0 replay, [HTTP tests](../tests/banking/test_http.py), and [validation tests](../tests/banking/test_validation.py) cover the endpoints, all 15 event types, rejected fields, account validation, and exact responses. |
| Ordering, gaps, and concurrent nights | The [session tests](../tests/banking/test_sessions.py) and [HTTP integration audit](../scripts/audit_integration.py) cover out-of-order waves, independent gap timers, stale sequences, and overlapping sessions. |
| Duplicate identity and conflicting payloads | The [session tests](../tests/banking/test_sessions.py) cover changing top-level `received_at` for pending and completed requests, exact response replay, type-strict matching of other payload fields, and `409 PAYLOAD_MISMATCH`. |
| Balance, reservations, capacity, freezes, and verdicts | The [ledger tests](../tests/banking/test_ledger.py) and [HTTP integration audit](../scripts/audit_integration.py) cover available-funds checks, internal credits, Dhaka-hour capacity, exactly-once settlement, and fraud payee tracking. The [concurrent burst](../scripts/burst_test.py) checks exact sequence balances. |

## Compiler, evaluator, and features

| Requirement | Verification |
| --- | --- |
| English rules and all 93 official keyword meanings | The [compiler tests](../tests/rules/test_compiler.py), [keyword coverage](../tests/rules/test_keyword_coverage.py), and [registry audit](../scripts/audit_registry.py) cover typed conditions and keyword mapping. Arbitrary paraphrases can require the optional fallback or return `422 COMPILATION_FAILED`. |
| Priority, stop, winning decision and reason codes | The [evaluator tests](../tests/rules/test_evaluator.py) and [HTTP release tests](../tests/banking/test_release_oracles.py) cover disabled rules, priority and ID order, stop, decision precedence, winning reasons, and omission of `NONE` when another winning reason exists. |
| Operators, missing values, and fact echo | The [operator tests](../tests/rules/test_operators.py), [independent evaluator tests](../tests/rules/test_property_based.py), and [evaluator tests](../tests/rules/test_evaluator.py) cover strict types, missing values, and enabled-rule fact references. |
| Rolling and inclusive features | The [feature tests](../tests/features/test_spec_audit.py) and [HTTP release tests](../tests/banking/test_release_oracles.py) cover history filtering, time boundaries, the six inclusive variants, and history across ruleset changes. |
| Ruleset lifecycle and optional model transport | The [lifecycle tests](../tests/rules/test_lifecycle_and_cache.py), [session tests](../tests/banking/test_sessions.py), and [mocked SDK tests](../tests/rules/test_llm_openai.py) cover atomic replacement, default behavior after failed start, preservation after failed update, cached 422 responses, and provider handling. |

## Deployment and submission

The latest local checks and the earlier hosted check are recorded with their respective revisions. The submission needs the deployed HTTPS base URL, organizer access to the repository, and an explanation video. [Verification results](QA_FINAL_REPORT.md) · [Submission checklist](DEPLOY_NOTES.md#submission-checklist)
