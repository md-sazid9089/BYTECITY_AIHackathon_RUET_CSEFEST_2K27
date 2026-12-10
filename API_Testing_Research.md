
# BYTE CITY AI HACKATHON
# MISSION 01 — MASTER COMPETITION PLAYBOOK

> Historical QA research. For submission timing and the verification procedure for this checkout, use the [deployment guide](docs/DEPLOY_NOTES.md) and [local verification](docs/INTEGRATION_AUDIT.md). See the [Problem Statement](Night_Watch_Problem_Statement.pdf) for the released Mission 01 requirements.

**Event:** RUET CSE Fest 2K27  
**Round:** Mission 01 — Online Preliminary  
**Competition date:** December 10, 2026  
**Competition time:** 6:00 PM – 10:00 PM Bangladesh Time (UTC+6)  
**Duration:** 4 hours  
**Team size:** 2–4 members  
**Deployment preservation deadline:** December 14, 2026, 10:00 PM  
**Document version:** 1.0 — Consolidated Research and Testing Playbook  
**Audience:** Registered team members  

---

# TABLE OF CONTENTS

1. Executive Summary
2. Official Competition Rules
3. Competition Intelligence and Historical Research
4. Potential Problem Categories
5. Algorithm Preparation and Selection
6. Technology Stack Selection
7. Hosting and Infrastructure
8. Legal Pre-Competition Preparation
9. Team Roles and Responsibilities
10. Four-Hour Execution Strategy
11. Requirements Engineering
12. Architecture and Implementation Strategy
13. Complete Testing Taxonomy
14. API Contract and HTTP Testing
15. Domain-Specific Edge Cases
16. Advanced Algorithm Verification
17. Hidden-Test Preparation
18. Performance and Resource Testing
19. Reliability, Concurrency and Recovery
20. Security and Privacy
21. AI-Specific Testing
22. Test Data and Regression Management
23. Independent AI-Agent Workflow
24. AI-Agent Task Instructions
25. Code Review and Defect Management
26. Deployment and Production Verification
27. Submission and Deployment Freeze
28. 96-Hour Availability Strategy
29. Risk Register
30. Internal Readiness Scorecard
31. Final Go/No-Go Checklist
32. Emergency and Contingency Strategy
33. Evidence Gaps and Organizer Clarifications
34. References
35. Final Operating Principles

---

# 1. EXECUTIVE SUMMARY

## 1.1 Our objective

Our objective is to maximize legitimate automated evaluation performance
and qualify for Mission 02 by delivering:

- An exactly specification-compliant API.
- Correct business logic and algorithms.
- Comprehensive handling of valid and invalid inputs.
- Strong performance on maximum-size and adversarial valid inputs.
- Deterministic behavior wherever required.
- A reliable, publicly accessible HTTPS deployment.
- A reproducible and rule-compliant GitHub repository.
- An unchanged deployment throughout the evaluation period.

We are not trying to predict or access the organizer's hidden tests.

We are trying to implement the specification so thoroughly that legitimate
hidden tests do not expose overlooked requirements.

## 1.2 The most important strategic insight

Mission 01 is fundamentally an automated backend engineering competition.

The grader evaluates observable HTTP behavior.

It does not reward unnecessary:

- Frontend interfaces.
- Attractive dashboards.
- Complex architecture.
- Microservices.
- Elaborate authentication systems.
- Databases that are not required.
- AI integrations that do not improve specified behavior.

The actual problem statement overrides all recommendations in this document.

## 1.3 Priority hierarchy

Our operational priority is:

1. Competition rule compliance.
2. Exact API contract correctness.
3. Business logic and algorithm correctness.
4. Boundary and error handling.
5. Production availability.
6. Worst-case performance.
7. Independent verification.
8. Submission reproducibility.
9. Earlier submission, once the solution is verified.

## 1.4 Non-negotiable engineering principles

- Correctness before optimization.
- Specification before assumptions.
- Independent tests before confidence.
- Simplicity before unnecessary architecture.
- Production verification before submission.
- Stable deployment before speculative improvements.
- Evidence before claims.

## 1.5 Recommended default strategy

If Python is our strongest shared language:

- Python.
- FastAPI.
- Uvicorn or our familiar ASGI deployment setup.
- pytest.
- HTTPX.
- Hypothesis when appropriate.
- coverage.py when useful.
- A familiar always-on VPS or paid managed hosting platform.
- GitHub.

These are conditional recommendations, not mandatory choices.

Do not learn an unfamiliar framework or infrastructure platform during the
competition unless the actual problem makes it necessary.

---

# 2. OFFICIAL COMPETITION RULES

## 2.1 Mission 01 overview

| Item | Official requirement |
|---|---|
| Round | Online preliminary |
| Date | December 10, 2026 |
| Start | 6:00 PM Bangladesh time |
| Deadline | 10:00 PM Bangladesh time |
| Duration | Four hours |
| Team size | 2–4 members |
| Problem release | Official competition channels |
| Evaluation | Automated HTTP API testing |
| Test categories | Public and hidden tests |
| Evaluation factors | Correctness, edge cases, error handling, response time |
| Hosting | Publicly accessible HTTPS |
| Health endpoint | GET /health must return HTTP 200 |
| Repository | GitHub |
| Repository creation | After problem reveal |
| Submission | Base URL, repository link, deployed commit hash |
| Qualification | Top 40 teams |
| Waitlist | Next 10 teams |
| First tie-breaker | More hidden tests passed |
| Second tie-breaker | Earlier submission |
| Deployment preservation | Until December 14, 2026, 10:00 PM |

Source: Official Byte City rulebook v1.0, especially pages 5–7.

Check official amendments before the round begins.

## 2.2 Mandatory submission components

- Public HTTPS base URL.
- GET /health returning HTTP 200.
- GitHub repository link.
- Exact deployed commit hash.
- README containing setup instructions.
- Technology stack information.
- AI coding assistant disclosure.
- Appropriate third-party credits.
- Repository access for organizers as instructed.

The rulebook does not establish a specific health response body beyond
HTTP 200. Follow the released specification if it adds one.

## 2.3 Code originality and preparation

The rulebook permits:

- Planning notes.
- Wireframes.
- Learning and reviewing algorithms.
- Familiarity with standard frameworks.
- Open-source libraries and frameworks.
- APIs, SDKs, models and datasets with appropriate credits.
- AI coding assistants with disclosure.

The rulebook prohibits pre-written project source code.

Therefore, do not prepare competition-specific:

- Starter repositories.
- API implementations.
- Reusable contest source trees.
- Health endpoint source.
- Validation middleware.
- Project Dockerfiles.
- Test implementations.
- Partial solutions.

Create the contest repository and write all project code only after
the official problem reveal.

This document is a planning and research artifact, not project source code.

## 2.4 AI usage

AI coding assistants are allowed.

However:

- AI assistance must be disclosed.
- Team members must understand submitted code.
- AI-generated outputs must be verified.
- AI must not be used to fabricate results.
- AI must not be used to access or manipulate hidden tests.
- AI must not facilitate prohibited outside-team collaboration.

The explicit requirement that AI be the core of the solution appears
under Mission 02 in rulebook v1.0.

Do not assume Mission 01 requires an LLM unless the released problem
statement says so.

## 2.5 Disqualification and zero-score risks

Never:

- Obtain unauthorized outside-team assistance.
- Share the live problem or solution with other teams.
- Fabricate or hard-code answers instead of implementing general logic.
- Attack, probe or disrupt the grader.
- Attack competition infrastructure.
- Interfere with other teams.
- Modify the deployment after the deadline.

If the service becomes unavailable during evaluation, remaining tests
may receive zero.

Changing the deployment after the deadline results in a zero score
under the official rulebook.

## 2.6 Official channels

- Event website: https://csefest.ruet.ac.bd/events/hackathon
- Facebook: https://www.facebook.com/ruetcsefest
- Festival email: csefest@cse.ruet.ac.bd

Official amendments take precedence over this playbook.

---

# 3. COMPETITION INTELLIGENCE AND HISTORICAL RESEARCH

## 3.1 Organizer and partner context

The event is organized by the Department of CSE, RUET.

Partners identified in the official material include:

- Pubali Bank PLC — presenting sponsor.
- Dynamic Solution Innovators Ltd. — silver sponsor.
- Poridhi.io — technical partner.
- GOTMYHOST — technical partner.
- RUET Computing Society — club partner.

The earlier research reported 603 registered teams at the time of its
official-site review.

That figure is a historical research snapshot, not a guaranteed current count.

No reliable evidence establishes that a sponsor determines the
unreleased problem domain.

Do not assume the problem will be financial because of Pubali Bank,
or cloud-related because of the technical partners.

No organizer-provided hosting credits should be assumed unless
officially announced.

## 3.2 Comparable competitions

| Competition | Problem characteristics | Preparation value |
|---|---|---|
| SUST CSE Carnival 2026 — QueueStorm Investigator | Hosted API, ticket analysis, transaction-related business rules | Schema correctness, classification, deterministic reasoning |
| BUP CSE Fest 2026 — GridWise | Energy optimization, constraints, scheduling, operator directives | Optimization, NLP extraction, feasibility |
| Rinha de Backend 2023 | CRUD/search under resource constraints | Database correctness and throughput |
| Rinha de Backend 2024 — Crébitos | Credit/debit transactions and balances | Atomicity, integer money, concurrency |
| Rinha de Backend 2025 | Payment processor routing | Dependency failures, retries, resilience |
| Rinha de Backend 2026 | Fraud detection and vector search | Retrieval, algorithms, resource constraints |
| Battlesnake | Hosted HTTP decision-making API | Exact responses, latency, state isolation |
| Twelve Dollar Server Challenge | Fixed API under server constraints | Correctness before benchmarking |
| Multicore Server Challenge | Multi-endpoint API conformance | Comprehensive contract verification |
| Juntos Somos Mais backend challenge | Data ingestion, transformation and querying | Normalization, pagination, filtering |

