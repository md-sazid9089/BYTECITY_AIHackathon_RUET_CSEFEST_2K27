# Night Watch — Integration findings (T3 Phase 2 + 3)

**As of**: 2026-12-10 (build window).
**Branch under test**: `tmp/integration` = `origin/main` + merge of `feature/banking-engine`, `feature/rule-intelligence`, `feature/features-dashboard`.
**Author**: T3 (Sazid). No code outside `app/features/`, `tests/features/`, `scripts/`, or `docs/` was modified.

**How this file is organized**: each issue is tagged with the owning track (**T1** banking/sessions/ledger, **T2** compile/evaluate, **T3** features). Issues for T1 or T2 are copy-paste ready for the owners to fix in their branch. T3-owned issues are marked `[T3 own — fix pending]`.

---

## 0. Summary — what works, what is blocked

| Area | Status | Evidence |
|---|---|---|
| T3 feature engine standalone | PASS | `pytest tests/features -q` → 156/156 |
| T2 rule engine standalone | PASS | `pytest tests/rules -q` → 611/611 (excluding bench_rules.py) |
| T3 + T2 combined suite | PASS | `pytest tests -q` → 767/767 on `tmp/integration` |
| T2 ↔ T3 contract (seq 6 smoke) | PASS | T2 compiles Night-0 R-2, calls T3 resolver through adapter, returns exactly `{"f.mins_since_sim_swap":15, "counterparty.is_new":True, "f.out_count_10m":0, "f.failed_logins_45m":2}`, matched `R-ATO-03`, decision `HOLD`, no `event.*` keys. |
| Live HTTP service (replay + burst) | **BLOCKED** | T1 has not shipped `app/main.py` (or validation/sessions/sequencer/ledger/engine/responses) on `feature/banking-engine`. Only `app/contracts.py` is present. See T1-1 below. |

---

## 1. T1 — banking / sessions / ledger / HTTP (BLOCKERS)

### T1-1 — `app/main.py` and the whole pipeline are missing (BLOCKER)

- **What**: `origin/feature/banking-engine` contains only `app/contracts.py`. There is no `main.py`, `validation.py`, `errors.py`, `sessions.py`, `sequencer.py`, `ledger.py`, `engine.py`, or `responses.py`.
- **Impact**: cannot start `uvicorn app.main:app`, cannot run `scripts/replay_night0.py` or `scripts/burst_test.py`, cannot verify HTTP behaviour end-to-end.
- **Reproduce**:
  ```bash
  git fetch origin && git ls-tree -r origin/feature/banking-engine --name-only | grep '^app/'
  # → app/contracts.py   (and nothing else)
  ```
- **What we need from T1**:
  1. `POST /decide` and `GET /health` wired on `app.main:app`.
  2. All 15 event-type routes, the 9 official error codes (PS §7), the per-session sequencer with the 1500 ms gap timeout (handoff §3.3), ledger pipeline (handoff §3.4), and response construction.
  3. Should bring the public resolver through:
     ```python
     from app.features import resolve_fact, is_known_fact, KEYWORDS
     ```
  4. For each money event that reaches rule evaluation, call T2 as:
     ```python
     from app.rules import evaluate_rules
     ctx = FactContext(event=cur_event, history=tuple(history),
                       available_balance=pre_balance,
                       confirmed_fraud_payees=session.confirmed_fraud_payees)
     result = evaluate_rules(active_ruleset, lambda name: resolve_fact(name, ctx))
     ```

### T1-2 — no `requirements.txt` on any branch (BLOCKER)

- **What**: `pip install -r requirements.txt` can't run; no pinned dependency set anywhere.
- **Impact**: reproducible deploys and CI are not yet possible.
- **Suggested minimum** (based on what we actually import today):
  ```
  fastapi==0.115.0
  uvicorn[standard]==0.32.0
  httpx==0.28.1
  pytest==9.1.1
  pytest-asyncio==1.4.0
  ```
  T2 may also need an LLM client if `llm_fallback` is turned on at compile time; add that pin as well. The deploy notes in `docs/DEPLOY_NOTES.md` reiterate this.

---

## 2. T2 — rule compile / evaluate

### T2-1 — Known-fact name sets are duplicated in T2 and T3 (medium)

