# Local verification

[Project home](../README.md) · [API reference](API.md) · [Deployment checks](DEPLOY_NOTES.md)

Verified application commit `a1801cf` from a clean source archive, using Python 3.12.9 and the pins in [`requirements.txt`](../requirements.txt). HTTP checks ran against one local Uvicorn worker with provider credentials unset. The root [Night 0 fixture](../Night_Watch_Night_0.json) matches the [copy in docs](Night_Watch_Night_0.json) byte for byte.

## Reproduce

Install dependencies and run the default suite from the repository root.

```sh
python -m pip install -r requirements.txt
python -m pip check
python -m pytest -q -rs
```

Start Uvicorn in a separate terminal using the same environment.

```sh
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Then run the checks.

```sh
python scripts/replay_night0.py http://127.0.0.1:8000 Night_Watch_Night_0.json --health --runs 3
python scripts/burst_test.py http://127.0.0.1:8000
python scripts/audit_integration.py http://127.0.0.1:8000
python scripts/audit_registry.py
python scripts/bench_features.py
```

## Observed results

| Check | Result |
| --- | --- |
| Dependency compatibility | All 34 installed packages passed the dependency check. |
| Pytest suite | **924 passed**. OpenAI tests used mocked transport with no real provider credentials. |
| Health | HTTP 200, exact body `{"status":"ok"}` |
| API examples | The documented session start, duplicate acknowledgment, and Night 0 HOLD response matched exactly over HTTP. |
| Official Night 0 replay | **3/3 runs**, all seven deliveries in each. The harness sends 4 ahead of 3 and compares graded response fields. Slowest request in these runs was 44.7 ms. |
| Standalone 30-transfer burst | **20 approvals, 10 insufficient-funds declines**, no negative balance, sequence-ordered debits, slowest response 31.5 ms. |
| Full HTTP integration audit | **39 passed, 0 failed**, including 16 simultaneous Night 0 sessions. Its separate burst uses a larger debit and expects 10 approvals. |
| Keyword audit | **49/49** historical features, **8/8** built-ins, **36/36** event paths |
| Feature microbenchmark | **2.37 ms** summed over 49 feature calls, 2,000 synthetic history entries, 50 accounts, five repetitions |

Pytest emitted one dependency deprecation warning from Starlette's test client. The latency figures describe this local run. See the [prior live model study](RULES_STATUS.md#2a-live-openai-results-gpt-41-mini-2026-12-10) for provider-specific measurements.

## Covered behavior

- **HTTP and sequencing.** Malformed requests, unknown sessions and accounts, 400 without consuming a sequence, same-payload replay, changed-payload conflicts, and stale retries after gap expiry.
- **Banking.** Freeze and insufficient-funds precedence, concurrent debits, hold capacity, refund and settlement, internal transfer credits, and fraud-payee visibility.
- **Rule lifecycle.** Live replacements, duplicate replay across updates, failed initial compilation with continued defaults, deterministic evaluation, and exact Night 0 facts.
- **Fact registry.** Agreement across the compiler, resolver, and Rule Language keyword table.

This run verified the local build and HTTP service. Public verification belongs to the [submission checklist](DEPLOY_NOTES.md#submission-checklist).