## 3.3 Evidence confidence

The SUST and BUP examples were identified primarily through
participant repositories.

They are useful analogs, but their provenance is weaker than
official organizer-owned problem archives.

Rinha and Battlesnake provide stronger public documentation
of their respective challenge formats.

None establishes that Byte City uses the same problem or grader.

## 3.4 Important historical lessons

Automated API competitions frequently expose defects involving:

- Incorrect field names.
- Incorrect HTTP statuses.
- Wrong JSON types.
- Unhandled invalid inputs.
- Incorrect sorting.
- Missing tie-breakers.
- Concurrency races.
- Incorrect financial arithmetic.
- Inefficient algorithms.
- Invalid assumptions about persistence.
- Slow or unavailable deployments.

The correct response is broad specification-driven preparation,
not attempting to guess the unreleased problem.

---

# 4. POTENTIAL PROBLEM CATEGORIES

The following are qualitative preparation priorities, not statistical
predictions about Mission 01.

| Category | Preparation value | Relevant techniques |
|---|---|---|
| Business rules | Very high | Decision tables, maps, sets |
| Validation | Very high | Schemas, boundary analysis |
| Data aggregation | Very high | Hash maps, grouping, prefix sums |
| Scheduling | High | Intervals, heaps, greedy, DP |
| Optimization | High | DP, flow, LP/MILP |
| Ranking | High | Sorting, comparators, stable ties |
| Matching | High | Bipartite matching, scoring |
| Text processing | High | Normalization, regex, parsing |
| Finance | Moderate–high | Integer/decimal arithmetic |
| Inventory | Moderate–high | State, capacity, transactions |
| Booking | Moderate | Interval overlap, concurrency |
| Graphs | Moderate | BFS, DFS, Dijkstra |
| Dependencies | Moderate | Topological sorting, cycle detection |
| Dates and time | Moderate | Standard datetime libraries |
| AI extraction | Conditional | Structured output, validation |
| Geospatial | Lower by current evidence | Distance calculations, spatial search |

## 4.1 Preparation rule

Revise general techniques.

Do not build a solution around a guessed domain.

Once the specification is released, discard irrelevant preparation
categories immediately.

---

# 5. ALGORITHM PREPARATION AND SELECTION

## 5.1 Core algorithm revision

### Highest priority

- Hash maps and hash sets.
- Frequency counting.
- Sorting and custom comparators.
- Stable tie-breaking.
- Binary search.
- Prefix and suffix sums.
- Sliding windows.
- Two pointers.
- Interval overlap.
- Queues and priority queues.
- Basic BFS and DFS.

### Second priority

- Dijkstra's algorithm.
- Topological sorting.
- Union-find.
- Dynamic programming.
- Sweep-line algorithms.
- Bipartite matching.
- Strongly connected components.
- Maximum flow and minimum-cost flow.

### Conditional

- Linear programming.
- Mixed-integer programming.
- Constraint programming.
- Edit distance.
- Advanced graph algorithms.
- Spatial search.
- Specialized string algorithms.
- ML inference and vector retrieval.

## 5.2 Algorithm selection procedure

After reveal:

1. Extract all input constraints.
2. Identify the objective and feasibility conditions.
3. Determine whether multiple correct outputs are allowed.
4. Determine exact tie-breaking requirements.
5. Derive a straightforward correct solution.
6. Calculate worst-case time and space complexity.
7. Compare faster alternatives if necessary.
8. Identify counterexamples to greedy assumptions.
9. Write a correctness argument.
10. Implement the simplest solution that meets the limits.
11. Verify against independent tests and oracles.
12. Benchmark worst-case valid inputs.

## 5.3 Complexity reference

| Complexity | General interpretation |
|---|---|
| O(1) | Constant work |
| O(log n) | Usually excellent for search |
| O(n) | Linear processing |
| O(n log n) | Often suitable for sorting-based solutions |
| O(n²) | May become expensive for large inputs |
| O(n³) | Usually limited to smaller instances |
| O(2ⁿ) | Only practical for small domains |
| O(n!) | Generally only suitable for tiny reference oracles |

Actual feasibility depends on language, constants, input shape,
hardware, memory and official response-time limits.

Do not rely on generic complexity thresholds alone.

## 5.4 Optimization rules

- Do not optimize unmeasured bottlenecks.
- Do not replace correct logic with an unverified heuristic.
- Do not introduce parallelism without understanding shared state.
- Do not assume that every optimization problem accepts approximate answers.
- Verify whether an optimal answer, feasible answer or canonical answer
  is required.

---

# 6. TECHNOLOGY STACK SELECTION

## 6.1 Backend framework comparison

| Framework | Advantages | Main risks |
|---|---|---|
| FastAPI | Rapid implementation, typing, Python algorithm ecosystem | Default validation errors, coercion, serialization |
| Flask | Minimal framework, explicit control | Manual validation, default HTML errors, JSON parsing behavior |
| Express | Familiar JavaScript ecosystem, flexibility | Middleware configuration, default errors |
| Fastify | Performance, JSON Schema support | Validation defaults, schema coercion |
| Go | Performance, low memory, deployment simplicity | More implementation effort for unfamiliar teams |
| Spring Boot | Mature ecosystem, strong tooling | Startup and configuration overhead |
| Rust/axum | Performance and type safety | Development time for non-experts |

## 6.2 Recommended decision

Use Python/FastAPI if:

- At least the core developers are comfortable with Python.
- The problem involves algorithms, data processing or optimization.
- The performance constraints are feasible.
- The team understands FastAPI validation behavior.

Use Node.js/TypeScript if:

- The team is materially faster in JavaScript or TypeScript.
- The problem primarily involves structured business logic.
- The framework's validation and serialization behavior is understood.

Use Go, Rust or Java only when existing expertise and problem
constraints justify the choice.

## 6.3 Framework-specific hidden-test risks

### FastAPI

- Default validation status may be HTTP 422.
- Pydantic may coerce values.
- Response models may filter fields.
- Default error structure may differ from the required structure.
- Trailing-slash redirects may occur.

### Flask

- JSON parsing may return HTTP 415 for an unsupported content type.
- Default errors may produce HTML.
- Manual validation can miss branches.

### Express

- JSON middleware must be configured.
- Default error handling may return HTML.
- Strict routing and trailing slash behavior must be understood.

### Fastify

- Default schema validation generally returns HTTP 400.
- Default error body may not match the specification.
- Schema coercion and serialization can change values or fields.

Always test actual HTTP responses.

Framework defaults are not competition requirements.

## 6.4 Suggested testing tools

| Purpose | Python option | Alternatives |
|---|---|---|
| Unit tests | pytest | unittest, Jest, Vitest |
| HTTP testing | HTTPX | curl, Postman, Supertest |
| Property testing | Hypothesis | fast-check, jqwik |
| Schema testing | Schemathesis | OpenAPI validators |
| Coverage | coverage.py | Istanbul, Go coverage |
| Mutation testing | mutmut | Stryker |
| Load testing | k6 | Locust, simple custom harness |
| Linting | Ruff | ESLint |
| Type checking | mypy | Pyright, TypeScript |
| Dependency audit | pip-audit | npm audit |
| Security static analysis | Bandit | Semgrep |
| CPU profiling | cProfile | Language profilers |
| Memory investigation | tracemalloc | Runtime memory profilers |
| Dependency fault simulation | Toxiproxy | Local mocks |

Use tools already understood by the team.

Do not waste competition time installing every tool in this table.

---

# 7. HOSTING AND INFRASTRUCTURE

## 7.1 Primary objective

The deployment must remain:

- Public.
- HTTPS-accessible.
- Responsive.
- Non-expiring.
- Available.
- Unchanged.

For the complete 96-hour evaluation window.

## 7.2 Hosting comparison

The following reflects the earlier research snapshot. Verify current
pricing, account limits and platform policies before selecting a host.

| Platform | Assessment |
|---|---|
| Existing reliable VPS | Excellent if already familiar |
| AWS Lightsail | Strong always-on VPS option |
| DigitalOcean Droplet | Strong conventional VPS option |
| GOTMYHOST VPS | Potential local or regional option |
| Railway Hobby | Convenient managed deployment |
| Railway Free | Avoid if idle sleeping or credit limits apply |
| Render Paid | Acceptable if familiar |
| Render Free | Avoid because of idle sleeping |
| Fly.io | Conditional on verified account and machine settings |
| Google Cloud Run | Strong if warm instances are configured |
| AWS App Runner | Suitable if already familiar |

Earlier research identified examples including Railway Hobby at
approximately $5/month and an AWS Lightsail Linux bundle at
approximately $5/month.

These are historical pricing observations, not guaranteed current quotes.

## 7.3 Hosting selection checklist

- [ ] Account accessible.
- [ ] Billing verified.
- [ ] Sufficient credit.
- [ ] Deployment workflow familiar.
- [ ] Stable public hostname.
- [ ] HTTPS supported.
- [ ] No idle sleeping.
- [ ] Adequate RAM and CPU.
- [ ] Logs accessible.
- [ ] Automatic restart supported.
- [ ] Automatic code redeployment can be disabled.
- [ ] Required persistent storage available.
- [ ] No expiration before evaluation ends.

## 7.4 Primary and fallback infrastructure

Primary:

Choose the most reliable hosting environment the team already knows.

Fallback:

Choose a second account-ready platform that can be used before the
submission deadline if the primary fails.

Do not switch production to a different deployment after the deadline
without explicit organizer authorization.

## 7.5 Geographic region

