# Night Watch final release audit

**CONDITIONAL GO at the final production check (21:45 BDT).** Render's live deploy is **3b2a6e2**, the GitHub main HEAD, and it now rejects the INTERNAL self-transfer with exact 400 INVALID_FIELD. The remaining condition is the free hosting plan: an idle spin-down can make the first request exceed 8 s and drops in-memory sessions. [Public health endpoint](https://night-watch-lujh.onrender.com/health)

## Final production verification, 21:35–21:45 BDT

| Check | Result on 3b2a6e2 |
| --- | --- |
| Render live deploy SHA | **3b2a6e2**, equal to origin/main HEAD |
| Render configuration | Build `pip install -r requirements.txt`, start `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`, 1 instance, Singapore, /health check, OPENAI_API_KEY and NIGHT_WATCH_LLM* present (names only). **Auto-Deploy set to Off** at 21:40 BDT, so later pushes to main no longer redeploy |
| Full local pytest at 3b2a6e2 | **946 passed** (excludes the 20 offline OpenAI SDK tests and live provider tests) |
| Public Night 0 replay | **2/2 fresh sessions PASS**, every status, decision, reason, matched rule, action, balance and fact. Slowest delivery 1.89 s (RULES_UPDATE) |
| Public 30-request burst | **PASS**: 20 APPROVE, 10 INSUFFICIENT_FUNDS, no negative balance, slowest 1.73 s |
| Public integration audit | **36/37**. The one failure is the harness bound `elapsed < 2.5 s` on the gap check, which assumes localhost. Two direct probes: 200 with balance 99,800 after 1.75 s and 2.39 s (1.5 s gap plus 0.7–0.8 s round trip), then late seq 3 returned 409 STALE_SEQ. Behavior correct |
| Public INTERNAL self-target | **400 INVALID_FIELD**. The same seq then accepted a valid transfer, balance 5,000 → 4,999. No ledger change from the rejected request |
| HTTPS /health | 200 `{"status":"ok"}` |

Open risk: the service is on Render's **free** plan. After about 15 minutes without traffic it sleeps. Waking can take well over the 8 s limit, and sessions held in memory are lost. Moving to a paid instance removes both risks and needs the account owner's billing. The other release gates below are unchanged.

## Source and artifact

- Audited application, dependencies and tests at **88fc20735a42989d3204cc276a5f5a3c44ca83b0**. This report accompanies that revision. The audit began on GitHub main **f0efc3e9b87b6e88a4bb2ebe11b5032dc52e2408**.
- T1's integration commit **1385081** is on main and has the same Git tree as split tip **511cd5c**. The older T1 contract commit **ba673cb** has equivalent contract contents on main. T2 tip **0570efa** and T3 tip **94fc552** are on main. **21ff761** is an ancestor and both QA document blobs matched that commit at audit start.
- The reflog showed prior branch switching. The audit ran in an isolated worktree and preserved five uncommitted changes in the original main checkout. Main advanced seven commits to 214c45b during verification. The candidate incorporates them and the combined suite was rerun.
- The deployed SHA is now verified from the Render API, above. Installed package versions on Render were not read directly. Render builds from the pinned requirements.txt, which passed in a clean local install.

## Repairs

| Finding | Verified behavior and correction |
| --- | --- |
| T1-F1, high on live service | Problem Statement §7.4 requires another account as the INTERNAL recipient. The initial main and public service accepted a same-account transfer. Approval replaced the sender debit with a credit on the same balance entry. The candidate returns exact **400 INVALID_FIELD**. The regression sends the invalid request twice, retries a valid INTERNAL transfer with the same sequence, and verifies both balances, duplicate bytes and the history sum. No authoritative contrary clarification was available. |
| Compiler, high | The lawful phrase “available funds on the account” read as missing, which dropped matches and could turn HOLD into APPROVE. The candidate reads the pre-event available balance and passes 18 end-to-end cases across amount boundaries, rails, null and case-insensitive memo values, and nested NOT/EITHER. |
| Compiler, high | Six unsupported fact descriptions matched real facts, including a different history key, a different current-inclusion flag and projected or minimum balances. They now read as missing. The regressions preserve exact mappings for supported variants. |
| Dependencies | The QA merge removed the OpenAI SDK from requirements.txt, and the 904-pass baseline skipped the SDK test module. Both integration lines restored **openai 3.66.0**. The merged package manifests agree on all seven direct pins, including the runtime httpx2 pin. The offline SDK tests are mandatory. Both cited httpx2 versions exist. The clean install verified **2.18.1**, so that existing pin was retained. |

