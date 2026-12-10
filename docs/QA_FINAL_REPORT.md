# Night Watch final release audit

**NO GO at the last production check.** The corrected candidate passed local regression. The public service passed Night 0 and the integration suite, but it accepted an invalid INTERNAL self-transfer and raised the available balance from 5,000 to 5,040. The Render owner must deploy the corrected artifact before lock and confirm the live SHA and configuration. [Public health endpoint](https://night-watch-lujh.onrender.com/health)

## Source and artifact

- Audited application, dependencies and tests at **88fc20735a42989d3204cc276a5f5a3c44ca83b0**. This report accompanies that revision. The audit began on GitHub main **f0efc3e9b87b6e88a4bb2ebe11b5032dc52e2408**.
- T1's integration commit **1385081** is on main and has the same Git tree as split tip **511cd5c**. The older T1 contract commit **ba673cb** has equivalent contract contents on main. T2 tip **0570efa** and T3 tip **94fc552** are on main. **21ff761** is an ancestor and both QA document blobs matched that commit at audit start.
- The reflog showed prior branch switching. The audit ran in an isolated worktree and preserved five uncommitted changes in the original main checkout. Main advanced seven commits to 214c45b during verification. The candidate incorporates them and the combined suite was rerun.
- **Actual deployed SHA and installed dependencies remain unverified.** Public HTTP establishes behavior only. The service is in a teammate's Render account. The previous report's deployed SHA is historical.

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
