# Rule compiler and evaluator

[Project home](../README.md) · [Rule Language](../Night_Watch_Rule_Language.pdf) · [Rule tests and model evaluation](RULES_STATUS.md)

**Workstream:** Samprity Haque.

## Compilation

`SESSION_START` and `RULES_UPDATE` submit a complete ruleset. [`compiler.py`](../app/rules/compiler.py) validates the default, skips disabled rules, then compiles enabled rules in ascending priority and rule ID order. Rule IDs use Unicode code-point ordering. A successful compilation publishes one immutable ruleset with a list of all facts to echo. A failed compilation publishes no partial ruleset. The HTTP layer returns 422, consumes the sequence, and uses the supplied default after a failed start or keeps the previous rules after a failed update.

1. The [grammar](../app/rules/grammar.py) protects quoted literals, recognizes the outcome and stop phrase, and parses the condition into `All`, `AnyOf`, `Not`, and typed comparison leaves.
2. The compiler grounds leaves in the [keyword vocabulary](../app/rules/semantics.py). Unknown facts read as missing. The compiler rejects a condition it cannot safely interpret.
3. If enabled, the [model fallback](../app/rules/llm_fallback.py) can propose a structured AST when the grammar needs help. The candidate is checked for allowed facts, valid comparison and outcome types, and evidence for the conditions in the original rule text. The fallback uses bounded concurrency and retry, and the compiler caches reusable translations by exact text and keyword-table digest.
4. If an optional model is unavailable or returns an unusable candidate, a usable grammar result can still be retained. A rule with no acceptable interpretation causes the entire update to fail.

The compiler's default provider budget is 4.5 seconds. The HTTP engine wraps compilation with its own remaining request deadline and reserves 50 ms for the failure response. See the [deployment guide](DEPLOY_NOTES.md) for provider flags and dependencies.

## Evaluation

[`evaluate_rules()`](../app/rules/evaluator.py) evaluates the typed rules in order and stops after the first matching rule with a stop flag. It resolves each keyword at most once per event through a callback. The result contains the decision, reasons, matched rule IDs, freeze request, and facts. Its inputs come from a read-only [fact context](T3_HANDOFF.md). The banking layer applies any freeze and money effects.

The engine echoes every known built-in and historical fact referenced by an enabled rule, even if a condition short-circuited or a stop prevented that rule from running. Missing values become `null`. Raw event paths are used in evaluation and excluded from the response. [HTTP contract](API.md)

When multiple rules match, the current policy is `DECLINE` over `HOLD` over `APPROVE`, with unique non-`NONE` reasons in evaluation order. A matched `DECLINE` can request a freeze. The ruleset's default applies if none match. [Integration policies](INTEGRATION_ISSUES.md)

## Entry points

| Path | Use |
| --- | --- |
| [`app/rules/ast.py`](../app/rules/ast.py) | Typed syntax tree and candidate validation |
| [`app/rules/operators.py`](../app/rules/operators.py) | Strict comparison semantics, including missing values and normalized text |
| [`app/rules/compiler.py`](../app/rules/compiler.py) | `compile_ruleset(raw, *, use_fallback=True, budget_s=None)` and `CompilationError` |
| [`app/rules/evaluator.py`](../app/rules/evaluator.py) | `evaluate_rules(ruleset, resolve_fact)` and `aggregate_matches()` |
| [`app/contracts.py`](../app/contracts.py) | Shared `RuleResult` and `FactContext` types |

Run `python -m pytest tests/rules -q` for the focused suite or `python tests/rules/bench_rules.py` for the microbenchmark. The prior live OpenAI study and the latest local verification are recorded in the [rule evaluation report](RULES_STATUS.md) and [integration audit](INTEGRATION_AUDIT.md).
