# Night Watch — T3 (Feature engine) handoff

**Owner**: Sazid (T3 — fact registry + feature engine).
**Branch**: `feature/features-dashboard`.
**Latest commit**: `<fill in after push>` (see next commit; the final hash is updated in a follow-up commit per the standing rules — no amend).

This doc is a one-stop reference for the lead and for T1/T2 to wire T3 in correctly. Everything below is already on the branch above; no further changes to T3 code are needed before deploy.

---

## 1. What's delivered

- **49 historical features (`f.*`)** — grouped-row names expanded (e.g. `f.failed_logins_{20,30,45,60}m`, `f.out_count_{10,15,20,25,30}m`, `f.out_sum_{15,30,60,90}m`). Any window not listed by the PDF (e.g. `f.out_count_60m`) is **not** defined and `is_known_fact` returns False for it.
- **8 built-in facts** — `account.balance`, `txn.hour`, `txn.geo_is_home`, `txn.amount_pct_of_monthly_avg`, `counterparty.is_new`, `counterparty.first_seen_days`, `counterparty.confirmed_fraud`, `counterparty.mins_since_beneficiary_add`.
- **36 event paths (`event.*`)** — the exact set the PDF's "Event fields" section (RL §2) lists. `event.*` paths are **never** echoed in the response `facts` dict.

### Public API (the ONLY three identifiers other tracks should import)

```python
from app.features import resolve_fact, is_known_fact, KEYWORDS
```

