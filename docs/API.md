# HTTP API

[Project home](../README.md) · [Problem Statement, §§5–10](../Night_Watch_Problem_Statement.pdf) · [Rule Language](../Night_Watch_Rule_Language.pdf)

## Endpoints

| Method | Path | Behavior |
| --- | --- | --- |
| `GET` | `/health` | Returns HTTP 200 and `{"status":"ok"}` independently of session and provider state. |
| `POST` | `/decide` | Accepts a single JSON object with `Content-Type: application/json`. The `type` field selects the event. |

## Request fields

Every event has the following envelope.

| Field | Type | Contract |
| --- | --- | --- |
| `session_id` | string | Use a unique ID for each night. |
| `seq` | positive integer | Start at 1 and increment by one for each new event. Use the original value when retrying. |
| `type` | string | One of the event names below. |
| `ts` | timestamp | Event time, in `YYYY-MM-DDTHH:MM:SS+06:00` format. |
| `received_at` | timestamp | Delivery time in the same format, at or after `ts`. It may differ on a retry. |

### Event types

| Type | Additional fields | Outcome |
| --- | --- | --- |
| `SESSION_START` | `config` | Initializes the night and compiles its initial ruleset. |
| `SESSION_END` | None | Ends the night. Stored responses remain available for retries. |
| `RULES_UPDATE` | `rules` | Compiles and replaces the whole ruleset. |
| `LOGIN` | `customer`, `device_id`, `geo`, `success` (boolean) | Records a login attempt. |
| `DEVICE_CHANGE` | `customer`, `old_device_id`, `new_device_id` | Records a device change. |
| `SIM_SWAP` | `customer` | Records a SIM swap. |
| `PASSWORD_RESET` | `customer`, `device_id`, `method` | Records a password reset. |
| `BENEFICIARY_ADD` | `customer`, `beneficiary` | Records a saved payee. |
| `TRANSFER` | Money fields, `rail`, `device_id`, `geo`, `counterparty`, optional `memo` | Makes an outgoing decision. Rail is `NPSB`, `BEFTN`, `RTGS`, or `INTERNAL`. |
| `MFS_CASHOUT` | Money fields, `agent_id`, `geo`, optional `memo` | Makes an outgoing decision. |
| `CARD_TXN` | Money fields, `card_id`, `merchant`, `entry_mode` | Makes an outgoing decision. Entry mode is `ONLINE` or `POS`. |
| `BILL_PAY` | Money fields, `biller_category` | Makes an outgoing decision. |
| `SALARY_CREDIT` | Money fields, `source` | Credits incoming funds. |
| `REMITTANCE_IN` | Money fields, `source_country` | Credits incoming funds. |
| `ANALYST_VERDICT` | `ref_seq` (integer), `verdict` (`FRAUD` or `LEGIT`) | Settles an open hold when applicable and records confirmed fraud payees. |

### Shared objects

- **Money fields.** Supply `customer`, `account_id`, and a positive integer `amount` in Taka. The account must belong to the supplied customer. An `INTERNAL` transfer also requires a registered destination account.
- **Customer.** Supply string `id`, `home_geo`, one `segment` (`STUDENT`, `SALARIED`, `BUSINESS`, `ELDERLY`, `EXPAT_FAMILY`, or `GENERAL`), one `age_band` (`18-25`, `26-35`, `36-45`, `46-59`, or `60+`), and integers `account_age_days`, `last_active_days`, and `avg_monthly_out`.
- **Counterparty and beneficiary.** Both carry string `account_id`, `bank`, and `name`. A counterparty also requires `first_seen` as a `YYYY-MM-DD` date or `null`. Optional `memo` accepts a string or `null`.
- **Merchant.** Supply string `id`, `category`, and `country`.
- **Session config.** Supply Dhaka timestamps `night_start` and `night_end`, integers `hold_capacity_per_hour` and `gap_timeout_ms`, `accounts` with one `account_id`, `customer_id`, and integer opening `balance` per account, and an initial `rules` object.
- **Ruleset.** Supply a string `version`, a `default` with `decision` and `reason`, and a `rules` array. Rules carry string `id`, integer `priority`, boolean `enabled`, and English `text`. See the [rule engine reference](T2_HANDOFF.md) for ordering and compilation.

## Example

