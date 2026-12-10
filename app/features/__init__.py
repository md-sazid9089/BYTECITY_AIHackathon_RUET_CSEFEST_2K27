"""Night Watch T3 — fact registry and feature engine."""
from app.features.registry import KEYWORDS
from app.features.resolver import is_known_fact, resolve_fact

__all__ = ["KEYWORDS", "is_known_fact", "resolve_fact"]
