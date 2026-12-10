# Night Watch

Byte City AI Hackathon — Mission 01 (RUET CSE Fest 2K27). A real-time, stateful banking rule engine behind one HTTP endpoint (`POST /decide`) plus `GET /health`.

<!-- T1 (banking/HTTP/sessions/ledger) and T2 (rule compile/evaluate) own their own sections of this file. Only the "Feature engine (T3)" section below is owned by T3. -->

## Feature engine (T3)

> Full handoff reference for integrators: [`docs/T3_HANDOFF.md`](docs/T3_HANDOFF.md).

The feature engine answers "what does this past tell us about the current event" with a fixed, PDF-defined vocabulary. T2's rule evaluator calls it for every fact it needs; the result dictionary is also what the service echoes back under `facts` in a money-event response.

### Purpose

Night Watch's rules reference three families of facts: 36 event paths on the current event, 8 built-in facts derived from the event and session, and 49 historical features over the night's processed events. T3 implements the last two families and exposes all three through a single resolver, so T2's evaluator doesn't need to know how any of them are computed.

### Public API

```python
from app.features import resolve_fact, is_known_fact, KEYWORDS

resolve_fact("f.out_sum_30m", ctx)   # -> int | bool | str | None
is_known_fact("f.out_count_60m")     # -> False  (name not defined; see KEYWORDS for the full list)
KEYWORDS["counterparty.is_new"]      # "True iff counterparty.first_seen is null (TRANSFER only)."
```

