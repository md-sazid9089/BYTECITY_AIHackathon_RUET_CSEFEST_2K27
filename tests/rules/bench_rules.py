"""Engineering benchmark for T2 (not a pytest file).

    python tests/rules/bench_rules.py

Measures deterministic compilation (cold and cached), evaluation of single,
five-level and 10/30/50-rule rulesets, and concurrent compilation.  No
provider calls are made.
"""
import asyncio
import json
import pathlib
import statistics
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

from app.rules.ast import All, AnyOf, CompiledRule, CompiledRuleset, Leaf, Not, Outcome  # noqa: E402
from app.rules.compiler import clear_cache, compile_ruleset  # noqa: E402
from app.rules.evaluator import collect_fact_dependencies, eval_condition, evaluate_rules  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
TEXTS = [c["text"] for c in json.loads((HERE / "heldout_cases.json").read_text(encoding="utf-8"))]


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))]


def report(name, ms):
    print(f"{name:<42} n={len(ms):>5}  p50={statistics.median(ms):8.3f} ms  p95={pct(ms, 95):8.3f} ms  max={max(ms):8.3f} ms")


def ruleset(n):
    texts = (TEXTS * (n // len(TEXTS) + 1))[:n]
    return {"version": f"B{n}", "default": {"decision": "APPROVE", "reason": "NONE"},
            "rules": [{"id": f"R-{i:03d}", "priority": i, "enabled": True, "text": t} for i, t in enumerate(texts)]}


def timed_async(coro_fn, reps):
    out = []
    for _ in range(reps):
        t = time.perf_counter()
        asyncio.run(coro_fn())
        out.append((time.perf_counter() - t) * 1000)
    return out


def main():
    print(f"python {sys.version.split()[0]}; {len(TEXTS)} distinct rule texts\n")
    for n in (10, 30, 50):
        raw = ruleset(n)

        def cold():
            clear_cache()
            return compile_ruleset(raw, use_fallback=False)

        report(f"compile {n} rules, cold cache", timed_async(cold, 30))
        clear_cache()
        asyncio.run(compile_ruleset(raw, use_fallback=False))
        report(f"compile {n} rules, cached", timed_async(lambda: compile_ruleset(raw, use_fallback=False), 30))

    async def concurrent():
        await asyncio.gather(*(compile_ruleset(ruleset(30), use_fallback=False) for _ in range(20)))

    report("20 concurrent 30-rule compiles, cold", timed_async(lambda: (clear_cache(), concurrent())[1], 10))

    leaf = Leaf("f.out_count_10m", "gte", 1)
    deep = Not(All((AnyOf((Not(All((leaf, Leaf("event.memo", "contains_any", ("gift", "লটারি"))))),)),)))
    facts = {"f.out_count_10m": 0, "event.memo": "Gift card লটারি"}
    for name, node in (("evaluate single condition", leaf), ("evaluate five-level condition", deep)):
        ms = []
        for _ in range(5000):
            t = time.perf_counter()
            eval_condition(node, facts.get)
            ms.append((time.perf_counter() - t) * 1000)
        report(name, ms)

    for n in (10, 30, 50):
        clear_cache()
        rs = asyncio.run(compile_ruleset(ruleset(n), use_fallback=False))
        lookup = {k: 1 for k in rs.fact_dependencies}

        def slow_resolver(k):  # stands in for T3: dictionary lookup
            return lookup.get(k)

        ms = []
        for _ in range(2000):
            t = time.perf_counter()
            evaluate_rules(rs, slow_resolver)
            ms.append((time.perf_counter() - t) * 1000)
        report(f"evaluate {n}-rule ruleset ({len(rs.fact_dependencies)} facts)", ms)


if __name__ == "__main__":
    main()
