# Fact and feature engine

[Project home](../README.md) · [Rule Language, §2](../Night_Watch_Rule_Language.pdf) · [Verification](QA_FINAL_REPORT.md)

**Workstream:** Syed Mohammed Sazid Ullah.

## Resolver

The resolver exposes the official vocabulary of **93 keywords** through [`app/features/`](../app/features/).

| Family | Count | Where the value comes from |
| --- | ---: | --- |
| Event paths | 36 | Fields on the current event |
| Built-ins | 8 | Current event, available balance, recent history, or confirmed fraud payees |
| History features | 49 | Registry-defined counts, sums, maxima, distinct counts, latest values, and elapsed minutes |

```python
from app.features import KEYWORDS, is_known_fact, resolve_fact

# ctx is the FactContext prepared for the current event.
value = resolve_fact("f.out_sum_30m", ctx)
known = is_known_fact("f.out_sum_30m")
description = KEYWORDS["f.out_sum_30m"]
```

[`FactContext`](../app/contracts.py) carries the current event, an earlier processed history tuple in sequence order, the source account's pre-event available balance, and the night's confirmed fraud payees. The resolver reads this context without changing it. Unknown names return `None`. The evaluator handles fact selection and the HTTP API defines which facts to echo. [API reference](API.md)

## Built-ins

| Keyword | Applies to | Value |
| --- | --- | --- |
| `account.balance` | Outgoing events | Available balance before the event. |
| `txn.hour` | Outgoing events | Hour of the event's Dhaka timestamp. |
| `txn.geo_is_home` | Transfer, cash-out | Whether the event geography exactly matches the customer's home geography. |
| `txn.amount_pct_of_monthly_avg` | Outgoing events | Integer floor of `amount * 100 / max(1, avg_monthly_out)`. |
| `counterparty.is_new` | Transfer | Whether `first_seen` is null. |
| `counterparty.first_seen_days` | Transfer | Days since `first_seen` on the Dhaka calendar, or null if missing. |
| `counterparty.confirmed_fraud` | Transfer | Whether a FRAUD verdict previously flagged that payee in the current session. |
| `counterparty.mins_since_beneficiary_add` | Transfer | Whole elapsed minutes since this customer last saved this payee, or null if absent. |

Built-ins return `null` outside their supported event types. [Built-in implementation](../app/features/builtin.py)

## Rolling features

[`registry.py`](../app/features/registry.py) defines each historical feature's event types, matching key, time window, predicate, value field, aggregation, and current-event inclusion. [`aggregations.py`](../app/features/aggregations.py) executes those definitions consistently.

- The window for an event at `t` includes both endpoints of `[t - window, t]`, using `ts` at exact second precision. Elapsed minutes round down.
- A missing current matching key yields `null`. Keys and counted distinct values use strict typed equality.
- With a defined matching key and no qualifying values, count, sum, and distinct yield 0. Max, latest, and minutes-since yield `null`.
- Latest selects the qualifying event with the newest `ts`, breaking a timestamp tie in favor of the later history entry. A missing field on that event yields `null`. An empty string remains a value.
- All history features use earlier processed events. The six inclusive variants also consider the current event if it qualifies: `f.agents_90m`, `f.card_max_120m`, `f.cp_senders_30m`, `f.out_sum_30m_inc`, `f.senders_15m`, and `f.senders_to_cp_60m`.
- Processed declines and holds remain part of history, including frozen-account and insufficient-funds attempts. The banking sequencer excludes invalid, skipped, and duplicate deliveries, including retries with a new delivery timestamp.

## Cache and verification

The aggregator indexes each history tuple by event type and pre-parsed timestamp. A 64-entry LRU holds a strong reference to each cached tuple and verifies its identity on lookup. A lock protects cache access and insertions. The integration regression test detects drift between the feature registry and the compiler's keyword table.

```sh
python -m pytest tests/features -q
python scripts/audit_registry.py
python scripts/bench_features.py
```

The benchmark uses 2,000 synthetic events across 50 accounts and sums time for all 49 feature calls. The [verification report](QA_FINAL_REPORT.md) records the measured time, replay, and concurrency checks.

Development used Claude for code generation and review.
