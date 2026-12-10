# Deployment and submission

[Project home](../README.md) · [Verification results](QA_FINAL_REPORT.md) · [Official requirements, Problem Statement §§4, 12–13](../Night_Watch_Problem_Statement.pdf)

## Runtime

Use Python 3.12, one Uvicorn worker, and one running instance. All night state and cached responses live in the worker's memory. A restart loses them, and multiple workers or replicas would divide state between processes. Disable automatic reloads, redeploys, and scale-to-zero during evaluation. Configure public HTTPS at the host or its reverse proxy.

| Setting | Value |
| --- | --- |
| Build command | `python -m pip install -r requirements.txt` |
| Start command (POSIX shell) | `python -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --workers 1` |
| Health check | `GET /health` returns status 200 with `{"status":"ok"}` |
| Instance configuration | One instance with continuous uptime for the evaluation window |
| Grader timing | Health readiness within 90 seconds of the first call, and each `/decide` response within 8 seconds |

The host normally provides `PORT`. For a manual deployment, set it to the port the proxy forwards to. The verified install uses [`requirements.txt`](../requirements.txt). The [package metadata](../pyproject.toml) uses the same direct pins.

## Optional compile-time model

The compiler reads the desk's standard wording locally. The standard build installs the OpenAI SDK. Provider credentials allow the compiler to use a model for rules it cannot fully interpret. Set `NIGHT_WATCH_LLM=0` to use only the built-in compiler.

| Variable | Value |
| --- | --- |
| `NIGHT_WATCH_LLM` | Defaults to `1`. Set to `0` to disable fallback even when credentials are present. |
| `NIGHT_WATCH_LLM_PROVIDER` | Defaults to `openai`. |
| `NIGHT_WATCH_LLM_MODEL` | Overrides the provider's default. OpenAI defaults to `gpt-4.1-mini`. |
| `OPENAI_API_KEY` | Set through the host's secret store. |
| `NIGHT_WATCH_COMPILE_BUDGET` | Optional compiler budget in seconds. Default `4.5`. |
| `NIGHT_WATCH_LLM_CONCURRENCY` | Optional cap on parallel provider calls per event loop. Default `8`. |
| `NIGHT_WATCH_LLM_MAX_TOKENS` | Optional OpenAI completion-token cap. Default `4096`. |
| `NIGHT_WATCH_LLM_REASONING_EFFORT` | Optional provider setting for a compatible reasoning model. Leave unset for the tested model. |

For Anthropic, install the `anthropic` SDK, set `NIGHT_WATCH_LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY`, and set `NIGHT_WATCH_LLM_MODEL` to override the default model. The recorded live provider evaluation used OpenAI. Keep credentials in the process environment or host secret store. The service reads the process environment directly. With missing credentials, a missing SDK, or fallback disabled, the built-in reader handles compilation on its own. [Environment example](../.env.example)

Model calls can occur at session start or rules update. The health route and payment evaluator work independently of the provider. See [compilation and failure behavior](T2_HANDOFF.md) and the [earlier live evaluation](QA_FINAL_REPORT.md#earlier-verification).

## Smoke test the public host

Set `BASE_URL` to the deployed HTTPS base URL without a trailing slash. The earlier hosted check used [Night Watch on Render](https://night-watch-lujh.onrender.com). Before the submission lock, confirm the deployed revision includes the winning-reason and duplicate-delivery fixes, then run these commands from outside the deployment environment.

```sh
curl -fsS "$BASE_URL/health"
python scripts/replay_night0.py "$BASE_URL" Night_Watch_Night_0.json --health --runs 3
python scripts/burst_test.py "$BASE_URL"
```

Expect HTTP 200 with `{"status":"ok"}`, seven passing deliveries in each replay, and a passing 30-request burst. The replay and burst create their own sessions. If enabling the fallback, verify the host settings with a rule that exercises the model path. The recorded Render free plan can sleep when idle, and a worker restart loses in-memory sessions. [Hosted evidence](QA_FINAL_REPORT.md#earlier-verification)

## Submission checklist

The Problem Statement calls for the service base URL, a public repository or organizer access to a private repository, and an explanation video. For this round the submission lock is **10 December 2026 at 22:00 Bangladesh time (UTC+06:00)**. The evaluation window ends **12 December 2026 at 22:00 Bangladesh time**. The Problem Statement prohibits commits and redeploys after the lock.

- [ ] Confirm the submission revision is deployed and record its HTTPS base URL and Git commit.
- [ ] Run the public smoke checks against that revision and record the results.
- [ ] Confirm that the organizer can access the submitted repository. [GitHub repository](https://github.com/md-sazid9089/BYTECITY_AIHackathon_RUET_CSEFEST_2K27)
- [ ] Record an explanation video. Show the health response, the out-of-order Night 0 wave, and the sequence 6 decision, facts, and balance. Explain how rules are compiled and how a hold affects available balance.
- [ ] Submit the three links through the organizer's form and confirm receipt.
- [ ] Keep the running instance available for the evaluation window.

The earlier hosted verification recorded deployment `3b2a6e2` with automatic deploys disabled. The local submission checks include application commit `6bdb9a0`. The deployed submission revision, organizer access, explanation video, and form receipt still need confirmation. [Verification report](QA_FINAL_REPORT.md)
