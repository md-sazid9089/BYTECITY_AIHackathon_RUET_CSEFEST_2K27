# Night Watch

**Byte City AI Hackathon · Mission 01 · RUET CSE Fest 2K27**

Night Watch is a real-time fraud decision service for the fictional Byte City Bank. It compiles the risk desk's English rules, processes each night's events in sequence even when deliveries arrive out of order, and returns a decision with the matched rules, facts, and resulting balance. The challenge uses synthetic data.

## Quick start

From the repository root, create and activate a virtual environment with **Python 3.12**.

| Platform | Create and activate |
| --- | --- |
| macOS or Linux | `python3.12 -m venv .venv` then `source .venv/bin/activate` |
| Windows PowerShell | `py -3.12 -m venv .venv` then `.\.venv\Scripts\Activate.ps1` |

Install the verified dependency set and start the API in that environment.

```sh
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

In a second terminal, activate the same environment and replay the official practice night.

```sh
python scripts/replay_night0.py http://127.0.0.1:8000 Night_Watch_Night_0.json --health --runs 3
```

The replay checks `GET /health`, sends sequence 4 just ahead of 3, and compares all seven responses per run with the fixture. At sequence 6, the updated rule `R-ATO-03` returns `HOLD` for `ACCOUNT_TAKEOVER` and leaves an available balance of **65,000 Taka**. The four reported facts show a SIM swap 15 minutes earlier, a new counterparty, zero outgoing attempts in 10 minutes, and two failed logins in 45 minutes.

## API

| Method | Path | Input | Success response |
| --- | --- | --- | --- |
| `GET` | `/health` | None | `200 {"status":"ok"}` |
| `POST` | `/decide` | One JSON event | `200` with an acknowledgment or a money decision |

Every event includes `session_id`, `seq`, `type`, `ts`, and `received_at`. A night begins with `SESSION_START` at sequence 1 and ends with `SESSION_END`. Use a fresh session ID for each run and timestamps with the Dhaka offset `+06:00`. Money decisions include the reason codes, matched rule IDs, actions, available balance, and explanation. Events that reach the rule engine also return the relevant built-in and historical facts.

See the full request example, event fields, response shapes, and error codes in the [API reference](docs/API.md).

## How it works

```mermaid
flowchart LR
    HTTP["Validate event"] --> SEQ["Sequence and deduplicate per night"]
    SEQ --> ROUTE{"Event type"}
    ROUTE -->|"Start or rules update"| COMPILE["Compile English rules into a typed AST"]
    ROUTE -->|"Money event"| BANK["Check account and apply decision"]
    ROUTE -->|"Other event"| ACK["Acknowledge and apply any verdict"]
    BANK <-->|"Eligible outgoing payments"| RULES["Evaluate rules against session facts"]
    COMPILE --> COMMIT["Commit outcome and cache response"]
    BANK --> COMMIT
    ACK --> COMMIT
```

- **Banking and delivery.** Each night has its own balances, holds, fraud payees, history, rules, and response cache. The sequencer buffers future events, skips missing slots after the configured wait, and replays duplicate responses without repeating effects. [Banking engine](docs/BANKING_STATUS.md)
- **Rules.** The built-in compiler converts enabled rules into a typed syntax tree and installs the ruleset atomically. An optional, validated model fallback runs only during compilation. A failed start uses its configured default, and a failed update keeps the prior active rules. Payment evaluation is deterministic and makes zero model calls. [Rule engine](docs/T2_HANDOFF.md)
- **Facts.** The evaluator looks up 36 event paths, 8 built-in facts, and 49 history features. Rolling windows use event time and include processed attempts such as declines and holds. [Feature engine](docs/T3_HANDOFF.md)

| Path | What it contains |
| --- | --- |
| [`app/`](app/) | FastAPI service, validation, sequencing, ledger, rules, and fact registry |
| [`tests/`](tests/) | Banking, rule, feature, and integration regression coverage |
| [`scripts/`](scripts/) | Night 0 replay, concurrency checks, integration audit, and registry audit |
| [`docs/`](docs/) | API reference, component notes, verification evidence, and deployment instructions |

## Verification

```sh
python -m pytest -q
python scripts/bench_features.py
```

| Check | Verified result |
| --- | --- |
| Test suite | 924 passed with no provider credentials and mocked provider tests |
| Local HTTP replay | All 7 Night 0 deliveries passed in each of 3 runs |
| Local HTTP integration audit | 39 passed, including 16 concurrent Night 0 sessions |
| Concurrent debit burst | 30 requests, 20 approvals and 10 declines, with balances applied in sequence |
| Keyword audit | 49/49 history features, 8/8 built-ins, and 36/36 event paths matched |
| Independent reliability audit | Night 0 328/328 checks over HTTP; 230 random nights, 50,466/50,466 checks against a separate reference model; 377/377 attack checks; 171,000/171,000 feature comparisons; no request over 8 s. [Report](docs/FINAL_RELIABILITY_AUDIT.md) |

The [verification record](docs/INTEGRATION_AUDIT.md) includes the exact commands and test conditions.

## Deployment and scope

Run a single worker and one instance behind public HTTPS. Sessions live in process memory, so a restart loses active state and stored responses. The built-in rule compiler works without credentials. The [deployment guide](docs/DEPLOY_NOTES.md) covers optional model configuration, hosted smoke tests, and submission requirements.

To turn on the compile-time model fallback, set these in the host's secret store (placeholders in [`.env.example`](.env.example)): `NIGHT_WATCH_LLM=1`, `NIGHT_WATCH_LLM_PROVIDER=openai`, `NIGHT_WATCH_LLM_MODEL=gpt-4.1-mini` and `OPENAI_API_KEY`. `requirements.txt` installs the tested `openai` SDK. Without these the built-in reader handles the desk's standard wording on its own.

When several rules match, the strictest decision wins. The first analyst verdict settles an open hold. These are implementation choices for cases the supplied material leaves open. See [integration notes](docs/INTEGRATION_ISSUES.md) for the complete list and compiler limitations.

## Team and references

| Contributor | Workstream |
| --- | --- |
| Tayeb | Banking API, sequencing, session state, and ledger |
| Samprity Haque | Natural-language compiler, rule evaluator, and optional model fallback |
| Syed Mohammed Sazid Ullah | Fact registry, feature engine, and replay tooling |

Development used Codex and GitHub Copilot for banking implementation and verification, and Claude for feature-engine implementation and review, and for the rule compiler, evaluator, model fallback and their tests. The optional compile-time fallback calls OpenAI `gpt-4.1-mini`. [Banking worklist](TAYEB_WORKLIST.md) · [Feature-engine handoff](docs/T3_HANDOFF.md)

[Problem Statement](Night_Watch_Problem_Statement.pdf) · [Rule Language](Night_Watch_Rule_Language.pdf) · [Official Night 0 fixture](Night_Watch_Night_0.json) · [MIT License](LICENSE)