The grader's location is unknown.

A Bangladesh or Singapore region may be reasonable for regional
connectivity, but proximity to the grader is not established.

Prioritize measured connectivity and stability over guessed latency.

---

# 8. LEGAL PRE-COMPETITION PREPARATION

## 8.1 Allowed planning activities

- Read the official rulebook.
- Review historical competitions.
- Revise algorithms.
- Review framework documentation.
- Verify GitHub authentication.
- Verify hosting accounts and billing.
- Decide team roles.
- Prepare blank planning matrices.
- Bookmark documentation.
- Review deployment concepts.
- Prepare non-code checklists.
- Agree on communication and review procedures.

## 8.2 Clarification required

Ask organizers if uncertain about:

- Pre-deadline resubmission.
- Which submission timestamp determines ties.
- Passive uptime monitoring.
- Manual same-artifact restart after the deadline.
- Provider-initiated restarts.
- Hosted AI inference services.
- Repository access timing.
- The exact scope of prohibited deployment changes.

## 8.3 Prohibited preparation

Do not:

- Create the competition repository before reveal.
- Write project source before reveal.
- Prepare reusable contest implementation files.
- Prepare competition-specific executable test code.
- Obtain unreleased problem information.
- Coordinate with other competing teams.

All competition-specific implementation and testing code must be
written during the permitted competition period.

---

# 9. TEAM ROLES AND RESPONSIBILITIES

## 9.1 Four-member team

| Member | Primary responsibility | Secondary responsibility |
|---|---|---|
| A | Requirements and algorithms | Core correctness review |
| B | API and implementation | Integration |
| C | Independent QA and test oracles | Performance and adversarial tests |
| D | Deployment and operations | README, compliance, remote verification |

## 9.2 Three-member team

| Member | Responsibility |
|---|---|
| A | Requirements, algorithm, core implementation |
| B | API, validation, integration |
| C | Independent QA, deployment, compliance |

## 9.3 Two-member team

| Member | Responsibility |
|---|---|
| A | Specification, algorithm, API |
| B | Independent testing, deployment, documentation |

Both members must review core logic and production behavior.

## 9.4 Team leader

The registered team leader should own:

- Official communication.
- Submission decisions.
- Final form submission.
- Recording the submitted URL and commit.
- Organizer clarification requests.
- Final compliance approval.

## 9.5 Shared operating rules

- One owner for every critical task.
- One person maintains the ambiguity register.
- Independent QA should derive expected outputs from the specification.
- Avoid multiple people editing the same file simultaneously.
- Review important merges.
- Announce interface changes immediately.
- Escalate blockers early.
- Stop optional feature development near freeze.

---

# 10. FOUR-HOUR EXECUTION STRATEGY

All times are Bangladesh time.

| Time | Main development track | QA / operations track |
|---|---|---|
| 6:00–6:05 | Read complete problem | Preserve official statement |
| 6:05–6:15 | Extract requirements | Independent requirement extraction |
| 6:15–6:25 | Resolve interpretations | Boundary and error matrix |
| 6:25–6:35 | Select algorithm and architecture | Create fresh repository after reveal |
| 6:35–6:50 | Health endpoint and first real API path | Independent expected outputs |
| 6:50–7:00 | Initial working deployment | External HTTPS smoke test |
| 7:00–7:35 | Core logic and remaining endpoints | Unit/reference tests |
| 7:35–7:50 | Complete integration | Public tests locally and remotely |
| 7:50–8:10 | Error handling and validation | Contract and boundary tests |
| 8:10–8:30 | Correctness fixes | Property, exhaustive and oracle testing |
| 8:30–8:45 | State/concurrency fixes if applicable | Adversarial and max-size tests |
| 8:45–9:00 | Measured performance optimization | Latency and memory measurements |
| 9:00–9:15 | Production hardening | Remote regression and restart test |
| 9:15–9:25 | Resolve high-risk defects | Independent five-perspective review |
| 9:25–9:35 | Final fixes and documentation | Compliance and evidence audit |
| 9:35–9:42 | Deploy final pinned commit | Full critical remote verification |
| 9:42–9:50 | Submit verified solution | Record submission confirmation |
| 9:50–10:00 | Emergency buffer only | No optional refactoring |

## 10.1 Critical checkpoints

### By 6:30 PM

- Problem understood.
- Requirements extracted.
- Constraints identified.
- Architecture selected.
- Team responsibilities assigned.

### By 7:00 PM

- Repository exists.
- Health endpoint works.
- Initial deployment reachable.
- Core implementation underway.

### By 8:00 PM

- Main functionality implemented.
- Public tests passing or failures identified.
- Error behavior being verified.

### By 9:00 PM

- Critical functionality complete.
- Major hidden-test risks investigated.
- Worst-case performance measured.

### By 9:35 PM

- Candidate ready.
- Documentation complete.
- No unresolved critical defects.
- Deployment freeze process underway.

## 10.2 Schedule flexibility

These are internal targets.

Submit earlier if the verified final solution is ready.

Do not sacrifice substantial correctness merely to gain the
secondary timestamp tie-breaker.

---

# 11. REQUIREMENTS ENGINEERING

## 11.1 Specification-first approach

Every normative statement in the problem must be converted into:

1. A requirement.
2. An implementation responsibility.
3. A test.
4. An expected result or invariant.
5. Verification evidence.

## 11.2 Requirements traceability matrix

| Req ID | Exact specification text | Interpretation | Implementation | Test IDs | Oracle | Risk | Status |
|---|---|---|---|---|---|---|---|
| R001 | TBD | TBD | TBD | TBD | TBD | Critical | Pending |
| R002 | TBD | TBD | TBD | TBD | TBD | High | Pending |

Requirement types:

- Endpoint.
- Request schema.
- Response schema.
- Business rule.
- Validation.
- Error handling.
- Ordering.
- State.
- Performance.
- Deployment.
- Compliance.

## 11.3 Endpoint contract matrix

| Endpoint | Method | Input | Success status | Response | Error cases | Time limit |
|---|---|---|---|---|---|---|
| /health | GET | As specified | 200 | As specified | As specified | As specified |
| TBD | TBD | TBD | TBD | TBD | TBD | TBD |

For each endpoint document:

- Path parameters.
- Query parameters.
- Headers.
- Body fields.
- Required versus optional fields.
- Nullable fields.
- Types and ranges.
- Unknown-field behavior.
- Output ordering.
- Exact statuses.
- Exact error body.
- Side effects.
- Timing constraints.

## 11.4 Ambiguity register

| ID | Ambiguous requirement | Interpretation A | Interpretation B | Evidence | Decision | Risk |
|---|---|---|---|---|---|---|
| A001 | TBD | TBD | TBD | TBD | Pending | High |

Resolution priority:

1. Official clarification.
2. Explicit normative text.
3. Consistent official examples.
4. Standard semantics where applicable.
5. Documented reasonable assumption.

Do not silently invent requirements.

## 11.5 Example verification

Manually recompute every public example.

If an example appears inconsistent with the text:

- Recheck arithmetic and interpretation.
- Ask an independent teammate.
- Record the conflict.
- Request organizer clarification if consequential.
- Document the chosen interpretation.

---

# 12. ARCHITECTURE AND IMPLEMENTATION STRATEGY

## 12.1 Recommended conceptual architecture

HTTP request
    |
    v
Request parsing
    |
    v
Specification-specific validation
    |
    v
Pure business logic / algorithm
    |
    v
Persistence or external service, only if required
    |
    v
Response construction
    |
    v
Exact HTTP response

## 12.2 Design principles

- Separate HTTP handling from core logic.
- Keep algorithm functions independently testable.
- Centralize consistent error behavior.
- Avoid unnecessary shared mutable state.
- Keep configuration explicit.
- Use standard libraries where appropriate.
- Keep dependencies minimal.
- Pin dependencies during the event.
- Prefer deterministic outputs.
- Avoid unnecessary network calls.

## 12.3 Database decision

Use a database only if the specification requires:

- Durable state.
- Multi-request persistence.
- Transactions.
- Concurrent updates.
- Large stored datasets.
- Reliable cross-worker state.

If the task is stateless, do not add a database merely because it is
common in backend projects.

If in-memory state is allowed, verify worker and restart semantics.

## 12.4 AI decision

Use an AI model only when:

- Required by the problem, or
- Clearly useful for a specified task, and
- Compatible with correctness, latency and reliability requirements.

Avoid unnecessary external inference calls in deterministic
algorithmic endpoints.

---

# 13. COMPLETE TESTING TAXONOMY

## 13.1 Priority definitions

- MANDATORY: Required for almost every Mission 01 solution.
- HIGH: Strong defect-detection value when relevant.
- CONDITIONAL: Activate when the specification requires it.
- OPTIONAL: Use only after higher-priority verification is complete.

Completeness means systematically covering relevant risk categories.

It does not mean testing every possible input.

## 13.2 Test levels

| Testing level | Priority | Purpose |
|---|---|---|
| Static specification review | Mandatory | Detect ambiguity and missing requirements |
| Static code review | Mandatory | Detect defects without execution |
| Unit testing | Mandatory when logic exists | Verify individual functions |
| Component testing | High | Verify isolated components |
| Integration testing | Mandatory | Verify component interactions |
| API contract testing | Mandatory | Verify exact HTTP behavior |
| System testing | Mandatory | Verify complete running application |
| End-to-end testing | Mandatory | Verify full deployed service |
| Acceptance testing | Mandatory | Verify official requirements |
| Smoke testing | Mandatory | Confirm essential functionality |
| Sanity testing | High | Confirm focused changes |
| Regression testing | Mandatory | Detect previously fixed defects |

## 13.3 Black-box techniques

