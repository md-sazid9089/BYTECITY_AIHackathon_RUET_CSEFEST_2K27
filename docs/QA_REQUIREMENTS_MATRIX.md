# Night Watch QA requirements matrix

Candidate application and test revision **88fc20735a42989d3204cc276a5f5a3c44ca83b0**. Local evidence is from the clean production dependency install. The public observations predate the corrected deployment. [Final audit](QA_FINAL_REPORT.md)

## HTTP, sequencing and ledger

| Requirement | Executed evidence | Result |
| --- | --- | --- |
| Correct response schema, status, reason order, matches, actions, balance and typed facts | Official Night 0 replay and HTTP audit. Exact money-body assertions in release oracle | Pass locally and in sampled public replay |
| 15 event shapes, invalid fields, account ownership and same-night target | Banking validation suite, HTTP audit and a valid retry at the rejected sequence | Pass on candidate |
| INTERNAL recipient differs from sender | Problem Statement §7.4. Money, retry, history and duplicate checked through real app | Pass on candidate. Public service failed before rollout |
| Ordered waves, simultaneous nights, pending and completed duplicates | 16 simultaneous isolated nights, 30-request burst, consecutive-gap suite, real HTTP pending duplicate and conflict probe | Pass locally and in sampled public checks |
| Malformed, missing or invalid data, unknown session, account and type, payload mismatch and stale seq | Validation suite and exact HTTP 400/409 bodies, plus corrected same-seq retry | Pass on candidate. Public checks passed except the invalid self-target |
| Debit, reservation and INTERNAL credit, balance conservation | Banking suite and exact HTTP balances. Approved transfer credits immediately, LEGIT credits once, FRAUD releases once | Pass for distinct accounts |
| Funds and freeze precede rules, incoming credits and hold capacity | Banking ledger suite and HTTP audit. Frozen beats insufficient funds. Capacity override preserves matches | Pass on candidate |
| Repeated or conflicting verdicts and confirmed fraud fact | Banking ledger and history suite. Public and local real HTTP repeated LEGIT verified both balances | Pass on candidate. Money settles once |

[Problem Statement §§6–10](../Night_Watch_Problem_Statement.pdf) · [Release oracles](../tests/banking/test_release_oracles.py) · [Banking ledger tests](../tests/banking/test_ledger.py) · [HTTP audit](../scripts/audit_integration.py)

## Compiler, evaluator and features

| Requirement | Executed evidence | Result |
| --- | --- | --- |
| All official keyword meanings | Registry audit verified 49 features, 8 built-ins and 36 event paths against RL §2. Compiler suite checked exact fact, operator, operand and outcome for each meaning in both sentence shapes | Pass for all 93 |
| Novel English, free wording, nested ALL/ANY/NOT, outcome order and stop | Held-out and compiler suites plus 18 independent HTTP rule-oracle cases around amount 500, overlapping rules and missing or case-insensitive memo values | Pass for tested wording. General paraphrase coverage remains open |
| Strict operators and missing values | Operator truth tables, 2,000 seeded AST/facts comparisons against an independent evaluator, mixed-type inequality in the HTTP oracle | Pass |
| Unknown concepts remain missing | Tests for unlisted windows, different keys, changed current-inclusion semantics and non-current balances. Real HTTP missing-fact rule drives a match without echoing a fabricated fact | Pass for tested concepts |
| Feature history and all six INC variants | Feature suite checks qualifiers, inclusive time boundary, distinct counts and wrong-current-type cases. HTTP oracle verifies prior declines survive update, duplicate and invalid deliveries stay out of history, and current amount enters sum once | Pass |
| Ignore disabled rules, stable priority and Unicode tie order, stop and complete fact echo | Evaluator and lifecycle suites plus official replay and HTTP multi-match oracle | Pass. Outcome and reason aggregation policy remains provisional |
| Failure and atomic ruleset replacement | Real failed RULES_UPDATE returns cached 422, consumes seq and keeps prior rules. Same-version valid replacement reads pre-update history. Failed-start default verified locally and remotely | Pass in exercised cases |
| Optional OpenAI transport | 20 tests use the actual pinned SDK with a mock transport. Live network and Render secret configuration were unavailable | Offline pass. Live provider unverified |

[Rule Language §§1–2](../Night_Watch_Rule_Language.pdf) · [Keyword compiler tests](../tests/rules/test_keyword_coverage.py) · [Evaluator oracle](../tests/rules/test_property_based.py) · [Feature audit tests](../tests/features/test_spec_audit.py)

## Release and submission

| Requirement | Evidence | Result |
| --- | --- | --- |
| Clean, reproducible production install | All direct pins found on PyPI. Clean requirements install, pip check, package metadata preparation and 966 pytest passes | Pass locally |
| HTTPS health within 90 s, /decide within 8 s | Warm public health 155 ms, replay max 412.1 ms, 30-request burst max 450.0 ms, gap probe 1.585 s | Sampled pass. Cold start and uptime remain unverified |
| Final artifact matches GitHub main | 21:35 BDT, Render API: live deploy **3b2a6e2**, the GitHub main HEAD. 946 local tests pass on 3b2a6e2. Public INTERNAL self-target returns exact 400 INVALID_FIELD, does not consume the sequence and leaves the balance unchanged | Pass |
| Render versions, runtime configuration, resources and freeze | Render API: build `pip install -r requirements.txt`, start `uvicorn … --workers 1`, 1 instance, Singapore, health check /health, OPENAI_API_KEY and NIGHT_WATCH_LLM* present (names only checked), **Auto-Deploy set to Off at 21:40 BDT**. Plan is **free**: idle spin-down risks cold starts over 8 s and loss of in-memory sessions during evaluation | Pass, with free-plan risk |
| Submission package and availability | Public HTTPS reachable. Repository private. Organizer access, video, form receipt and service continuity through the evaluation window lack evidence | Unverified |

[Problem Statement §§12–13](../Night_Watch_Problem_Statement.pdf) · [Deploy notes](DEPLOY_NOTES.md)
