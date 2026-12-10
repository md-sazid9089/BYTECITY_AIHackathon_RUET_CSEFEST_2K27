# Integration notes and known limits

[Project home](../README.md) · [Verification](INTEGRATION_AUDIT.md) · [Deployment](DEPLOY_NOTES.md)

## Resolved findings

The banking HTTP service, compiler, and feature resolver are integrated. The upstream audit added `httpx2` to the verified [dependency list](../requirements.txt), removed a duplicate `RuleResult` definition, and added a [keyword drift check](../tests/rules/test_registry_sync.py) for the compiler and feature tables.

## Implementation policies

| Case | Current behavior |
| --- | --- |
| Several matching rules | The strictest decision wins. Reasons are deduplicated in evaluation order, with `NONE` removed unless no other reason remains. A matched DECLINE can request a freeze. |
| Equal timestamps in a latest-value feature | The later qualifying entry in processed sequence order wins. |
| Conflicting analyst verdicts | The first verdict settles an open hold. A later FRAUD verdict can still flag a transfer's payee. |
| New event after session end | New future sequences receive `501 NOT_IMPLEMENTED`. Identical retries for completed sequences receive the stored response. |
| Request deadline | The application budgets 7.9 seconds. A compile cutoff returns `422 COMPILATION_FAILED` when the failure can be committed. A request that exhausts its overall budget returns `504 REQUEST_TIMEOUT`. |
| Additional validation | The service rejects timestamps where `received_at < ts` and money events whose customer does not own `account_id`. |

## Known limits

- **In-memory state.** One worker and one instance are required for consistent ordering and balances. Restarts lose session state. [Deployment](DEPLOY_NOTES.md)
- **Compiler coverage.** Wording outside the desk conventions can require the optional provider or produce a compilation failure. The candidate cross-check reduces model mistakes. Prior live results cover a finite held-out set. [Rule evaluation](RULES_STATUS.md)
- **Provider deadline.** The HTTP engine places an outer cutoff around compilation. It currently calls `compile_ruleset(rules)` without a per-request `budget_s`, so an update that starts after a long sequencing wait can be canceled by the HTTP deadline before the compiler's own budget expires. [Engine](../app/engine.py)
- **Dependency manifests.** The runtime and test pins in `pyproject.toml` differ from `requirements.txt`. The documented setup and current verification use `requirements.txt`, which includes the OpenAI SDK. Anthropic requires a separate SDK install. [Deployment](DEPLOY_NOTES.md)
- **Keyword definitions.** Rule grounding and feature resolution maintain separate declarations. The registry audit and drift test check the agreement. [Feature engine](T3_HANDOFF.md)
- **Release evidence.** Local verification is complete. Public HTTPS smoke results, organizer repository access, and the video link are unverified. [Submission checklist](DEPLOY_NOTES.md#submission-checklist)

## Historical planning

These files record the original engineering and QA plans. The runtime references linked above describe the integrated service.

- [Parallel engineering handoff](../NIGHT_WATCH_PARALLEL_ENGINEERING_HANDOFF.md)
- [Banking worklist](../TAYEB_WORKLIST.md)
- [API testing research](../API_Testing_Research.md)