| Technique | Priority | Purpose |
|---|---|---|
| Positive testing | Mandatory | Valid inputs |
| Negative testing | Mandatory | Specified invalid inputs |
| Equivalence partitioning | Mandatory | Representative input classes |
| Boundary value analysis | Mandatory | Limits and off-by-one errors |
| Decision-table testing | High | Interacting business rules |
| State-transition testing | Conditional-high | Valid and invalid transitions |
| Workflow testing | Conditional-high | Multi-step behavior |
| Error-precedence testing | High | Multiple simultaneous invalid conditions |
| Exploratory testing | High | Unanticipated edge cases |

## 13.4 White-box techniques

| Technique | Priority | Purpose |
|---|---|---|
| Statement coverage | Medium | Executed statements |
| Branch coverage | High | True/false decision outcomes |
| Condition coverage | High | Individual boolean conditions |
| MC/DC | Conditional | Independent influence of conditions |
| Path coverage | Conditional | Feasible control-flow paths |
| Data-flow testing | Optional | Definition/use relationships |

Coverage is not proof of correctness.

Inspect important uncovered branches instead of pursuing arbitrary
coverage percentages.

## 13.5 Advanced verification techniques

| Technique | Priority | Purpose |
|---|---|---|
| Property-based testing | High | General invariants |
| Differential testing | High | Compare independent implementations |
| Brute-force oracle | Critical for suitable algorithms | Exact small-instance reference |
| Exhaustive small-domain testing | High | Enumerate finite small cases |
| Metamorphic testing | High | Verify input/output relationships |
| Model-based testing | Conditional-high | Stateful behavior |
| Constraint-based generation | Conditional-high | Valid complex input generation |
| Pairwise testing | High | Two-way parameter interactions |
| N-wise testing | Conditional-high | Higher-order interactions |
| Fuzz testing | High | Parser and validation robustness |
| Adversarial valid-input testing | Critical for algorithms | Worst-case valid structures |
| Mutation testing | Conditional | Evaluate test-suite strength |

## 13.6 Non-functional testing

| Category | Priority |
|---|---|
| Latency testing | Mandatory |
| Maximum-input testing | Mandatory when bounded |
| Throughput testing | High |
| Load testing | High |
| Stress testing | Conditional-high |
| Spike testing | Conditional-high |
| Soak/endurance testing | High operationally |
| Volume testing | Conditional-high |
| Scalability testing | Conditional |
| Memory leak testing | High |
| CPU/resource exhaustion testing | High |
| Recovery testing | High |
| Dependency failure testing | Conditional-high |
| Fault injection | Conditional |
| Retry testing | Conditional |
| Resilience testing | Conditional-high |

## 13.7 Additional quality categories

- Security testing.
- Privacy testing.
- Configuration testing.
- Environment compatibility testing.
- Deployment testing.
- Persistence testing.
- Data integrity testing.
- Concurrency testing.
- Race-condition testing.
- Determinism testing.
- Idempotency testing.
- Numerical precision testing.
- Serialization testing.
- Localization testing.
- AI/ML evaluation.
- Accessibility testing if a UI is required.
- Browser compatibility testing if a UI is required.

Do not spend time on irrelevant categories.

---

# 14. API CONTRACT AND HTTP TESTING

## 14.1 Universal endpoint checklist

For every endpoint, test applicable cases involving:

### Request structure

- Correct method.
- Correct path.
- Trailing slash.
- Path encoding.
- Required headers.
- Content type.
- Query parameters.
- Empty body.
- Malformed JSON.
- Missing required fields.
- Optional fields omitted.
- Explicit null values.
- Wrong primitive types.
- Wrong nested types.
- Unknown fields.
- Duplicate identifiers.
- Duplicate JSON keys where relevant.
- Maximum payload size.

### Response structure

- Exact HTTP status.
- Exact field names.
- Exact data types.
- Required fields present.
- No prohibited extra fields.
- Correct nesting.
- Correct array ordering.
- Correct null behavior.
- Correct numeric representation.
- Correct enum casing.
- Correct content type.
- No accidental HTML response.
- No unrequested redirect.
- No unexpected stack trace.

### Business behavior

- Canonical valid request.
- Every documented failure.
- Minimum valid values.
- Maximum valid values.
- Just-outside boundaries.
- Repeated requests.
- Tie-breaking.
- Empty result.
- Multiple matching results.
- Impossible conditions.
- Concurrent requests where applicable.

## 14.2 Boundary value analysis

For a generic inclusive interval [minimum, maximum], test:

- minimum - 1
- minimum
- minimum + 1
- representative interior value
- maximum - 1
- maximum
- maximum + 1

Also test wrong types, missing and null values where relevant.

## 14.3 Equivalence partitioning

Divide inputs into classes such as:

- Valid ordinary.
- Valid minimum.
- Valid maximum.
- Invalid below minimum.
- Invalid above maximum.
- Invalid type.
- Missing.
- Null.
- Invalid format.

Select representatives from each meaningful class.

## 14.4 Decision-table testing

Use a decision table when several rules interact.

| Condition A | Condition B | Condition C | Expected behavior |
|---|---|---|---|
| True | True | True | Derive from specification |
| True | True | False | Derive from specification |
| True | False | True | Derive from specification |
| True | False | False | Derive from specification |
| False | True | True | Derive from specification |
| False | True | False | Derive from specification |
| False | False | True | Derive from specification |
| False | False | False | Derive from specification |

Only include feasible combinations.

## 14.5 Error precedence

When multiple invalid conditions exist simultaneously:

- Determine whether the specification defines precedence.
- Test the specified precedence.
- If unspecified, choose a consistent reasonable behavior.
- Record consequential assumptions.

Do not assume generic HTTP conventions override explicit requirements.

## 14.6 Local versus remote testing

A test-client success is insufficient by itself.

The production deployment can introduce:

- Reverse-proxy redirects.
- Incorrect content types.
- TLS problems.
- Body size restrictions.
- Timeout behavior.
- Environment differences.
- Worker state differences.

Replay critical tests against the real public HTTPS URL.

---

# 15. DOMAIN-SPECIFIC EDGE CASES

## 15.1 Collections and arrays

- Empty collection.
- Singleton.
- Two elements.
- Maximum size.
- All equal.
- All distinct.
- Duplicates.
- Sorted.
- Reverse sorted.
- Random order.
- Repeated extreme values.
- Missing references.
- Invalid nested elements.

## 15.2 Numerical calculations

- Zero.
- Negative values.
- Positive values.
- Minimum and maximum.
- Integer overflow.
- Division by zero.
- Fractional values.
- Rounding boundaries.
- Halfway rounding.
- Negative zero.
- NaN and infinity handling.
- Accumulated floating-point error.
- Very large intermediate values.

## 15.3 Finance

- Integer minor-unit arithmetic where appropriate.
- Exact decimal arithmetic.
- Zero balance.
- Insufficient funds.
- Credit/debit limits.
- Negative amount handling.
- Duplicate transactions.
- Simultaneous transactions.
- Transaction rollback.
- Conservation of money.
- Specified rounding rules.

## 15.4 Graphs

- Empty graph if allowed.
- Single vertex.
- Disconnected components.
- Cycles.
- Self-loops.
- Duplicate edges.
- Directed versus undirected behavior.
- Unreachable destination.
- Multiple shortest paths.
- Equal-weight edges.
- Negative weights if permitted.
- Long chains.
- Dense graphs.
- Maximum-size graph.

## 15.5 Scheduling and intervals

- Empty schedule.
- Zero-duration interval.
- Exact-touch boundaries.
- Fully overlapping intervals.
- Nested intervals.
- Identical intervals.
- Multiple optimal schedules.
- Impossible schedule.
- Zero capacity.
- Maximum capacity.
- Conflicting constraints.
- Timezone changes where relevant.

## 15.6 Ranking and matching

- Equal primary scores.
- Equal secondary scores.
- Multiple valid matches.
- No valid matches.
- Duplicate identifiers.
- Stable ordering.
- Input permutations.
- Threshold boundaries.
- Exact tie-breaking.
- Empty candidate set.

## 15.7 Dates and time

- Midnight.
- Month boundary.
- Year boundary.
- Leap year.
- Invalid date.
- Different UTC offsets.
- Inclusive/exclusive endpoints.
- Timezone conversions.
- Daylight saving where relevant.
- Equal timestamps.
- Reversed date ranges.

Use standard date/time libraries.

## 15.8 Text and Unicode

- Empty string.
- Whitespace.
- Leading/trailing spaces.
- Case variations.
- Punctuation.
- Bengali text.
- Unicode combining characters.
- Escaped characters.
- Long strings.
- Repeated characters.
- Similar but distinct identifiers.

Normalize only as required by the specification.

## 15.9 State and inventory

- Initial state.
- Valid transition.
- Invalid transition.
- Repeated transition.
- Missing entity.
- Duplicate entity.
- Zero stock.
- Insufficient stock.
- Reservation cancellation.
- Concurrent reservation.
- Atomic update.
- Persistence after restart if required.

## 15.10 Geospatial

Activate only if relevant:

- Identical coordinates.
- Invalid latitude/longitude.
- Distance units.
- Equal-distance ties.
- Antimeridian.
- Poles.
- Precision boundaries.

---

# 16. ADVANCED ALGORITHM VERIFICATION

## 16.1 Oracle hierarchy

Prefer:

1. Official expected outputs.
2. Direct mathematical derivation.
3. Independent manual calculation.
4. Independent reference implementation.
5. Mathematical invariants.
6. Metamorphic relations.
7. Independent library comparison.

Observed implementation behavior is not an authoritative oracle.

Never generate expected results using the same logic being tested.

## 16.2 Brute-force reference oracle

For suitable algorithmic problems:

Small generated input
        |
        +-----------------------+
        |                       |
        v                       v
