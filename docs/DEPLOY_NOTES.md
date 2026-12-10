# Deployment and submission

[Project home](../README.md) · [Verification results](INTEGRATION_AUDIT.md) · [Official requirements, Problem Statement §§4, 12–13](../Night_Watch_Problem_Statement.pdf)

## Runtime

Use Python 3.12, one Uvicorn worker, and one running instance. All night state and cached responses live in the worker's memory. A restart loses them, and multiple workers or replicas would divide state between processes. Disable automatic reloads, redeploys, and scale-to-zero during evaluation. Configure public HTTPS at the host or its reverse proxy.

| Setting | Value |
| --- | --- |
| Build command | `python -m pip install -r requirements.txt` |
| Start command (POSIX shell) | `python -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --workers 1` |
| Health check | `GET /health` returns status 200 with `{"status":"ok"}` |
| Instance configuration | One instance with continuous uptime for the evaluation window |
| Grader timing | Health readiness within 90 seconds of the first call, and each `/decide` response within 8 seconds |

The host normally provides `PORT`. For a manual deployment, set it to the port the proxy forwards to. The verified install uses [`requirements.txt`](../requirements.txt). The [package metadata](../pyproject.toml) declares a different set of versions.

## Optional compile-time model

The compiler reads the desk's standard wording locally. The model fallback is opt-in, and the standard build installs the OpenAI SDK. Set the following environment variables to use OpenAI for rules that the local parser cannot fully interpret.

| Variable | Value |
| --- | --- |
| `NIGHT_WATCH_LLM` | Set to `1` to enable fallback. |
| `NIGHT_WATCH_LLM_PROVIDER` | Set to `openai`. Provider selection defaults to Anthropic. |
| `NIGHT_WATCH_LLM_MODEL` | Set explicitly for OpenAI. The recorded live tests used `gpt-4.1-mini`. |
| `OPENAI_API_KEY` | Set through the host's secret store. |
| `NIGHT_WATCH_COMPILE_BUDGET` | Optional compiler budget in seconds. Default `4.5`. |
| `NIGHT_WATCH_LLM_CONCURRENCY` | Optional cap on parallel provider calls per event loop. Default `8`. |
| `NIGHT_WATCH_LLM_MAX_TOKENS` | Optional OpenAI completion-token cap. Default `4096`. |
| `NIGHT_WATCH_LLM_REASONING_EFFORT` | Optional provider setting for a compatible reasoning model. Leave unset for the tested model. |

For Anthropic, install the `anthropic` SDK, set `NIGHT_WATCH_LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY`, and configure `NIGHT_WATCH_LLM_MODEL` if overriding the application's default. The recorded live provider evaluation used OpenAI. Keep credentials in the process environment or host secret store. The service does not load a repository `.env` automatically. `.env` is git-ignored; [`.env.example`](../.env.example) lists the variables with placeholders. If `openai` is not installed, or any of the first four variables is missing, the fallback stays off without an error and only the built-in reader runs, so check one fallback compile on the host (see below).

Model calls can occur at session start or rules update. The health route and payment evaluator work independently of the provider. Read the [rule engine handoff](T2_HANDOFF.md) for the failure behavior and [live evaluation](RULES_STATUS.md) for prior results.

## Smoke test the public host

Set `BASE_URL` to the deployed HTTPS base URL without a trailing slash. Run the following from outside the deployment environment before the contest freeze.

```sh
curl -fsS "$BASE_URL/health"
python scripts/replay_night0.py "$BASE_URL" Night_Watch_Night_0.json --health --runs 3
python scripts/burst_test.py "$BASE_URL"
```

Expect the exact healthy status and body, seven passing deliveries in each replay, and a passing 30-request burst. The replay and burst create their own sessions. If enabling the fallback, also check that deployment credentials and the selected model are configured, and test one compile that actually exercises the fallback before freezing the release.

## Submission checklist

The Problem Statement calls for the service base URL, a public repository or organizer access to a private repository, and an explanation video. For this round the submission lock is **10 December 2026 at 22:00 Bangladesh time (UTC+06:00)**. The evaluation window ends **12 December 2026 at 22:00 Bangladesh time**. The Problem Statement prohibits commits and redeploys after the lock.

- [ ] Record the deployed HTTPS base URL and the Git commit running there.
- [ ] Run the public smoke checks and record the results.
- [ ] Confirm that the organizer can access the submitted repository. [GitHub repository](https://github.com/md-sazid9089/BYTECITY_AIHackathon_RUET_CSEFEST_2K27)
- [ ] Record an explanation video. Show the health response, the out-of-order Night 0 wave, and the sequence 6 decision, facts, and balance. Explain how rules are compiled and how a hold affects available balance.
- [ ] Submit the three links through the organizer's form and confirm receipt.
- [ ] Keep the running instance available for the evaluation window.

Local checks are recorded in the [verification report](INTEGRATION_AUDIT.md). The hosted URL, organizer access, explanation video, and form receipt are unverified in this repository. GitHub currently reports the repository as private.
