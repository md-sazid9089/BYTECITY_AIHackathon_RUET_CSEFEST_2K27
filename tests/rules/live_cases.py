"""Unseen rules for live model testing, with hand-built expected ASTs.

None of these texts appear elsewhere in the test suite.  ``alt`` lists other
ASTs that are equally correct under the Rule Language (checked by meaning).
``odd`` marks wording deliberately outside the deterministic grammar, so the
normal pipeline must use the model fallback.
"""


def L(fact, op, value=None):
    return {"fact": fact, "op": op, "value": value}


def ALL(*c):
    return {"all": list(c)}


def ANY(*c):
    return {"any": list(c)}


def NOT(c):
    return {"not": c}


def then(decision, reason, freeze=False):
    return {"decision": decision, "reason": reason, "freeze": freeze}


OUT = "(transfers, MFS cash-outs, card payments or bill payments)"
U = "unknown.*"  # any unknown.<name> is accepted

CASES = [
    dict(id="card-velocity",
         text="Decline it as card testing and don't check any further rules if the same card already made 3 or more card payments in the 5 minutes before this one, and the largest amount among the earlier card payments of the same card in the 30 minutes before this one is 500 Taka or less.",
         when=ALL(L("f.card_cnt_5m", "gte", 3), L("f.card_max_30m", "lte", 500)), then=then("DECLINE", "CARD_TESTING"), stop=True),
    dict(id="not-rail-and-amount",
         text="If both it is not the case that the transfer rail is one of RTGS and NPSB, and the amount is more than 200000 Taka, hold it for the analysts as mule activity, and keep checking the rest.",
         when=ALL(NOT(L("event.rail", "in", ["RTGS", "NPSB"])), L("event.amount", "gt", 200000)), then=then("HOLD", "MULE_ACTIVITY"), stop=False),
    dict(id="memo-or-new-big",
         text='Hold it as a social engineering scam and keep checking the rest when either the memo contains any of these, ignoring case: "lottery", "prize", "লটারি", or both it\'s a transfer to a payee this customer has never paid before and the amount as a percentage of the customer\'s average monthly outgoing amount is 500 or more.',
         when=ANY(L("event.memo", "contains_any", ["lottery", "prize", "লটারি"]),
                  ALL(L("counterparty.is_new", "eq", True), L("txn.amount_pct_of_monthly_avg", "gte", 500))),
         then=then("HOLD", "SOCIAL_ENGINEERING_SCAM"), stop=False),
    dict(id="unknown-risk-score",
         text="If the customer's risk score is 80 or more, decline it as an account takeover, freeze the account, and don't check any further rules.",
         when=L(U, "gte", 80), then=then("DECLINE", "ACCOUNT_TAKEOVER", True), stop=True),
    dict(id="unsupported-40m-window",
         text=f"If the account already made 4 or more outgoing payments {OUT} in the 40 minutes before this one, hold it as mule activity and keep checking the rest.",
         when=L(U, "gte", 4), then=then("HOLD", "MULE_ACTIVITY"), stop=False),
    dict(id="amount-vs-string",
         text='If the amount is equal to the string "50000", approve it with no fraud reason and keep checking the rest.',
         when=L("event.amount", "eq", "50000"), then=then("APPROVE", "NONE"), stop=False),
    dict(id="success-vs-number",
         text="If whether the login worked is the number 1, hold it as an account takeover and keep checking the rest.",
         when=L("event.success", "eq", 1), then=then("HOLD", "ACCOUNT_TAKEOVER"), stop=False),
    dict(id="missing-memo-named-payee",
         text='If the memo is missing or null and the payee\'s name is "Unknown", decline it as a social engineering scam, and keep checking the rest.',
         when=ALL(L("event.memo", "is_missing"), L("event.counterparty.name", "eq", "Unknown")), then=then("DECLINE", "SOCIAL_ENGINEERING_SCAM"), stop=False),
    dict(id="foreign-online-card",
         text='If the merchant\'s country is something other than "BD" and the card was used online, hold it as card testing and keep checking the rest.',
         when=ALL(L("event.merchant.country", "neq", "BD"), L("event.entry_mode", "eq", "ONLINE")), then=then("HOLD", "CARD_TESTING"), stop=False),
    dict(id="segment-none-of",
         text="If the customer's segment is none of salaried and business, and the amount is 100000 Taka or more, hold it for the analysts as mule activity, and keep checking the rest.",
         when=ALL(L("event.customer.segment", "not_in", ["SALARIED", "BUSINESS"]), L("event.amount", "gte", 100000)), then=then("HOLD", "MULE_ACTIVITY"), stop=False),
    dict(id="senders-incl",
         text="Hold it as mule activity and keep checking the rest when the number of different sending accounts among the transfers to the same payee account in the 60 minutes before this one, counting this one, is 3 or more.",
         when=L("f.senders_to_cp_60m", "gte", 3), then=then("HOLD", "MULE_ACTIVITY"), stop=False),
    dict(id="payers-excl",
         text="Hold it as mule activity and keep checking the rest when the number of different sending accounts among the earlier transfers to the same payee account in the 60 minutes before this one, not counting this one, is 3 or more.",
         when=L("f.payers_60m", "gte", 3), then=then("HOLD", "MULE_ACTIVITY"), stop=False),
    dict(id="agents-90m",
         text="If the number of different MFS agents among the MFS cash-outs of the same account in the 90 minutes before this one, including this one, is 3 or more, decline it as mule activity and don't check any further rules.",
         when=L("f.agents_90m", "gte", 3), then=then("DECLINE", "MULE_ACTIVITY"), stop=True),
    dict(id="dormant",
         text="If the customer was last active more than 180 days before tonight and the amount is 30000 Taka or more, hold it for the analysts as a dormant reactivation, and keep checking the rest.",
         when=ALL(L("event.customer.last_active_days", "gt", 180), L("event.amount", "gte", 30000)), then=then("HOLD", "DORMANT_REACTIVATION"), stop=False),
    dict(id="three-part-ato",
         text="Decline it as an account takeover, freeze the account, and don't check any further rules when all of these are true: the minutes since the customer's latest earlier password reset is 30 or less, the event was not made in the customer's home city, and either the minutes since the customer's latest earlier device change is 60 or less or the hour a clock in Dhaka showed when the event happened is 5 or less.",
         when=ALL(L("f.mins_since_reset", "lte", 30), L("txn.geo_is_home", "eq", False),
                  ANY(L("f.mins_since_device_change", "lte", 60), L("txn.hour", "lte", 5))),
         alt=[ALL(L("f.mins_since_reset", "lte", 30), L("txn.geo_is_home", "neq", True),
                  ANY(L("f.mins_since_device_change", "lte", 60), L("txn.hour", "lte", 5)))],
         then=then("DECLINE", "ACCOUNT_TAKEOVER", True), stop=True),
    dict(id="device-fails",
         text="If the number of earlier failed logins on the same device in the 30 minutes before this one is 5 or more, hold it as an account takeover and keep checking the rest.",
         when=L("f.dev_fail_30m", "gte", 5), then=then("HOLD", "ACCOUNT_TAKEOVER"), stop=False),
    dict(id="sum-30m-incl",
         text=f"If the sum of the amounts of outgoing payments {OUT} of the same account in the 30 minutes before this one, counting this one, is 150000 or more, decline it as mule activity, freeze the account, and don't check any further rules.",
         when=L("f.out_sum_30m_inc", "gte", 150000), then=then("DECLINE", "MULE_ACTIVITY", True), stop=True),
    dict(id="sum-30m-excl",
         text=f"If the sum of the amounts of the earlier outgoing payments {OUT} of the same account in the 30 minutes before this one is 150000 or more, decline it as mule activity, freeze the account, and don't check any further rules.",
         when=L("f.out_sum_30m", "gte", 150000), then=then("DECLINE", "MULE_ACTIVITY", True), stop=True),
    dict(id="confirmed-fraud-payee",
         text="Decline it as mule activity, freeze the account and don't check any further rules if the bank's analysts have already confirmed this payee as a fraudster.",
         when=L("counterparty.confirmed_fraud", "eq", True), then=then("DECLINE", "MULE_ACTIVITY", True), stop=True),
    dict(id="fresh-beneficiary",
         text="If the full minutes since this customer last added this payee as a beneficiary is 15 or less and the amount is at least 25000 Taka, hold it for the analysts as a social engineering scam, and keep checking the rest.",
         when=ALL(L("counterparty.mins_since_beneficiary_add", "lte", 15), L("event.amount", "gte", 25000)), then=then("HOLD", "SOCIAL_ENGINEERING_SCAM"), stop=False),
    dict(id="not-either",
         text="Approve it with no fraud reason and don't check any further rules when it is not the case that either the amount is more than 5000 Taka or it's a transfer to a payee this customer has never paid before.",
         when=NOT(ANY(L("event.amount", "gt", 5000), L("counterparty.is_new", "eq", True))), then=then("APPROVE", "NONE"), stop=True),
    dict(id="negative-balance",
         text="If what the customer could still spend from the account just before this event is less than -1, hold it for the analysts with no fraud reason, and keep checking the rest.",
         when=L("account.balance", "lt", -1), then=then("HOLD", "NONE"), stop=False),
    dict(id="huge-amount",
         text="If the amount is 100000000000000000000 Taka or more, decline it with no fraud reason and don't check any further rules.",
         when=L("event.amount", "gte", 100000000000000000000), then=then("DECLINE", "NONE"), stop=True),
    dict(id="bangla-literal",
         text='If the memo is equal to "ভাড়া", approve it with no fraud reason and keep checking the rest.',
         when=L("event.memo", "eq", "ভাড়া"), then=then("APPROVE", "NONE"), stop=False),
    dict(id="literal-with-grammar-words",
         text='If the payee\'s name is "Decline And Freeze Ltd", hold it as a social engineering scam and keep checking the rest.',
         when=L("event.counterparty.name", "eq", "Decline And Freeze Ltd"), then=then("HOLD", "SOCIAL_ENGINEERING_SCAM"), stop=False),
    dict(id="cashout-agent",
         text='If the event is an MFS cash-out and the MFS agent who paid the cash out is "AG-77", hold it for the analysts as mule activity, and keep checking the rest.',
         when=ALL(L("event.type", "eq", "MFS_CASHOUT"), L("event.agent_id", "eq", "AG-77")), then=then("HOLD", "MULE_ACTIVITY"), stop=False),
    dict(id="reset-method-device",
         text='If the method of the latest earlier password reset of the same customer is "CALL_CENTER" and the whole minutes since the latest earlier device change of the same customer is 20 or less, decline it as an account takeover, freeze the account, and don\'t check any further rules.',
         when=ALL(L("f.last_reset_method", "eq", "CALL_CENTER"), L("f.mins_since_device_change", "lte", 20)), then=then("DECLINE", "ACCOUNT_TAKEOVER", True), stop=True),
    dict(id="device-people",
         text="If the number of different customers among the earlier logins or transfers on the same device in the 60 minutes before this one is 2 or more, hold it as mule activity, and keep checking the rest.",
         when=L("f.dev_people_60m", "gte", 2), then=then("HOLD", "MULE_ACTIVITY"), stop=False),
    dict(id="remittance-country",
         text='If the country the remittance came from is "AE" and the amount is 500000 Taka or more, hold it for the analysts with no fraud reason, and keep checking the rest.',
         when=ALL(L("event.source_country", "eq", "AE"), L("event.amount", "gte", 500000)), then=then("HOLD", "NONE"), stop=False),
    dict(id="four-level",
         text='Hold it as card testing and keep checking the rest when either both the card used is "K-9" and it is not the case that either the merchant\'s country is "BD" or the card was used at a point of sale, or the number of earlier card payments of the same card in the 15 minutes before this one is 10 or more.',
         when=ANY(ALL(L("event.card_id", "eq", "K-9"), NOT(ANY(L("event.merchant.country", "eq", "BD"), L("event.entry_mode", "eq", "POS")))),
                  L("f.card_txn_15m", "gte", 10)),
         then=then("HOLD", "CARD_TESTING"), stop=False),
    dict(id="small-card",
         text="If the number of earlier card payments of the same card whose amount is at most 100 in the 10 minutes before this one is 4 or more, decline it as card testing and don't check any further rules.",
         when=L("f.small_card_10m", "gte", 4), then=then("DECLINE", "CARD_TESTING"), stop=True),
    dict(id="last-memo",
         text='If the memo of the latest earlier transfer of the same account contains any of these, ignoring case: "invest", "crypto", hold it as a social engineering scam, and keep checking the rest.',
         when=L("f.last_memo", "contains_any", ["invest", "crypto"]), then=then("HOLD", "SOCIAL_ENGINEERING_SCAM"), stop=False),
    dict(id="new-payee-sum",
         text="If the sum of the amounts of the earlier transfers of the same account to payees the customer had never paid before in the 90 minutes before this one is 80000 or more, hold it for the analysts as mule activity, and keep checking the rest.",
         when=L("f.out_new_sum_90m", "gte", 80000), then=then("HOLD", "MULE_ACTIVITY"), stop=False),
    dict(id="age-vs-string",
         text='If the customer\'s account age in days is equal to the string "0", hold it with no fraud reason and keep checking the rest.',
         when=L("event.customer.account_age_days", "eq", "0"), then=then("HOLD", "NONE"), stop=False),
    # ---- wording outside the deterministic grammar: the normal pipeline must ask the model
    dict(id="odd-zooms", odd=True,
         text="Whenever the customer’s spending zooms past 70000 Taka, decline it as mule activity and don't check any further rules.",
         when=L("event.amount", "gt", 70000), then=then("DECLINE", "MULE_ACTIVITY"), stop=True),
    dict(id="odd-sim-new-payee", odd=True,
         text="Should money head to a payee this customer has never sent money to before while their SIM got swapped within the past 60 minutes, decline it as an account takeover, freeze the account, and don't check any further rules.",
         when=ALL(L("counterparty.is_new", "eq", True), L("f.mins_since_sim_swap", "lte", 60)),
         then=then("DECLINE", "ACCOUNT_TAKEOVER", True), stop=True),
    dict(id="odd-night-owl", odd=True,
         text="Transactions happening at 2 o'clock in Dhaka or earlier that also pull 40000 Taka or more out: hold it for the analysts as an account takeover, and keep checking the rest.",
         when=ALL(L("txn.hour", "lte", 2), L("event.amount", "gte", 40000)), then=then("HOLD", "ACCOUNT_TAKEOVER"), stop=False),
    dict(id="odd-failed-burst", odd=True,
         text="A customer who fumbled their login 3 times or more in the 20 minutes before this event gets it held for the analysts as an account takeover; keep checking the rest.",
         when=L("f.failed_logins_20m", "gte", 3), then=then("HOLD", "ACCOUNT_TAKEOVER"), stop=False),
]