Optimized solution       Independent brute-force solver
        |                       |
        +-----------+-----------+
                    |
                    v
           Compare outputs,
           objectives and invariants

Procedure:

1. Derive a straightforward reference algorithm.
2. Keep the reference implementation independent.
3. Generate small valid instances.
4. Exhaustively enumerate tiny domains where feasible.
5. Run randomized small instances.
6. Compare results.
7. Minimize disagreements.
8. Determine which implementation is wrong.
9. Add failures to regression tests.
10. Benchmark the optimized algorithm separately.

The reference implementation may be slow.

Its purpose is correctness, not production performance.

## 16.3 Differential testing

Compare:

- Optimized versus brute-force.
- Independent implementations.
- Production logic versus a trusted library.
- Local versus remote responses.
- Single-worker versus multi-worker behavior when relevant.

Disagreement is evidence of a possible defect, not automatic proof
that either specific implementation is correct.

## 16.4 Property-based testing

Generate inputs and verify properties such as:

- Output is sorted.
- Output count is within bounds.
- Total quantity is conserved.
- No capacity is exceeded.
- Every returned item exists in the input.
- Every returned path is valid.
- Every schedule satisfies constraints.
- Every transaction preserves required invariants.
- Optimized result equals the reference result.

Only assert properties justified by the specification.

## 16.5 Metamorphic testing

When exact outputs are difficult to compute, verify guaranteed
relationships between transformed inputs.

Potential examples:

- Permuting an unordered input preserves the result.
- Adding an irrelevant isolated vertex preserves an unrelated path.
- Increasing capacity cannot worsen an exact maximization objective
  when the feasible set only expands.
- Splitting and recombining equivalent aggregation groups preserves totals.
- Repeating a stateless deterministic request preserves its result.

These are conditional examples, not universal laws.

## 16.6 Exhaustive small-domain testing

Examples:

- Enumerate all short sequences.
- Enumerate all small graph structures.
- Enumerate all small subsets.
- Enumerate all small schedules.
- Enumerate all combinations of boolean business conditions.

Use only feasible domain sizes.

Do not exhaust the competition time budget on combinatorial explosion.

## 16.7 Combinatorial testing

Use pairwise coverage when many independent input dimensions exist.

Use selected 3-way or higher-order combinations when business rules
depend on multiple interacting conditions.

Pairwise testing is not sufficient for every problem.

Explicitly include high-risk combinations.

## 16.8 Mutation testing

Evaluate whether tests detect plausible defects such as:

- Less-than changed to less-than-or-equal.
- Addition changed to subtraction.
- Ascending changed to descending.
- AND changed to OR.
- Tie-breaker removed.
- Validation condition removed.
- Incorrect error status.
- Duplicate handling removed.
- Boundary shifted by one.
- Incorrect default value.

If an important mutant survives, investigate the test gap.

Perform mutations locally and restore the correct implementation.

Never deploy intentional mutants as the submitted service.

## 16.9 Randomized testing targets

Case counts depend on computational cost.

Illustrative internal targets:

| Reference cost | Possible approach |
|---|---|
| Very cheap | Thousands of generated cases |
| Moderate | Hundreds of cases |
| Expensive | Dozens of carefully selected cases |
| Huge domain | Targeted sampling and invariants |

Do not treat case count as a substitute for coverage quality.

---

# 17. HIDDEN-TEST PREPARATION

## 17.1 Confirmed versus unknown

Confirmed by the rulebook:

- Public and hidden tests exist.
- Evaluation uses HTTP.
- Exact field names matter.
- Exact status codes matter.
- Correctness matters.
- Edge cases matter.
- Error handling matters.
- Response time matters.

Unknown until specified or clarified:

- Hidden test inputs.
- Hidden test count.
- Test order.
- Scoring weights.
- Grader concurrency.
- Grader geographic location.
- Exact comparison semantics.
- State reset behavior.
- Undocumented malformed-input coverage.

Do not invent hidden-test probabilities.

## 17.2 Hidden-test risk matrix

| Risk | Test strategy | Priority |
|---|---|---|
| Wrong method/path | Raw HTTP contract tests | Critical |
| Wrong status | Error matrix | Critical |
| Wrong field name/type | Schema verification | Critical |
| Off-by-one | Boundary analysis | Critical |
| Wrong sorting | Equal-key and permutation tests | Critical |
| Algorithm counterexample | Independent brute-force oracle | Critical |
| Worst-case complexity | Adversarial maximum input | Critical |
| Missing/null confusion | Schema partitions | High |
| Framework coercion | Wrong-type HTTP requests | High |
| Numerical error | Exact arithmetic tests | High |
| Invalid state transition | State model | High |
| Duplicate requests | Repeat and idempotency tests | High |
| Race condition | Concurrent state-invariant tests | High |
| Nondeterministic output | Repeated requests | High |
| Deployment drift | Commit and artifact verification | Critical |
| Cold start | First-request measurement | High |
| Dependency failure | Local failure simulation | Conditional-high |

## 17.3 Legitimate hidden-test simulation

After reveal:

- Translate every requirement into tests.
- Generate valid adversarial inputs.
- Generate invalid classes.
- Test boundary interactions.
- Test independent algorithm oracles.
- Test production HTTP behavior.
- Verify maximum input sizes.

Only test our own service.

Never probe or attempt to extract the organizer's hidden tests.

---

# 18. PERFORMANCE AND RESOURCE TESTING

## 18.1 Performance budget

Total request latency consists of:

- Network overhead.
- Request parsing.
- Validation.
- Algorithm execution.
- Database or dependency time.
- Serialization.
- Response transmission.

Measure both core algorithm and full HTTP latency.

## 18.2 Benchmark matrix

| Scenario | Metrics |
|---|---|
| Small valid input | Correctness, latency |
| Typical input | p50, p95 |
| Maximum valid input | Latency, memory |
| Worst-case valid structure | Maximum observed latency |
| Moderate concurrency | Throughput, errors, latency |
| Burst traffic | Recovery and error rate |
| Repeated requests | Memory trend |
| First request after restart | Cold-path latency |

Record:

- Input size.
- Input structure.
- Number of requests.
- Concurrency.
- Environment.
- Commit.
- p50.
- p95.
- Maximum observed latency.
- Error count.
- Memory usage.

## 18.3 Performance pass criteria

If official time limits exist:

- Meet the official limits.
- Maintain reasonable measured margin.
- Verify worst-case valid inputs.

If no numerical limit exists:

- Record measured performance.
- Investigate pathological behavior.
- Do not invent an official threshold.

## 18.4 Load versus stress versus spike

Load testing:

Representative sustained traffic.

Stress testing:

Increase load to understand resource limits.

Spike testing:

Sudden traffic increase.

Soak testing:

Repeated traffic over an extended period.

Volume testing:

Large datasets or payloads.

A four-hour contest cannot demonstrate 96 hours of actual endurance
before submission.

Use short pre-deadline endurance checks and conservative operational
design instead.

## 18.5 Profiling priorities

Investigate:

- Repeated sorting.
- Nested loops.
- Repeated parsing.
- Excessive copying.
- Large intermediate objects.
- Unnecessary database queries.
- Unnecessary network calls.
- Blocking operations.
- Connection leaks.
- Excessive logging.
- Recursion depth.

Optimize only demonstrated bottlenecks.

---

# 19. RELIABILITY, CONCURRENCY AND RECOVERY

## 19.1 Concurrency tests

For stateful services:

- Two simultaneous creates.
- Duplicate unique identifier.
- Two updates to the same record.
- Read during write.
- Concurrent reservations.
- Duplicate transaction.
- Rollback after failure.
- Worker state divergence.
- Connection-pool pressure.

The oracle must be a state invariant.

"No exception occurred" is not sufficient.

## 19.2 Idempotency

Determine whether repetition is supposed to:

- Preserve the same result.
- Create a new operation.
- Return a conflict.
- Update state.
- Return an existing result.

Do not impose idempotency where the specification does not require it.

## 19.3 Recovery testing

Before deadline:

- Verify clean startup.
- Verify process restart.
- Verify health after restart.
- Verify required persistent state.
- Verify dependency reconnection.
- Verify the same artifact is restarted.

## 19.4 Dependency failure testing

If dependencies exist, simulate locally:

- Connection refusal.
- Timeout.
- Slow response.
- Malformed response.
- HTTP 500.
- Partial response.
- Quota exhaustion.
- Retryable failure.
- Non-retryable failure.

Verify:

- Bounded retries.
- Bounded timeouts.
- No duplicate side effects.
- No indefinite hangs.
- Correct documented error behavior.

## 19.5 Memory and resource testing

Observe:

- Process memory.
- CPU.
- Connection count.
- Open files.
- Disk usage.
- Log growth.

Repeated requests should not cause unexplained unbounded growth.

---

# 20. SECURITY AND PRIVACY

## 20.1 Universal security checks

- No secrets in Git.
- No secrets in README.
- No secrets in logs.
- No accidental stack traces.
- No debug mode in production.
- No unnecessary public administration endpoints.
- No unsafe dependency handling.
- No unrestricted resource consumption where avoidable.

## 20.2 Conditional security tests

Activate only where relevant:

- SQL injection.
- Command injection.
- Template injection.
- Path traversal.
- Unsafe deserialization.
- Server-side request forgery.
- Mass assignment.
- Unauthorized object access.
- Excessive data exposure.
- Authentication bypass.
- Unsafe file handling.
- Dependency trust.
- Prompt injection.

Do not add authentication or arbitrary rate limits if the grader
contract does not permit them.

## 20.3 Testing scope

Security, fuzzing, load and fault-injection tests must target only
our own authorized environment.

Do not test organizer infrastructure or other teams.

