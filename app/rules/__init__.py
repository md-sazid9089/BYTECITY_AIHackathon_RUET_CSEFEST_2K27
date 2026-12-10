"""T2 Rule Intelligence: English rule compilation and deterministic evaluation."""
from .ast import CompiledRule, CompiledRuleset, Outcome
from .compiler import CompilationError, compile_ruleset, default_only
from .evaluator import RuleResult, aggregate_matches, evaluate_rules, explain

__all__ = [
    "CompilationError",
    "CompiledRule",
    "CompiledRuleset",
    "Outcome",
    "RuleResult",
    "aggregate_matches",
    "compile_ruleset",
    "default_only",
    "evaluate_rules",
    "explain",
]
