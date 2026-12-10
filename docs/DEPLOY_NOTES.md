# Night Watch — Deploy notes

**Owner of deploy itself**: lead (not T3). This file captures the exact runtime contract T3 relies on so that whoever boots the service can get it right first try.

## Start command

```bash
uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1
```

- **One worker** — the service keeps session state in memory (handoff §2.1). Multiple workers would split sessions across processes and break ordering/ledger/duplicate-response-cache.
- **Bind `0.0.0.0`** so the platform's reverse proxy can reach it; never `127.0.0.1` in production.
- **Use the platform's `$PORT`**. Don't hard-code 8000 in the start command.
- Do **not** pass `--reload`. Do **not** pass `--workers N` for `N>1`.

## Health

| Property | Value |
|---|---|
| Path | `/health` |
| Method | `GET` |
| Expected status | `200` |
| Expected body | `{"status":"ok"}` |

`/health` must not depend on compiled rules, session state, or the LLM compiler fallback. It needs to answer within the platform's health-check timeout even during a cold start (PS allows up to 90 s before the first night begins).

## Region and plan

- **Region**: Singapore (closest common cloud region to Bangladesh for the grader on AWS/Render).
- **Plan**: starter (always-on; no idle sleep). Rulebook 10.2 and PS §4 both forbid an idle-sleep sleeping host.

## Process guarantees we rely on

- **Single process, no auto-restart in the middle of the night** if avoidable. Session state in memory is lost on restart.
- **No auto-redeploy from `main` after freeze** (22:00 Bangladesh time). Pin the artifact; disable repo-triggered redeploys for the 48-hour evaluation window (PS §§4, 12).
- **No scheduled rebuilds / dependency refresh** during evaluation.

## Env vars

- `PORT` — provided by the platform.
- `PYTHONUNBUFFERED=1` — recommended for log flushing.
- Any LLM key T2 uses for the compiler fallback (**never committed**, never logged, never put in `README.md` or `.env` in Git). T2 owns this list.

## Reproducible install

```bash
pip install -r requirements.txt
```

Pins live in `requirements.txt` at the repo root; T3 added the minimum pins for what we actually import. T1/T2 may add theirs; **please don't unpin ours**.

## Pre-freeze smoke sequence (run from an external host)

```bash
# 1. Health
curl -sS https://<base-url>/health
# -> {"status":"ok"}

# 2. Full Night-0 replay, 3 runs, fresh session_id each time
python scripts/replay_night0.py https://<base-url> docs/Night_Watch_Night_0.json --health --runs 3

# 3. Concurrency: 30 overlapping TRANSFERs on one 100000-balance account
python scripts/burst_test.py https://<base-url>
```

All three should pass before submission. If replay fails on a specific seq, the script already prints the per-seq diff; triage with `docs/INTEGRATION_ISSUES.md`.