---

# 21. AI-SPECIFIC TESTING

Activate this section only if the released problem uses AI or ML.

## 21.1 AI evaluation categories

- Structured output validity.
- Exact field names and types.
- Classification accuracy.
- Extraction correctness.
- Grounding in supplied input.
- Hallucination detection.
- Numerical correctness.
- Instruction-following.
- Prompt injection resistance.
- Unicode handling.
- Long-input behavior.
- Empty-input behavior.
- Reproducibility.
- Latency.
- Token usage.
- Cost.
- Dependency availability.
- Quota limits.
- Failure handling.

## 21.2 AI architecture principles

Where compatible with the task:

- Use AI for genuinely ambiguous language processing.
- Use deterministic logic for arithmetic.
- Use deterministic algorithms for optimization.
- Validate AI outputs against schemas.
- Verify feasibility independently.
- Use explicit constraints.
- Bound external request time.
- Avoid uncontrolled retries.
- Avoid relying on model-generated free-form text for exact outputs.

## 21.3 AI output verification

AI output
    |
    v
Schema validation
    |
    v
Business-rule validation
    |
    v
Numerical / feasibility verification
    |
    v
Specified response construction

If the AI output is invalid, use only fallback behavior consistent
with the official specification.

## 21.4 AI model availability

Before submission verify:

- API key lifetime.
- Billing.
- Remaining quota.
- Model availability.
- Dependency timeout.
- Cost under expected usage.
- No unintended model-version drift.

Temperature settings alone do not guarantee determinism.

---

# 22. TEST DATA AND REGRESSION MANAGEMENT

## 22.1 Three data pools

Canonical fixtures:

Small, manually verified examples.

Generated fixtures:

Property-based, randomized and combinatorial cases.

Adversarial fixtures:

Pathological valid inputs, invalid inputs, boundaries and concurrency cases.

## 22.2 Test case template

| Test ID | Requirement | Input | Expected | Actual | Result | Commit |
|---|---|---|---|---|---|---|
| T001 | R001 | TBD | TBD | TBD | Pending | TBD |

## 22.3 Random failure record

For every discovered randomized failure preserve:

- Random seed.
- Generator version.
- Original input.
- Minimized input.
- Expected result.
- Actual result.
- Environment.
- Commit.
- Root cause.
- Fix.
- Regression test.

## 22.4 Anti-flakiness rules

- Avoid arbitrary sleeps.
- Use explicit readiness checks.
- Bound timeouts.
- Isolate test state.
- Avoid dependence on test order.
- Seed reproducible random cases.
- Control time when relevant.
- Do not share mutable fixtures unnecessarily.
- Randomize test order occasionally.
- Investigate flaky tests.
- Never weaken assertions merely to make tests pass.

## 22.5 Regression gate

After any important change:

1. Run affected unit tests.
2. Run public cases.
3. Run critical contract tests.
4. Run saved counterexamples.
5. Run integration tests.
6. Run relevant property/reference tests.
7. Verify deployment after redeploying before the deadline.

Every critical bug fix should create a permanent regression test.

---

# 23. INDEPENDENT AI-AGENT WORKFLOW

## 23.1 Core principle

Multiple AI agents are useful when they provide independent reasoning.

They are less useful when they all copy the same initial interpretation.

Do not allow several agents to make conflicting changes to the
same implementation simultaneously.

## 23.2 Agent roles

| Agent | Responsibility |
|---|---|
| Specification analyst | Extract requirements and ambiguities |
| Algorithm architect | Compare algorithms and derive invariants |
| Implementation agent | Implement approved design |
| Independent QA agent | Derive tests from the official specification |
| Algorithm auditor | Find counterexamples and complexity problems |
| Adversarial reviewer | Discover overlooked edge cases |
| Performance reviewer | Investigate worst-case behavior |
| Reliability reviewer | Check state, failures and recovery |
| DevOps reviewer | Audit hosting and deployment |
| Final reviewer | Verify readiness and compliance |

These are logical roles.

The team does not need ten simultaneous agents.

## 23.3 Independence protocol

Initially provide the independent QA agent with:

- Official problem statement.
- Official examples.
- Official clarifications.

Do not initially provide:

- Production implementation.
- Existing expected-output calculations.
- The implementation agent's assumptions.

This reduces correlated mistakes.

After independent tests are produced, compare against the implementation.

## 23.4 Human oversight

Humans must:

- Resolve disagreements.
- Verify expected outputs.
- Approve architecture.
- Review generated code.
- Understand critical algorithms.
- Approve deployment.
- Make final submission decisions.

AI agreement is not proof of correctness.

---

# 24. AI-AGENT TASK INSTRUCTIONS

The following are planning instructions for use after the official
problem reveal. They are not pre-written competition implementation code.

## 24.1 Specification analyst

Task:

Analyze the complete official specification independently.

Produce:

- Atomic requirements.
- Endpoint contract table.
- Exact schemas.
- Input constraints.
- Business rules.
- Error conditions.
- Ordering requirements.
- State requirements.
- Performance limits.
- Ambiguities.
- Contradictions.
- Clarification questions.

Do not invent missing requirements.

Distinguish explicit statements from assumptions.

## 24.2 Algorithm architect

Task:

Derive candidate solutions from the official problem.

Produce:

- Mathematical formulation.
- Candidate algorithms.
- Correctness arguments.
- Time complexity.
- Space complexity.
- Worst-case analysis.
- Counterexamples to incorrect approaches.
- Tie-breaking strategy.
- Independent oracle strategy.

Prefer the simplest provably correct solution that meets the limits.

## 24.3 Independent QA agent

Task:

Create a comprehensive specification-derived test plan.

Do not inspect production implementation initially.

Include:

- Public examples.
- Positive and negative cases.
- Boundary cases.
- Equivalence classes.
- Decision combinations.
- State transitions.
- Numerical precision.
- Ordering and ties.
- Domain-specific edge cases.
- Adversarial valid inputs.
- Independent expected outputs.
- Properties and metamorphic relations.
- Performance scenarios.

For every expected result, explain its specification basis.

Mark uncertain expectations as unverified.

## 24.4 Algorithm auditor

Task:

Challenge the chosen algorithm.

Investigate:

- Invalid assumptions.
- Greedy counterexamples.
- Off-by-one errors.
- Multiple optimal answers.
- Impossible instances.
- Complexity bottlenecks.
- Numerical errors.
- Unstable ordering.
- Memory risks.

Provide minimal counterexamples and evidence.

## 24.5 Adversarial API reviewer

Task:

Inspect our own API against the official specification.

Look for:

- Missing fields.
- Null handling.
- Type coercion.
- Unknown fields.
- Incorrect statuses.
- Incorrect error bodies.
- Trailing slash redirects.
- Malformed JSON behavior.
- Duplicate values.
- Extreme valid inputs.
- Unintended 5xx responses.
- State leakage.
- Inconsistent repeated requests.

Do not access or probe organizer infrastructure.

## 24.6 Performance reviewer

Task:

Evaluate performance using official constraints.

Produce:

- Worst-case input shapes.
- Complexity assessment.
- Measured latency.
- Memory observations.
- Bottleneck hypotheses.
- Recommended minimal optimizations.

Do not invent official performance thresholds.

## 24.7 DevOps reviewer

Task:

Audit deployment readiness.

Verify:

- Public HTTPS.
- Health endpoint.
- Exact deployed commit.
- Production configuration.
- Dependency versions.
- Billing and credits.
- No idle sleeping.
- Restart behavior.
- Token lifetime.
- Logging and disk.
- Automatic deployment settings.
- Freeze procedure.
- 96-hour availability risks.

## 24.8 Final independent reviewer

Task:

Act as a skeptical engineering reviewer.

Review:

- Official requirements.
- Implementation.
- Test evidence.
- Unresolved assumptions.
- Performance evidence.
- Deployment.
- Repository.
- README.
- Rule compliance.

Classify findings:

- Critical.
- High.
- Medium.
- Low.

Do not claim hidden-test success without actual evidence.

---

# 25. CODE REVIEW AND DEFECT MANAGEMENT

## 25.1 Five-perspective review

### Reviewer 1 — Problem setter perspective

- Does every requirement have an implementation?
- Are assumptions justified?
- Are examples consistent?

### Reviewer 2 — Hidden-test designer perspective

- Which boundary is easiest to miss?
- Which rule combinations are untested?
- Which invalid inputs expose framework defaults?

### Reviewer 3 — Backend engineer perspective

- Are HTTP responses exact?
- Are validation and error handling consistent?
- Is state isolated?
- Are dependencies necessary?

### Reviewer 4 — Algorithmist perspective

- Is the algorithm correct?
- Are there counterexamples?
- Is complexity acceptable?
- Are ties and precision correct?

### Reviewer 5 — DevOps perspective

- Is production available?
- Is the artifact pinned?
- Will the service remain online?
- Can an automatic deployment change it?

## 25.2 Defect severity

| Severity | Meaning | Action |
|---|---|---|
| Critical | Wrong core result, contract violation, outage, disqualification risk | Stop and fix |
| High | Strongly supported edge failure or performance problem | Fix before submission |
| Medium | Conditional defect with reasonable specification evidence | Fix if time permits |
| Low | Speculative or nonessential issue | Defer |

## 25.3 Defect record

| Bug ID | Failing input | Expected | Actual | Severity | Root cause | Fix commit | Regression |
|---|---|---|---|---|---|---|---|
| B001 | TBD | TBD | TBD | TBD | TBD | TBD | TBD |

## 25.4 Merge gate

Before merging important changes:

- Code reviewed.
- Relevant tests pass.
- No unresolved critical defects.
- No secrets introduced.
- No unnecessary dependencies.
- Expected behavior independently verified.
- Commit message explains the change.