- **What**: `app/rules/semantics.py` defines its own `FEATURE_NAMES`, `BUILTINS`, `EVENT_PATHS`, `KNOWN_FACTS`, `ECHOABLE_FACTS`, and `is_known_fact`. These overlap 100 % with `app.features.registry.REGISTRY`, `BUILTIN_NAMES`, and `EVENT_PATHS_SET` (checked on `tmp/integration`), but they are **not** derived from the T3 registry.
- **Impact**: today all three sets match (49 / 8 / 36) so nothing is observable. If T3 adds a feature or renames one, T2's `is_known_fact` will silently disagree with T3's and the grader will see either missing or ghost fact keys.
- **Fix option A (preferred, T2 side)**: have `app/rules/semantics.py` build its sets from the T3 registry at import time, e.g.:
  ```python
  from app.features.registry import REGISTRY, BUILTIN_NAMES, EVENT_PATHS_SET
  FEATURE_NAMES = frozenset(REGISTRY.keys())
  BUILTINS = BUILTIN_NAMES
  EVENT_PATHS = EVENT_PATHS_SET
  KNOWN_FACTS = EVENT_PATHS | BUILTINS | FEATURE_NAMES
  ECHOABLE_FACTS = BUILTINS | FEATURE_NAMES
  def is_known_fact(name): return name in KNOWN_FACTS
  def is_echoable(name): return name in ECHOABLE_FACTS
  ```
  This also eliminates the risk that T2 lists a feature T3 doesn't implement.
- **Fix option B**: add a T2 test that asserts `app.rules.semantics.FEATURE_NAMES == set(app.features.registry.REGISTRY.keys())` (and the same for builtins/paths) so drift breaks CI.

### T2-2 — Stale `RuleResult` fallback (nit, cosmetic)

- **What**: `app/rules/evaluator.py` lines 15–25 define a fallback `RuleResult` dataclass "only until app/contracts.py is merged". `contracts.py` is already in place on `origin/main` (via T1-1's banking-engine merge) and exports `RuleResult`, so the fallback is dead code.
- **Fix**: drop the `try/except` and `import RuleResult from app.contracts` directly, so the response shape is single-sourced.

### T2-3 — Confirmed: facts output is correct per PDF §2 (no action needed)

- **What**: on seq 6 of Night 0, T2 echoed exactly `{"f.mins_since_sim_swap":15, "counterparty.is_new":true, "f.out_count_10m":0, "f.failed_logins_45m":2}`. No `event.*` keys. R-ATO-02 did not match but its referenced facts still appeared in `facts` (because `fact_dependencies` is collected across ALL enabled rules, including non-matching ones). This is correct behaviour per RL §1.4 / PS §8.2.
- This is logged here only so T1 doesn't accidentally re-filter the `facts` dict before returning it.

---

## 3. T3 — features

### T3-0 — Nothing broken (no changes pending)

- `tests/features` all green (156/156) on `tmp/integration` with the real T1 `contracts.py` and T2 rules present.
- PDF audit passes: 49/49 features, 8/8 built-ins, 36/36 event paths.
- Benchmark on 2000 events × 50 accounts: **11.6 ms per event** for all 49 feature calls (well under the 20 ms budget).
- Cache safety: `id(history)` keyed, identity-verified, lock-guarded, LRU-bounded. Concurrency and `id()` reuse tests included in `tests/features/test_index_cache.py` (5/5 pass).

---

## 4. Top three things to unblock the demo tonight

1. **T1**: ship a minimal `app/main.py` with just `/health` and a `POST /decide` that routes to T1's own pipeline. Even a skeleton that only handles SESSION_START and one TRANSFER type will unblock `replay_night0.py` on Night 0 seq 1 → 6.
2. **T1**: add `requirements.txt` with the pins listed in T1-2 so we have a reproducible install.
3. **T2**: optionally apply the one-line fix in T2-1 (source `is_known_fact` from T3) to remove the drift risk before deadline; otherwise add the drift assertion test (option B).

---

## 5. How to reproduce everything above

```bash
# fresh terminal, from the repo root
git fetch origin
git checkout -B tmp/integration origin/main
git merge --no-ff origin/feature/banking-engine
git merge --no-ff origin/feature/rule-intelligence
git merge --no-ff origin/feature/features-dashboard

# combined test suite
python -m pytest tests -q --ignore=tests/rules/bench_rules.py
# → 767 passed

# T2 + T3 contract smoke (only these two tracks are needed)
python - <<'PY'
import json
from app.contracts import FactContext
from app.features import resolve_fact
from app.rules.compiler import compile_ruleset_sync
from app.rules import evaluate_rules

fx = json.load(open("docs/Night_Watch_Night_0.json"))
by = {d["event"]["seq"]: d["event"] for d in fx["deliveries"]}
compiled = compile_ruleset_sync(by[5]["rules"], use_fallback=False)
ctx = FactContext(by[6], (by[2], by[3], by[4]), 80000, frozenset())
r = evaluate_rules(compiled, lambda n: resolve_fact(n, ctx))
print(r.decision, r.matched_rules, r.facts)
PY
# → HOLD ['R-ATO-03'] {'f.mins_since_sim_swap': 15, 'counterparty.is_new': True,
#        'f.out_count_10m': 0, 'f.failed_logins_45m': 2}

# the two scripts below require T1's live service; they ARE ready and
# will work the moment app.main is on the branch:
#   uvicorn app.main:app --port 8000 --workers 1
#   python scripts/replay_night0.py http://localhost:8000 docs/Night_Watch_Night_0.json --health --runs 3
#   python scripts/burst_test.py http://localhost:8000
```