[Problem Statement §§7.4, 8.4, 10.2](../Night_Watch_Problem_Statement.pdf) · [Rule Language §§1.4–1.7](../Night_Watch_Rule_Language.pdf) · [Requirement evidence](QA_REQUIREMENTS_MATRIX.md)

The concurrent teammate changes also added validated boundaries for nonnegative configuration and customer fields, positive verdict references, and eight regression cases for city-or-district wording and time windows set off by commas.

## Executed results

| Check | Corrected candidate, local | Public service before corrected deployment |
| --- | --- | --- |
| Full pytest | **966 passed, 0 skipped**. Banking 141, rules 669, features 156 | — |
| HTTP integration audit | **39/39** | **39/39** |
| Official Night 0 replay | **21/21** deliveries over 3 fresh sessions | **21/21** deliveries over 3 fresh sessions |
| 30 concurrent transfers | 20 APPROVE, 10 INSUFFICIENT_FUNDS, exact sequence balances. Slowest **55.6 ms** | Same results. Slowest **450.0 ms** |
| Gap, pending duplicate, conflicting duplicate and repeat LEGIT | Exact response bytes and balances, **1.502 s** across the gap | Same checks passed, **1.585 s** |
| INTERNAL self-target | Exact **400 INVALID_FIELD**, no ledger, sequence or history change | **Failed**, 200 APPROVE with a +40 balance change |
| HTTPS health | Local HTTP 200 with exact body | HTTPS 200 with exact body and certificate verification, **155 ms** warm |

Night 0 included the concurrent [4, 3] wave. Sequence 6 returned **HOLD**, reason **ACCOUNT_TAKEOVER**, matched **R-ATO-03**, no actions and balance **65,000**. Its exact facts were SIM swap 15 minutes ago, new payee true, 0 earlier outgoing payments in 10 minutes and 2 failed logins in 45 minutes. The highest replay latency was 56.6 ms local and 412.1 ms public. These are sampled warm measurements against the 8 s request limit. The feature benchmark averaged **3.08 ms** across all 49 feature calls with 2,000 synthetic historical events and 50 accounts. [Official fixture](../Night_Watch_Night_0.json)

The exact dependency install used a fresh Windows Python 3.12.9 environment, pip install -r requirements.txt and a clean pip check. Direct versions were FastAPI 0.121.2, Uvicorn 0.38.0 with standard extras, httpx 0.28.1, httpx2 2.18.1, OpenAI 3.66.0, pytest 9.1.1 and pytest-asyncio 1.4.0. The one test warning was a Starlette/AnyIO deprecation. The 20 OpenAI SDK tests used an in-process transport. No live provider credential was available for this audit.

## Interpretations and release gates

- Runtime cases verify all **93** official meanings compile in two desk-style sentence shapes. Held-out, nested and differential tests add coverage. Arbitrary new paraphrases and the live provider path remain unverified. Compilation can fail with 422 on unsupported translation, and the optional fallback is bounded by the request deadline.
- The published documents leave multiple-match outcome and reason aggregation underspecified. The implementation takes the most severe matched decision, keeps first occurrences of non-NONE reasons in evaluation order, and stops on a matching stop rule. Consecutive gaps advance to the lowest buffered sequence. Duplicate identity uses structural JSON including received_at. Repeated or conflicting verdicts settle funds at most once. A later FRAUD verdict on an earlier transfer can still mark its payee. No official clarification was found for these interpretations. The companion Participant Guidelines were unavailable.
- Confirm from Render the live SHA, installed packages, start command, one worker and one instance, resource plan, secret configuration by presence only, and Auto-Deploy Off. Then repeat the public regressions on that exact SHA. Cold-start readiness and continuity through the 48-hour evaluation window are unverified.
- GitHub reports the repository is private. Organizer access, explanation video and submission receipt are unverified. Submission lock is **10 December 2026, 22:00 BDT**. Evaluation ends **12 December 2026, 22:00 BDT**. [Problem Statement §§12–13](../Night_Watch_Problem_Statement.pdf)
