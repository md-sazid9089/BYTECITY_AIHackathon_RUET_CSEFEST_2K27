# Night Watch verification report

[Project home](../README.md) · [Requirements and tests](QA_REQUIREMENTS_MATRIX.md) · [Deployment and submission](DEPLOY_NOTES.md)

## Submission checkout

The local verification on 10 December 2026 covered application commit `6bdb9a0` with the submission documentation and replay help updates. It used Python 3.12 and a single Uvicorn worker on loopback. The HTTP checks disabled the optional model fallback. The test suite exercises the OpenAI SDK through a mocked transport.

| Check | Result |
| --- | --- |
| Dependency consistency | `pip check` reported no broken requirements. |
| Full test suite | 967 passed. Includes winning-decision reason codes, the `NONE` fallback, and pending and completed retries with a different delivery timestamp. |
| Health and official Night 0 replay | HTTP 200 with `{"status":"ok"}`. All 21 deliveries passed across three fresh sessions, including the sequence 4/3 out-of-order wave. |
| HTTP integration audit | 39 passed, including 16 simultaneous Night 0 sessions, duplicate response replay, conflicts, sequence gaps, hold capacity, freeze, and verdicts. |
| Separate 30-request debit burst | 20 approvals and 10 insufficient-funds declines with exact balances in sequence. The slowest local response was 37 ms. |
| Keyword audit | 49 history features, 8 built-ins, and 36 event paths matched the rule-language reference. |
| Feature benchmark | 5.08 ms for the sum of the mean times of all 49 feature calls, using 2,000 synthetic events across 50 accounts. |

In Night 0, sequence 6 returned `HOLD` with `ACCOUNT_TAKEOVER`, matched rule `R-ATO-03`, no actions, and an available balance of 65,000 Taka. The four facts reported a SIM swap 15 minutes earlier, a new payee, zero outgoing attempts in 10 minutes, and two failed logins in 45 minutes. [Official fixture](../Night_Watch_Night_0.json)

## Reproduce the checks

Install the pinned dependencies from the repository root and start one worker with the [README quick start](../README.md#quick-start). Set `NIGHT_WATCH_LLM=0` in the server environment for the same provider-free HTTP setup.

```sh
python -m pip check
python -m pytest -q
python scripts/replay_night0.py http://127.0.0.1:8000 Night_Watch_Night_0.json --health --runs 3
python scripts/audit_integration.py http://127.0.0.1:8000
python scripts/burst_test.py http://127.0.0.1:8000
python scripts/audit_registry.py
python scripts/bench_features.py
```

## Earlier verification

- **Hosted service.** The 21:35–21:45 Bangladesh time check on 10 December recorded Render deployment `3b2a6e2`, one worker, one instance, and a free plan. Auto-deploy was turned off at 21:40. HTTPS health, two official replays, the 30-request burst, and rejection of an internal self-transfer passed. The integration audit reported 36/37. The gap test exceeded its then-configured round-trip threshold, and two direct probes subsequently verified gap expiry and `STALE_SEQ`. The sampled deployment predates the rule-reason and duplicate-timestamp fixes. [Hosted verification record](https://github.com/md-sazid9089/BYTECITY_AIHackathon_RUET_CSEFEST_2K27/blob/9ab117f/docs/QA_FINAL_REPORT.md)
- **Independent reliability audit.** Earlier revisions were checked against a separate reference model over 230 synthetic nights and 50,466 comparisons. The feature-specific oracle agreed on 171,000 comparisons. [Reliability audit](https://github.com/md-sazid9089/BYTECITY_AIHackathon_RUET_CSEFEST_2K27/blob/6bdb9a0/docs/FINAL_RELIABILITY_AUDIT.md)
- **Live compiler fallback.** In the final earlier `gpt-4.1-mini` study, the grammar-first pipeline translated 37 of 38 held-out cases correctly. The remaining case failed compilation and no incorrect rule was installed in that run. [Live evaluation](https://github.com/md-sazid9089/BYTECITY_AIHackathon_RUET_CSEFEST_2K27/blob/6bdb9a0/docs/RULES_STATUS.md)

Hosted verification of the submission revision, organizer repository access, the explanation video, and form receipt still need confirmation. [Submission checklist](DEPLOY_NOTES.md#submission-checklist)
