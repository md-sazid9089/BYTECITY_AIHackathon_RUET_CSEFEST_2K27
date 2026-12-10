"""Guards T2's grounding tables against drift from T3's runtime registry."""
from app.features import registry as r
from app.rules import semantics as s


def test_semantics_match_runtime_registry():
    assert set(s.FEATURE_NAMES) == set(r.REGISTRY)
    assert set(s.BUILTINS) == set(r.BUILTIN_NAMES)
    assert set(s.EVENT_PATHS) == set(r.EVENT_PATHS_SET)
    assert set(s.KNOWN_FACTS) == set(r.KEYWORDS)