Send this body to `POST /decide` to open a night with one account and an approval default. Wait for the acknowledgment before sending the next event.

```json
{
  "session_id": "readme-demo-001",
  "seq": 1,
  "type": "SESSION_START",
  "ts": "2026-12-10T22:30:00+06:00",
  "received_at": "2026-12-10T22:30:00+06:00",
  "config": {
    "night_start": "2026-12-10T22:30:00+06:00",
    "night_end": "2026-12-11T04:00:00+06:00",
    "hold_capacity_per_hour": 5,
    "gap_timeout_ms": 1500,
    "accounts": [
      {"account_id": "A-113", "customer_id": "C-113", "balance": 80000}
    ],
    "rules": {
      "version": "demo-1",
      "default": {"decision": "APPROVE", "reason": "NONE"},
      "rules": []
    }
  }
}
```

The HTTP 200 acknowledgment used by successful non-money events is:

```json
{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}
```

The following response is from sequence 6 of the [full Night 0 replay](../Night_Watch_Night_0.json), which starts its own session and includes a rules update.

```json
{
  "decision": "HOLD",
  "reason_codes": ["ACCOUNT_TAKEOVER"],
  "matched_rules": ["R-ATO-03"],
  "actions": [],
  "balance_after": 65000,
  "explanation": "Rules R-ATO-03 returned HOLD.",
  "facts": {
    "f.mins_since_sim_swap": 15,
    "counterparty.is_new": true,
    "f.out_count_10m": 0,
    "f.failed_logins_45m": 2
  }
}
```

Money responses use `APPROVE`, `HOLD`, or `DECLINE`. A freeze adds one `{"type":"FREEZE","account_id":"..."}` action. `balance_after` is the available balance after debits, credits, and reservations. If the event reaches the rule engine, `facts` contains the built-ins and historical features referenced by enabled rules, including references after a stop or in short-circuited conditions. A referenced value that is missing returns `null`. Raw `event.*` paths are excluded from the response. System decisions made before rule evaluation can omit `facts`.

The rule engine chooses the strictest matched decision, in the order `DECLINE` > `HOLD` > `APPROVE`. `matched_rules` includes every rule that matched during evaluation. `reason_codes` includes only reasons from rules with the winning decision, deduplicated in evaluation order. If those rules supply no reason other than `NONE`, the result is `["NONE"]`. If no rule matches, the configured default applies. Ledger checks can supply their own reasons, such as `INSUFFICIENT_FUNDS` or `HOLD_CAPACITY_EXCEEDED`.

## Errors and retries

An error body has one field, `{"error":"CODE"}`.

| HTTP | Code | When it occurs |
| --- | --- | --- |
| 400 | `MALFORMED_JSON` | The body cannot be parsed as a JSON object. |
| 400 | `MISSING_FIELD` | A required field is absent or has a disallowed null value. |
| 400 | `INVALID_FIELD` | A field has an invalid type or value, or violates account ownership or timestamp constraints. |
| 400 | `UNKNOWN_TYPE` | The event type is unsupported. |
| 400 | `UNKNOWN_SESSION` | The session has no registered start. |
| 400 | `UNKNOWN_ACCOUNT` | The source or internal destination account is absent from the session. |
| 409 | `PAYLOAD_MISMATCH` | The sequence is already buffered or stored and a field other than the top-level `received_at` differs. |
| 409 | `STALE_SEQ` | The sequencer has already moved past the missing sequence. |
| 422 | `COMPILATION_FAILED` | A start or rules update could not be fully compiled. |
| 501 | `NOT_IMPLEMENTED` | The implementation rejects a new sequence after session end, or cannot evaluate a payment because required modules are missing. |
| 504 | `REQUEST_TIMEOUT` | The request exhausted the service budget outside the ruleset compilation failure path. |

A 400 leaves state and sequence unchanged, so send a corrected event at the same sequence. A 422 consumes the sequence and is replayable. Retry with the same session ID, sequence, and JSON values, including extra fields. The duplicate comparison ignores object key order and the top-level `received_at`. Validation still requires a valid timestamp. A pending duplicate shares the original result and a completed duplicate receives the original status and body. The grader allows 8 seconds per request and uses a 1,500 ms gap wait. See the [banking engine](BANKING_STATUS.md) for the sequencer and ledger lifecycle.