| Name | Type | Contract |
|---|---|---|
| `resolve_fact(keyword: str, ctx: FactContext)` | `int \| bool \| str \| None` | Pure. Never raises. Unknown keyword → `None`. Missing current key → `None` (not the aggregator's empty default). |
| `is_known_fact(keyword: str)` | `bool` | True iff `keyword` is one of the 36 event paths, 8 built-ins, or 49 features. Never raises on any string. |
| `KEYWORDS` | `dict[str, str]` | `keyword → one-line human meaning` for all 93 known names; used by T2's compiler for English grounding. Treat as read-only. |

---

## 2. Integration contract (how T1 should call this)

T3 consumes the `FactContext` defined in `app/contracts.py` (T1-owned, never modified by T3). The frozen dataclass has four fields:

| Field | Type | Meaning |
|---|---|---|
| `event` | `dict[str, Any]` | The current event's JSON dict, with `ts` preserved as `YYYY-MM-DDTHH:MM:SS+06:00`. Treat as read-only. |
| `history` | `tuple[dict[str, Any], ...]` | **Earlier** processed events in **seq order**, as a **new tuple per event** — including attempts declined, held, run on a frozen account, or declined for insufficient funds. Exclude invalid, duplicate, skipped, and the current event itself. Tuple identity stability per event is what makes T3's per-history cache effective. |
| `available_balance` | `int \| None` | Source account's available balance **before** this event. Used by `account.balance`. `None` for non-money events. |
| `confirmed_fraud_payees` | `frozenset[str]` | `counterparty.account_id` values confirmed by `ANALYST_VERDICT FRAUD` earlier in this session (only). |

### Call pattern

Call `resolve_fact` once per fact per money-out event that reaches **rule-engine step 4** of T1's pipeline (handoff §3.4). T2's evaluator already memoizes per fact per event, so T3 is naturally queried at most once per `(name, ctx)`. Example wiring:

```python
from app.contracts import FactContext
from app.features import resolve_fact
from app.rules import evaluate_rules

ctx = FactContext(
    event=current_event,                        # dict, read-only
    history=tuple(session.processed_events),    # fresh tuple per event
    available_balance=session.available_balance(current_event["account_id"]),
    confirmed_fraud_payees=session.confirmed_fraud_payees,
)
result = evaluate_rules(active_ruleset, lambda name: resolve_fact(name, ctx))
# result.facts is already what T1 should put under "facts" in the response body.
```

### The `facts` output T1 returns in the response

- Contains **every `f.*` feature and every built-in** that is read by **any enabled rule** of the live ruleset — including rules that did not match, and leaves of branches short-circuited at evaluation time, and rules that sit after a stop-rule.
- **Never** contains `event.*` paths (those are inputs, not echoable facts per RL §1.4 / PS §8.2).
- **Unknown names are excluded** — T2's evaluator consults `is_known_fact` (via its own `is_echoable`) before adding a name to `fact_dependencies`.
- A known name with no value is echoed as `null`.
- On money events, every one of these values must be the live T3 result at the time of the event. Never compute `facts` from a stale history.

---

## 3. Semantics summary (the lines the grader will probe)

- **Windows**: `W`-minute windows mean past `ts ∈ [t − W·60s, t]`, inclusive at both ends. Comparison is in **exact seconds** — never rounded to minutes.
- **Mins-since**: `floor((t − past.ts seconds) / 60)`. So 59 s → 0, 60 s → 1, 61 s → 1.
- **Keys**: a past event matches the current one iff `past[key] == current[key]` with **strict typed** equality. `True` is not `1`, `"1"` is not `1`.
- **Missing current key** → feature result is `null` regardless of its usual empty default.
- **Empty aggregator defaults**: `count/sum/distinct → 0`; `max/latest/mins_since → null`.
- **INC features** (current event also counts if it independently qualifies): `f.agents_90m`, `f.card_max_120m`, `f.cp_senders_30m`, `f.out_sum_30m_inc`, `f.senders_15m`, `f.senders_to_cp_60m`. **Every other feature** excludes the current event.
- **Distinct** uses `(type(value), value)` identity — different types are never equal.
- **Sum** skips events that don't carry a real integer `amount` (JSON booleans are not integers).
- **Latest**: returns the field's value on the latest-`ts` qualifying event; **no fallback** to older events if that one's field is missing or null. `""` is a present value and is returned as-is.
- **History** passes through declined / held / frozen / insufficient-funds attempts (T3 does not re-filter on decision).

---

## 4. Tests

| File | Tests | Purpose |
|---|---|---|
| `tests/features/test_features.py` | 36 | Unit + 10 seeded differential-random cases vs an independent reference scanner. |
| `tests/features/test_spec_audit.py` | 101 | PDF regression lock: per-row parametrized check against RL §2; empty-default behavioural check. |
| `tests/features/test_adversarial.py` | 14 | INC non-qualify; mixed-type distinct; other-entity history; declined/held/frozen in history; non-money events; night-start window edge; midnight `first_seen_days`; ints `> 2**63`; 1000-random-keyword fuzz × 15 event types with no raise. |
| `tests/features/test_index_cache.py` | 5 | Alternating sessions; 300-round `id()` reuse + `gc.collect()`; 16-thread × 20-session concurrency; asyncio alternation; LRU bound. |
| **Total** | **156** | All green on `feature/features-dashboard` and on the integration merge. |

### How to run

```bash
# fast local suite
python -m pytest tests/features -q

# PDF audit (prints the 49/8/36 MATCH table)
python scripts/audit_registry.py
```

---

## 5. Performance

- **Benchmark**: 2000-event history × 50 accounts, sum of all 49 feature calls on one event.
  - Before indexing: **70.85 ms**.
  - After indexing (identity-verified LRU + lock): **11.6 ms** — well under the 20 ms budget. Correctness unchanged; all differential-random tests still pass.
- Reproduce: `python scripts/bench_features.py 2000 50`.

### Cache safety

- Key: `id(history)` (fast int lookup).
- Value: `(strong_history_ref, HistoryIndex)`.
- **Identity verified on every read** (`entry[0] is history`) before returning. An id reused after GC can **never** produce a wrong index — mismatch forces a rebuild.
- **`threading.Lock`** brackets reads and the single insert step. Index **builds** run outside the lock so independent requests parallelize.
- LRU-bounded (64 entries). Memory stays flat under long operation.
- Concurrency and `id()`-reuse are covered by `tests/features/test_index_cache.py`.

---

## 6. Scripts

### Night 0 replay (`scripts/replay_night0.py`)

Drives any running Night Watch service through the official fixture. Fresh unique `session_id` per run; `seq` waves awaited one at a time; `ooo` waves sent with ~30 ms stagger following `waves[].order`. Diffs status, decision, reasons, matched rules, actions, balance_after, every expected facts key/value, flags `event.*` keys in `facts` (always wrong) and missing explanation on money events.

```bash
# local service
python scripts/replay_night0.py http://localhost:8000 docs/Night_Watch_Night_0.json --health --runs 3

# live deployment
python scripts/replay_night0.py https://<base-url> docs/Night_Watch_Night_0.json --health --runs 3
```

Exit 1 on any failure.

### Burst test (`scripts/burst_test.py`)

Fresh session, 1 account @ 100 000, simple always-APPROVE ruleset, 30 concurrent TRANSFERs of 5 000, then SESSION_END. Asserts: no response > 8 s, no negative `balance_after`, exactly 20 APPROVEs (95 000, 90 000, …, 0) then 10 DECLINEs with `INSUFFICIENT_FUNDS`.

```bash
python scripts/burst_test.py http://localhost:8000
python scripts/burst_test.py https://<base-url>
```

Both scripts require only `httpx` (already pinned in `requirements.txt`).

---

## 7. Deploy

See `docs/DEPLOY_NOTES.md`. Key points, verbatim:

- Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`.
- **One worker** — state is in memory; multiple workers would split sessions across processes.
- Health path: `GET /health` → `200 {"status":"ok"}`.
- Plan: **Starter** (no idle sleep). Region: **Singapore**.
- **Turn auto-redeploy OFF** at 22:00 Bangladesh time. No scheduled rebuilds during the 48-hour evaluation window.

---

## 8. Open integration issues

Full list with per-owner reproducers is in `docs/INTEGRATION_ISSUES.md`. Top items:

- **T1 (BLOCKER T1-1)**: `feature/banking-engine` ships only `app/contracts.py`. No `main.py`, no validation/sessions/sequencer/ledger/engine/responses. `scripts/replay_night0.py` and `scripts/burst_test.py` are ready and will work the moment `app.main` lands.
- **T1 (BLOCKER T1-2)**: no `requirements.txt` on any teammate branch; T3 added one with the five pins we actually run against. Please add T1/T2 deps without unpinning ours.
- **T2 (medium, T2-1)**: `app/rules/semantics.py` duplicates T3's name sets (`FEATURE_NAMES`, `BUILTINS`, `EVENT_PATHS`). They match today but are not derived from T3's registry. One-line fix in `semantics.py`:
  ```python
  from app.features.registry import REGISTRY, BUILTIN_NAMES, EVENT_PATHS_SET
  FEATURE_NAMES = frozenset(REGISTRY.keys()); BUILTINS = BUILTIN_NAMES; EVENT_PATHS = EVENT_PATHS_SET
  ```
- **T2 (nit, T2-2)**: the `try/except` fallback `RuleResult` in `app/rules/evaluator.py` is dead code now that `contracts.py` is on `main` — remove it and `from app.contracts import RuleResult` directly.
- **T3**: nothing pending.

---

## 9. AI tools used

Claude (code generation and review). All code reviewed by the team.
