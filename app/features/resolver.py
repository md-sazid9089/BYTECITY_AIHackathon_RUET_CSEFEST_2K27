"""Public fact-resolution API consumed by T2's rule evaluator.

Only three identifiers leave this module: resolve_fact, is_known_fact,
KEYWORDS. Unknown keyword => None (never raises, never invents facts).
"""
from __future__ import annotations

from app.contracts import FactContext
from app.features.aggregations import get_path, run
from app.features.builtin import BUILTIN_FNS
from app.features.registry import (
    BUILTIN_NAMES,
    EVENT_PATHS_SET,
    KEYWORDS,
    REGISTRY,
)


def is_known_fact(keyword: str) -> bool:
    """True iff `keyword` is one of the 36 event.* paths, 8 built-ins, or 49 f.* features."""
    if keyword in BUILTIN_NAMES:
        return True
    if keyword in REGISTRY:
        return True
    if keyword in EVENT_PATHS_SET:
        return True
    return False


def resolve_fact(keyword: str, ctx: FactContext) -> int | bool | str | None:
    """Return the fact's current value, or None if missing/not-applicable/unknown."""
    # Event paths: event.<rest...>
    if keyword in EVENT_PATHS_SET:
        return get_path(ctx.event, keyword[len("event."):])

    # Built-ins
    fn = BUILTIN_FNS.get(keyword)
    if fn is not None:
        return fn(ctx)

    # f.* features via the generic aggregator
    spec = REGISTRY.get(keyword)
    if spec is not None:
        return run(spec, ctx)

    # Unknown keyword: silently None per spec.
    return None


__all__ = ["resolve_fact", "is_known_fact", "KEYWORDS"]