---

# 26. DEPLOYMENT AND PRODUCTION VERIFICATION

## 26.1 Early deployment

Deploy a genuine working version early in the competition.

The initial deployment should establish:

- Public URL.
- HTTPS.
- Correct process startup.
- Health endpoint.
- At least one real API path.
- Correct environment configuration.

This is infrastructure validation, not final submission.

## 26.2 Production environment checks

- Correct bind host.
- Correct port.
- Correct start command.
- Correct dependency versions.
- Correct environment variables.
- No development reloader.
- No debug mode.
- No local-only paths.
- No missing files.
- No missing credentials.
- No unsupported runtime.
- No accidental proxy redirects.
- Correct request size limits.
- Correct timeout configuration.

## 26.3 Remote verification

From an external network verify:

1. DNS resolution.
2. TLS certificate.
3. HTTPS accessibility.
4. GET /health returns 200.
5. Every required endpoint.
6. Public examples.
7. Critical boundary cases.
8. Documented errors.
9. Maximum-size valid input.
10. Repeated requests.
11. Concurrency if relevant.
12. Exact deployed commit identity.

## 26.4 Restart verification

Before the deadline:

- Restart the intended artifact.
- Verify startup.
- Verify health.
- Verify required state.
- Verify critical endpoints.
- Record cold-path behavior.

Do not assume post-deadline manual restart is permitted.

---

# 27. SUBMISSION AND DEPLOYMENT FREEZE

## 27.1 Freeze sequence

Final verified source
        |
        v
Final Git commit
        |
        v
Deploy exact artifact
        |
        v
Disable unintended automatic redeployment
        |
        v
Remote critical regression
        |
        v
Record URL and deployed commit
        |
        v
Submit official form
        |
        v
Preserve confirmation
        |
        v
No post-deadline deployment changes

## 27.2 README requirements

Include:

- Project description.
- Setup instructions.
- Run instructions.
- Required environment variables without secret values.
- Technology stack.
- Dependencies.
- API usage where useful.
- Testing instructions where useful.
- AI coding assistant disclosure.
- Third-party credits.
- Important documented assumptions.

Do not fabricate contributions or tool usage.

## 27.3 Submission record

| Item | Value |
|---|---|
| Team name | TBD |
| Team leader | TBD |
| Public HTTPS URL | TBD |
| GitHub repository | TBD |
| Deployed commit hash | TBD |
| Submission time | TBD |
| Confirmation reference | TBD |
| Hosting platform | TBD |
| Freeze verified by | TBD |

## 27.4 Deployment immutability

Before the deadline:

- Disable unintended automatic code deployment.
- Pin the deployed artifact.
- Avoid mutable image tags.
- Verify dependency versions.
- Prevent scheduled rebuilds where controllable.
- Verify restart uses the same artifact.
- Confirm the submitted hash.

After the deadline:

Do not modify production code, configuration, dependencies,
environment variables, scaling or deployment artifacts unless
explicitly authorized by organizers.

The exact boundary of permissible maintenance is an organizer
clarification question.

---

# 28. 96-HOUR AVAILABILITY STRATEGY

Evaluation preservation window:

December 10, 10:00 PM
through
December 14, 10:00 PM Bangladesh time.

## 28.1 Pre-freeze checklist

- [ ] Hosting will remain active.
- [ ] Billing is sufficient.
- [ ] No idle sleeping.
- [ ] No expiring tunnel.
- [ ] Stable DNS.
- [ ] Valid TLS certificate.
- [ ] Sufficient CPU and RAM.
- [ ] Sufficient disk.
- [ ] Bounded log growth.
- [ ] Restart policy uses the same artifact.
- [ ] Required storage remains available.
- [ ] Credentials remain valid.
- [ ] External API quota is sufficient.
- [ ] No automatic code redeploy.
- [ ] No scheduled dependency rebuild.
- [ ] Production commit recorded.

## 28.2 Monitoring

If permitted by organizers, use non-invasive read-only monitoring.

Prefer the health endpoint for passive availability checks.

Do not configure monitoring to automatically:

- Redeploy.
- Rebuild.
- Change environment variables.
- Switch to another artifact.
- Modify production state.
- Trigger unauthorized failover.

## 28.3 Outage response after deadline

If an outage occurs:

1. Record the time and observable symptoms.
2. Inspect permitted read-only logs and status.
3. Contact organizers.
4. Request written authorization before any intervention that may
   constitute a deployment change.
5. Preserve evidence.

Do not assume that an outage permits redeployment.

---

# 29. RISK REGISTER

| Risk | Severity | Mitigation |
|---|---|---|
| Repository created before reveal | Critical | Create only after official reveal |
| Pre-written project code | Critical | Planning notes only before reveal |
| Outside-team assistance | Critical | Registered team and permitted tools only |
| Sharing live solution | Critical | Keep work within team |
| Grader probing | Critical | Test only our own service |
| Incorrect contract | Critical | Requirements matrix and raw HTTP tests |
| Incorrect algorithm | Critical | Independent oracle and review |
| Unhandled boundary | High | Boundary analysis |
| Wrong tie-breaking | High | Equal-key and permutation tests |
| Framework defaults | High | Exact error and serialization tests |
| Race condition | High | State-invariant concurrency tests |
| Performance timeout | Critical | Maximum valid adversarial benchmarks |
| Free-host sleeping | Critical | Always-on hosting |
| Expiring URL | Critical | Stable HTTPS hostname |
| Billing exhaustion | Critical | Verify credits and payment |
| Post-deadline redeployment | Critical | Freeze and disable auto-deploy |
| Wrong submitted hash | Critical | Verify artifact identity |
| AI hallucination | High | Independent verification |
| AI dependency outage | High if used | Bounded dependencies and valid fallback |
| Secret exposure | High | Repository and log audit |
| Late refactoring | High | Feature freeze |
| Team cannot explain code | High | Human walkthrough |
| Unresolved ambiguity | High | Register and clarify |
| Correlated AI mistakes | High | Independent review |
| Flaky tests | Medium–high | Isolation and reproducibility |
| Unnecessary architecture | High | Minimal compliant design |

---

# 30. INTERNAL READINESS SCORECARD

This is an internal engineering scorecard.

It is not the organizer's scoring formula and does not predict
qualification or hidden-test success.

## 30.1 Measured evidence

| Metric | Result |
|---|---|
| Requirements identified | TBD |
| Requirements verified | TBD |
| Public tests passed / total | TBD |
| Critical internal tests passed / total | TBD |
| Contract tests passed / total | TBD |
| Boundary tests passed / total | TBD |
| Regression tests passed / total | TBD |
| Independent oracle cases checked | TBD |
| Oracle disagreements remaining | TBD |
| Maximum valid input latency | TBD |
| Remote p50 latency | TBD |
| Remote p95 latency | TBD |
| Maximum observed remote latency | TBD |
| Unexpected 5xx count | TBD |
| Critical defects remaining | TBD |
| High defects remaining | TBD |
| Unresolved critical ambiguities | TBD |
| Deployed commit verified | TBD |
| Deployment freeze verified | TBD |

## 30.2 Evidence log

| Evidence ID | Requirement/test | Environment | Commit | Result | Reviewer |
|---|---|---|---|---|---|
| E001 | TBD | Local | TBD | TBD | TBD |
| E002 | TBD | Remote | TBD | TBD | TBD |

## 30.3 Readiness classification

RED:

- Critical functionality missing.
- Public tests failing.
- Production unavailable.
- Critical rule violation.
- Unresolved critical defect.

AMBER:

- Core functionality works.
- Remaining high-risk verification incomplete.
- Performance or deployment evidence insufficient.

GREEN:

- Critical requirements verified.
- Public tests pass.
- Independent checks pass.
- Production verified.
- Compliance complete.
- No known unresolved critical/high defects.
- Deployment freeze ready.

GREEN does not guarantee hidden-test success.

---

# 31. FINAL GO/NO-GO CHECKLIST

## A. Rule compliance

- [ ] Official amendments checked.
- [ ] Repository created after reveal.
- [ ] All project source written during competition.
- [ ] No prohibited outside-team assistance.
- [ ] AI usage disclosed.
- [ ] Third-party components credited.
- [ ] Team understands submitted code.

## B. Requirements

- [ ] Every official requirement has a traceability row.
- [ ] Every endpoint documented.
- [ ] Exact schemas verified.
- [ ] Constraints verified.
- [ ] Ambiguities resolved or documented.
- [ ] No unsupported assumptions treated as official rules.

## C. Correctness

- [ ] All public tests pass.
- [ ] Core business logic correct.
- [ ] Exact statuses verified.
- [ ] Exact field names verified.
- [ ] Exact types verified.
- [ ] Required error behavior verified.
- [ ] Minimum and maximum boundaries verified.
- [ ] Sorting and tie-breaking verified.
- [ ] Numerical precision verified where applicable.
- [ ] Independent oracle or rigorous invariants checked.
- [ ] Random failures converted into regression cases.
- [ ] State transitions verified where applicable.
- [ ] Concurrency verified where applicable.
- [ ] No unexplained unexpected 5xx.

## D. Performance

- [ ] Maximum valid input tested.
- [ ] Worst-case valid structure tested.
- [ ] Official response-time limits met.
- [ ] Local performance measured.
- [ ] Remote performance measured.
- [ ] No obvious unbounded resource growth.
- [ ] No unnecessary external calls.

## E. Production

- [ ] Public HTTPS works.
- [ ] GET /health returns HTTP 200.
- [ ] TLS verified.
- [ ] No accidental redirects.
- [ ] Remote public tests pass.
- [ ] Remote critical regression passes.
- [ ] Production environment verified.
- [ ] No debug mode.
- [ ] No local-only dependencies.
- [ ] Restart behavior checked before deadline.
- [ ] Deployed commit matches intended commit.