`ctx` is the frozen `FactContext` from `app/contracts.py` (T1's shared type). Every function is pure: no I/O, no global mutable state, never mutates `ctx.event` or `ctx.history`. Unknown keywords return `None` and never raise.

### Design: one generic aggregator, table-driven

`app/features/registry.py` encodes the 49 historical features as pure `FeatureSpec` rows (aggregator kind, event-type set, shared key, window in minutes, filter, aggregated field, INC flag). `app/features/aggregations.py` has exactly one aggregator that reads a spec and runs it. The six aggregator kinds and their empty defaults:

| Aggregator | Reads | Empty value |
|---|---|---|
| `count` | matching events | `0` |
| `sum` | `amount` on matching events, skipping missing | `0` |
| `max` | `amount` on matching events | `null` |
| `distinct` | `field` value on matching events, strict `(type, value)` identity | `0` |
| `latest` | `field` on the latest qualifying event (by `ts`); missing/null stays missing, `""` is present | `null` |
| `mins_since` | floor minutes from the latest qualifying event's `ts` to the current event's `ts` | `null` |

Windowing and keys follow the PDF exactly:

- A past event qualifies for a `W`-minute window iff its `ts` is in `[t − W·60s, t]`, inclusive at both ends, compared in exact seconds (never rounded).
- A past event matches the current one on a key iff `past[key] == current[key]` with strict typed equality: `True` and `1` are never equal, `"1"` and `1` are never equal.
- If the current event has no value at the key, the result is `null` (not the aggregator's empty default).
- "Earlier" means `ctx.history` only; six features carry the INC flag (`f.agents_90m`, `f.card_max_120m`, `f.cp_senders_30m`, `f.out_sum_30m_inc`, `f.senders_15m`, `f.senders_to_cp_60m`) and additionally include the current event when it independently qualifies.

### Built-in facts

`app/features/builtin.py` implements the 8 PDF built-ins. Each returns `None` on event types the PDF says it doesn't apply to:

| Keyword | Where it applies |
|---|---|
| `account.balance` | OUT only — passes through `ctx.available_balance` |
| `txn.hour` | OUT only — hour (0-23) of event `ts`, which is already Dhaka-local |
| `txn.geo_is_home` | TRANSFER / MFS_CASHOUT only — exact string match `event.geo == event.customer.home_geo` |
| `txn.amount_pct_of_monthly_avg` | OUT only — `floor(amount × 100 / max(1, avg_monthly_out))` |
| `counterparty.is_new` | TRANSFER only — `counterparty.first_seen is null` |
| `counterparty.first_seen_days` | TRANSFER only — `(event date in Dhaka − first_seen date).days`; `null` if `first_seen` is null |
| `counterparty.confirmed_fraud` | TRANSFER only — `counterparty.account_id in ctx.confirmed_fraud_payees` |
| `counterparty.mins_since_beneficiary_add` | TRANSFER only — floor minutes since the latest earlier BENEFICIARY_ADD of this customer whose `beneficiary.account_id` equals this transfer's `counterparty.account_id` |

### History semantics (shared with T1 / T2)

`ctx.history` contains **earlier processed events in seq order**, including attempts that were declined, held, run on a frozen account, or declined for insufficient funds. The aggregator reads `event.ts` (never `received_at`). Invalid, duplicate, skipped, and non-processed events are excluded by T1 before `ctx.history` is built.

### KEYWORDS for T2's compiler

`app.features.KEYWORDS` is a plain `dict[str, str]` mapping every known keyword (49 features + 8 built-ins + 36 event paths = 93 entries) to a one-line human meaning. T2's compiler uses it to ground English phrases against the official vocabulary. Unknown names in a rule are treated as missing per RL §1.4.

### History-index cache + safety

For a 2000-event history, the naive implementation re-parses every `ts` on every feature call (≈ 70 ms per event across all 49 features). The aggregator keeps a per-history index that:

- buckets events by `type`, pre-parses `ts` to integer seconds once;
- is stored keyed by `id(history)`, together with a **strong reference to the tuple itself**;
- is **identity-verified** on every read (`entry[0] is history`); a mismatch forces a rebuild, so `id()` reuse after GC can never return a stale/wrong index;
- is thread-safe: a module-level `threading.Lock` brackets reads and inserts; builds happen outside the lock;
- is LRU-bounded (64 entries) so memory stays flat under long operation.

With the cache in place, the same benchmark is **≈ 11.6 ms per event** — well under the 20 ms budget, with correctness unchanged (all differential tests still pass).

### Tests

`tests/features/` contains 156 tests in four files:

| File | What it covers |
|---|---|
| `test_features.py` | Night-0 seq 6 facts; window edge; mins_since 59/60/61; INC vs non-INC; distinct with INC; first-card max; threshold filters; `""` memo preservation; strict `True != 1`; cust_amt_60m skipping missing amounts; 10 seeded differential-random cases against a slow reference scanner. |
| `test_spec_audit.py` | PDF-regression lock: 49/49 features, 8/8 built-ins, 36/36 event paths must match the hand-transcribed RL §2 table byte-for-byte, with a behavioural empty-default check. |
| `test_adversarial.py` | INC with non-qualifying current; distinct across mixed types `"1"` vs `1` vs `True`; same-timestamp other-entity events; declined/held/frozen/insufficient events in history still counted; non-money events in history are benign; window exactly at night_start; `counterparty.first_seen_days` across midnight; ints `>2**63`; fuzz 1000 random keywords × 15 event types with no raise. |
| `test_index_cache.py` | Alternating two sessions with identical shape; 300 rounds of forced id reuse + gc; 16 threads × 20 sessions × 200 iterations with no cross-contamination; asyncio alternation; LRU bound. |

### How to run

```bash
# pinned deps (see requirements.txt, Phase-4 pins)
pip install -r requirements.txt

# feature-engine tests
python -m pytest tests/features -q

# PDF-audit printout
python scripts/audit_registry.py

# benchmark (defaults: 2000 events × 50 accounts)
python scripts/bench_features.py

# once T1's app/main.py is on the branch:
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
python scripts/replay_night0.py http://localhost:8000 docs/Night_Watch_Night_0.json --health --runs 3
python scripts/burst_test.py http://localhost:8000
```

### Known limitations

- **Latest-by-ts tie-breaking is unspecified**. For `latest` and `mins_since` when multiple qualifying events share the same `ts`, we pick the last seen in the bucket's history order (equivalently: the last one by seq, since valid streams have monotonic ts). The PDF does not define a tie-breaker; if the grader clarifies, change it in one place in `aggregations.run`.
- **Multiple-rule-match decision aggregation lives in T2**, not here. The feature engine does not know or care which rule won.
- **`ctx.history` is trusted** to be in seq order (handoff §2.3). We don't re-sort.
- **Compiler fact-name set is dual-sourced** today: `app/rules/semantics.py` has its own `FEATURE_NAMES / BUILTINS / EVENT_PATHS` sets that happen to match T3's exactly. If the two drift, T2 would list facts T3 can't resolve or vice versa. See `docs/INTEGRATION_ISSUES.md` T2-1 for the fix (import T3's registry in T2's semantics module).

### AI tools used

Claude (code generation and review); all code reviewed by the team.