## F. Reliability

- [ ] Hosting will not sleep.
- [ ] Billing covers evaluation.
- [ ] URL will not expire.
- [ ] Credentials will not expire.
- [ ] Required storage remains available.
- [ ] Automatic redeployment disabled.
- [ ] Artifact pinned.
- [ ] No scheduled rebuilds that could change production.
- [ ] Freeze plan understood.

## G. Submission

- [ ] README complete.
- [ ] Repository access correct.
- [ ] Base URL copied correctly.
- [ ] Commit hash copied correctly.
- [ ] Evidence log saved.
- [ ] Team leader approves submission.
- [ ] Official form submitted before deadline.
- [ ] Confirmation preserved.
- [ ] Deployment unchanged after deadline.

---

# 32. EMERGENCY AND CONTINGENCY STRATEGY

## 32.1 If time is running out

Prioritize:

1. Required endpoints.
2. Correct contract.
3. Correct core logic.
4. Public tests.
5. Critical boundary/error cases.
6. Working HTTPS deployment.
7. Submission compliance.
8. Worst-case performance verification.
9. Remaining advanced tests.

Drop first:

- Optional mutation testing.
- Elaborate CI.
- Unnecessary dashboards.
- Optional abstractions.
- Deep unrelated security testing.
- Extensive profiling without a demonstrated bottleneck.
- Nonessential refactoring.

Never drop mandatory functionality or knowingly fake outputs.

## 32.2 If the algorithm is too slow

- Confirm the measured bottleneck.
- Recheck complexity.
- Remove redundant work.
- Improve data structures.
- Use a more efficient correct algorithm if necessary.
- Re-run independent verification.
- Avoid unverified approximations.

## 32.3 If the primary host fails before deadline

- Diagnose the issue.
- Use the account-ready fallback if necessary.
- Deploy the exact intended commit.
- Verify public HTTPS.
- Re-run remote critical tests.
- Update submission details only according to official resubmission rules.

## 32.4 If public tests disagree with our interpretation

- Re-read the exact requirement.
- Manually recompute the example.
- Ask an independent reviewer.
- Inspect framework behavior.
- Request official clarification if needed.
- Record the decision.
- Add a regression test.

## 32.5 If AI agents disagree

Do not resolve by majority vote alone.

Resolve using:

- Official text.
- Official examples.
- Mathematical proof.
- Independent reference implementation.
- Reproducible evidence.

## 32.6 If a critical bug is found near deadline

Before submission:

Fix if enough time remains for targeted and remote regression.

After submission but before deadline:

Follow official resubmission rules.

After deadline:

Do not modify deployment without organizer authorization.

---

# 33. EVIDENCE GAPS AND ORGANIZER CLARIFICATIONS

The original research identified several unresolved issues.

## 33.1 Highest-priority questions

1. Are multiple submissions allowed before 10:00 PM?
2. Which submission determines the tie-break timestamp?
3. Does a same-artifact restart count as a deployment change?
4. How are provider-initiated restarts treated?
5. Is passive read-only uptime monitoring permitted?
6. When must repository access be granted to organizers?
7. Are hosted AI inference APIs permitted under the specific
   Mission 01 problem conditions?

## 33.2 Unknown grader details

Do not assume:

- Exact hidden inputs.
- Hidden test count.
- Test ordering.
- Concurrency.
- Geographic region.
- State reset model.
- Numeric tolerance.
- Malformed-input coverage.
- Response comparison algorithm.
- Scoring weights.

Use the released specification and official clarifications.

## 33.3 Amendment awareness

The earlier research identified a registration closing-time difference
between rulebook v1.0 and the live official event page.

This demonstrates that official information may be updated.

Check the official event website and Facebook before the round.

---

# 34. REFERENCES

## 34.1 Primary competition sources

1. Byte City AI Hackathon — RUET CSE Fest 2K27,
   Official Rulebook v1.0, 10 pages.
   - Mission 01 rules: especially page 5.
   - Submission and repository rules: pages 5–6.
   - Allowed/prohibited activities: pages 6–7.
   - Official communication and amendments: page 9.

2. Official hackathon page:
   https://csefest.ruet.ac.bd/events/hackathon

3. Official Facebook:
   https://www.facebook.com/ruetcsefest

## 34.2 Consolidated research sources

4. Byte City AI Hackathon — RUET CSE Fest 2K27:
   Mission 01 Pre-Competition Deep Research Report.

   Relevant sections:
   - Competition rules and intelligence: 1–4.
   - Problem categories and algorithms: 5–8.
   - Technology and hosting: 9–11.
   - Team preparation and execution: 12–15.
   - Testing and verification: 16–18.
   - Evidence gaps and references: 19–22.

5. RUET Byte City Mission 01 — Complete Testing Master Plan.

   Relevant sections:
   - Complete testing taxonomy.
   - Requirements-to-tests system.
   - Independent multi-agent QA workflow.
   - Performance, reliability and production gates.
   - Four-hour execution strategy.
   - Final go/no-go checklist.

The original reports contain the detailed web citations for historical
competitions, framework behavior, hosting observations and testing research.

This playbook consolidates their substantive findings rather than
reproducing every individual citation.

## 34.3 Historical challenge references

- SUST CSE Carnival 2026 — QueueStorm Investigator.
  Participant repositories; medium provenance.

- BUP CSE Fest 2026 — GridWise.
  Participant repositories; medium provenance.

- Rinha de Backend challenge series.

- Battlesnake developer documentation:
  https://docs.battlesnake.com/

- Twelve Dollar Server Challenge.

- Multicore Server Challenge.

- Juntos Somos Mais backend challenge.

These are analogs, not evidence of the actual Byte City problem.

## 34.4 Testing standards and methodology

- ISO/IEC/IEEE 29119 — Software Testing.
- ISTQB testing terminology and test design techniques.
- NIST combinatorial testing and ACTS.
- OWASP API Security guidance.
- RFC 9110 — HTTP Semantics.

Useful reference websites:

- https://www.istqb.org/
- https://csrc.nist.gov/
- https://owasp.org/www-project-api-security/
- https://www.rfc-editor.org/rfc/rfc9110

## 34.5 Framework documentation

- FastAPI: https://fastapi.tiangolo.com/
- Flask: https://flask.palletsprojects.com/
- Express: https://expressjs.com/
- Fastify: https://fastify.dev/
- Go: https://go.dev/doc/
- Spring: https://spring.io/
- Rust: https://www.rust-lang.org/

## 34.6 Testing documentation

- pytest: https://docs.pytest.org/
- HTTPX: https://www.python-httpx.org/
- Hypothesis: https://hypothesis.readthedocs.io/
- Schemathesis: https://schemathesis.io/
- coverage.py: https://coverage.readthedocs.io/
- mutmut: https://mutmut.readthedocs.io/
- k6: https://grafana.com/docs/k6/

## 34.7 Hosting documentation

- Railway: https://docs.railway.com/
- Render: https://render.com/docs
- Fly.io: https://fly.io/docs/
- Google Cloud Run: https://cloud.google.com/run/docs
- AWS Lightsail: https://aws.amazon.com/lightsail/
- DigitalOcean: https://docs.digitalocean.com/
- GOTMYHOST: https://gotmyhost.com/

Verify current platform policies and pricing directly.

---

# 35. FINAL OPERATING PRINCIPLES

## Principle 1: The specification is the authority

Not framework defaults.

Not historical competitions.

Not AI-generated assumptions.

Not this playbook.

## Principle 2: Correctness is observable

A correct-looking implementation is insufficient.

Verify actual HTTP responses and independently justified outputs.

## Principle 3: Independent verification matters

Tests that reproduce the implementation's assumptions can reproduce
its mistakes.

Use independent expected outputs, reference solvers and reviewers.

## Principle 4: Test quality matters more than test quantity

A small test suite that detects critical defects is more valuable
than thousands of weak assertions.

## Principle 5: Simplicity improves reliability

Do not introduce architecture that the problem does not require.

## Principle 6: Deployment is part of correctness

A correct local solution that is unreachable, slow or unstable
can fail automated evaluation.

## Principle 7: Preserve the final artifact

After the deadline, production must remain online and unchanged.

## Principle 8: Never fabricate confidence

Report measured evidence.

Do not claim hidden-test passes, scoring weights or qualification
probabilities that cannot be observed.

## Principle 9: Respect competition integrity

All project implementation must occur during the permitted round.

Only use allowed assistance.

Test our own systems.

## Principle 10: Make legitimate hidden tests boring

Translate every official requirement into:

- A clear interpretation.
- A correct implementation.
- An independent test.
- A production verification.
- A preserved evidence record.

That is our competition strategy.

---

# ONE-PAGE TEAM REMINDER

Before 6 PM:

- Read rules.
- Verify accounts.
- Assign roles.
- Choose familiar infrastructure.
- Prepare planning notes only.
- Do not write contest source.

6 PM:

- Read the entire specification.
- Extract every requirement.
- Identify constraints and ambiguities.
- Create the fresh repository.
- Select the simplest correct architecture.

During implementation:

- Develop core logic and independent tests in parallel.
- Deploy early.
- Verify exact HTTP behavior.
- Test boundaries and adversarial valid inputs.
- Compare against independent oracles.
- Measure worst-case performance.

Before 10 PM:

- Complete critical regression.
- Verify remote HTTPS.
- Verify health.
- Verify deployed commit.
- Complete README and disclosures.
- Freeze deployment.
- Submit with time remaining.

After 10 PM:

- Do not change the deployment.
- Preserve availability through December 14, 10 PM.
- Follow official organizer instructions.

---

END OF MASTER PLAYBOOK
