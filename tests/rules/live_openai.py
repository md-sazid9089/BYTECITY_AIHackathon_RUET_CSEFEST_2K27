"""Live OpenAI compilation test for T2.  Costs real money; never run by pytest.

    python tests/rules/live_openai.py [--model gpt-4.1-mini] [--out report.json]

Reads OPENAI_API_KEY from the environment or from the repository's .env
file (values are never printed).  Phases:
  0  connection check (model lookup)
  A  model-only: every unseen rule straight to the model, then validated and
     cross-checked; compared with the hand-built expected AST
  B  normal pipeline, cold cache (grammar first, model only when needed)
  C  same, cached
  D  concurrency: all rules to the model at once (bounded by the compiler)
  E  deadline: a ruleset needing the model, compiled with the time left after
     a simulated 3.5 s sequencing wait
  F  outage: bad key, unreachable host
  G  evaluation makes zero model calls
"""
from __future__ import annotations

import argparse
import asyncio
import itertools
import json
import os
import pathlib
import random
import statistics
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

# Assumed list prices (USD per million tokens), gpt-4.1-mini; check current pricing.
PRICES = {"gpt-4.1-mini": {"input": 0.40, "cached": 0.10, "output": 1.60}}


def load_env_file(path: pathlib.Path) -> list[str]:
    """Set variables from a KEY=VALUE file that are not already set.  Returns names only."""
    names = []
    if not path.exists():
        return names
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip().removeprefix("export ").strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v
        names.append(k)
    return names


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))] if xs else None


def stats(ms):
    return {"n": len(ms), "p50_ms": round(statistics.median(ms), 1), "p95_ms": round(pct(ms, 95), 1), "max_ms": round(max(ms), 1)} if ms else {}


# ------------------------------------------------------------ semantic comparison
def norm(ast):
    if "fact" in ast:
        f = "unknown.*" if ast["fact"].startswith("unknown.") else ast["fact"]
        v = ast.get("value")
        return {"fact": f, "op": ast["op"], "value": (None if ast["op"] == "is_missing" else v)}
    for k in ("all", "any"):
        if k in ast:
            return {k: [norm(c) for c in ast[k]]}
    return {"not": norm(ast["not"])}


def leaves(ast, out):
    if "fact" in ast:
        out.append(ast)
    for k in ("all", "any"):
        for c in ast.get(k, []):
            leaves(c, out)
    if "not" in ast:
        leaves(ast["not"], out)
    return out


def ref_eval(ast, facts):
    from test_property_based import ref_eval as r  # independent reference evaluator

    return r(ast, facts)


def pools(*asts):
    pool: dict[str, list] = {}
    for a in asts:
        for lf in leaves(a, []):
            p = pool.setdefault(lf["fact"], [None, True, False, 0, "", "x"])
            v = lf.get("value")
            vals = v if isinstance(v, list) else [v]
            for x in vals:
                if type(x) is int:
                    p += [x - 1, x, x + 1]
                elif isinstance(x, str):
                    p += [x, x.upper(), f"zz {x} zz"]
                elif x is not None:
                    p.append(x)
    return pool


def same_meaning(expected, got, trials=400, seed=7):
    """Behavioural equality over random typed fact assignments.  Unknown facts
    are always missing (they never resolve)."""
    rng = random.Random(seed)
    pool = pools(expected, got)
    names = [n for n in pool if not n.startswith("unknown.")]
    for _ in range(trials):
        facts = {n: rng.choice(pool[n]) for n in names if rng.random() < 0.9}
        if ref_eval(expected, facts) != ref_eval(got, facts):
            return False, facts
    return True, None


def judge(case, cond_dict, outcome, stop):
    exp_then, exp_stop = case["then"], case["stop"]
    out_ok = (outcome.decision, outcome.reason, outcome.freeze, stop) == (exp_then["decision"], exp_then["reason"], exp_then["freeze"], exp_stop)
    targets = [case["when"]] + case.get("alt", [])
    exact = any(norm(cond_dict) == norm(t) for t in targets)
    meaning = exact or any(same_meaning(norm(t), norm(cond_dict))[0] for t in targets)
    return {"outcome_ok": out_ok, "exact": exact, "meaning": meaning, "correct": out_ok and meaning}


# ------------------------------------------------------------ phases
async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--only", default=None, help="comma-separated case ids")
    args = ap.parse_args()

    names = load_env_file(pathlib.Path(os.environ.get("NIGHT_WATCH_ENV_FILE", ROOT / ".env")))
    os.environ["NIGHT_WATCH_LLM"] = "1"
    os.environ["NIGHT_WATCH_LLM_PROVIDER"] = "openai"
    if args.model:
        os.environ["NIGHT_WATCH_LLM_MODEL"] = args.model
    os.environ.setdefault("NIGHT_WATCH_LLM_MODEL", "gpt-4.1-mini")
    model = os.environ["NIGHT_WATCH_LLM_MODEL"]
    report: dict = {"model": model, "env_file_names": names, "key_present": bool(os.environ.get("OPENAI_API_KEY"))}
    print(f"model={model}  .env names={names}  OPENAI_API_KEY present={report['key_present']} (value not shown)")

    from live_cases import CASES

    from app.rules import compiler, llm_fallback
    from app.rules.compiler import CompilationError, clear_cache, compile_rule_text, compile_ruleset
    from app.rules.evaluator import evaluate_rules

    cases = [c for c in CASES if not args.only or c["id"] in args.only.split(",")]
    print(f"available()={llm_fallback.available()}  cases={len(cases)}")
    if not llm_fallback.available():
        print("fallback not available: stop")
        return

    # 0 connection
    client = llm_fallback._get_client()
    t = time.perf_counter()
    try:
        m = await client.models.retrieve(model)
        report["connection"] = {"ok": True, "model_id": m.id, "ms": round((time.perf_counter() - t) * 1000)}
    except Exception as exc:  # message may name the model, never the key
        report["connection"] = {"ok": False, "error": type(exc).__name__, "status": getattr(exc, "status_code", None)}
        print("connection:", report["connection"])
        return
    print("connection:", report["connection"])

    # A model only
    llm_fallback.reset_usage()
    rows, lat = [], []
    for c in cases:
        t = time.perf_counter()
        row = {"id": c["id"], "odd": c.get("odd", False)}
        try:
            cond, outcome, stop = await llm_fallback.translate(c["text"], timeout=8.0)
            cond = llm_fallback.normalize_candidate(c["text"], cond)
            row["ms"] = round((time.perf_counter() - t) * 1000)
            lat.append(row["ms"])
            row["got"] = cond.to_dict()
            row.update(judge(c, row["got"], outcome, stop))
            try:
                llm_fallback.cross_check(c["text"], cond, outcome, stop)
                row["cross_check"] = "passed"
            except Exception as exc:
                row["cross_check"] = f"rejected: {exc}"
        except Exception as exc:
            row.update(error=f"{type(exc).__name__}: {exc}"[:200], correct=False)
        rows.append(row)
        flag = "OK " if row.get("correct") else "BAD"
        print(f"  A {flag} {c['id']:<28} {row.get('ms', '-'):>6} ms  exact={row.get('exact')} xcheck={str(row.get('cross_check'))[:60]}")
    usage_a = dict(llm_fallback.USAGE)
    report["model_only"] = {
        "rows": rows, "latency": stats(lat), "usage": usage_a,
        "correct": sum(bool(r.get("correct")) for r in rows), "exact": sum(bool(r.get("exact")) for r in rows),
        "cross_check_passed": sum(r.get("cross_check") == "passed" for r in rows),
        "accepted_and_correct": sum(bool(r.get("correct")) and r.get("cross_check") == "passed" for r in rows),
        "accepted_but_wrong": sum((not r.get("correct")) and r.get("cross_check") == "passed" for r in rows),
        "total": len(rows),
    }

    # B pipeline cold / C cached
    llm_fallback.reset_usage()
    clear_cache()
    prow, cold, cached = [], [], []
    for c in cases:
        before = llm_fallback.USAGE["calls"]
        t = time.perf_counter()
        try:
            cond, outcome, stop = await compile_rule_text(c["text"])
            ms = (time.perf_counter() - t) * 1000
            r = {"id": c["id"], "ms": round(ms, 1), "model_calls": llm_fallback.USAGE["calls"] - before}
            r.update(judge(c, cond.to_dict(), outcome, stop))
            r["got"] = cond.to_dict()
        except CompilationError as exc:
            ms = (time.perf_counter() - t) * 1000
            r = {"id": c["id"], "ms": round(ms, 1), "model_calls": llm_fallback.USAGE["calls"] - before, "error": str(exc)[:200], "correct": False}
        cold.append(ms)
        prow.append(r)
        print(f"  B {'OK ' if r.get('correct') else 'BAD'} {c['id']:<28} {r['ms']:>8} ms  model_calls={r['model_calls']}")
        t = time.perf_counter()
        try:
            await compile_rule_text(c["text"])
        except CompilationError:
            pass
        cached.append((time.perf_counter() - t) * 1000)
    report["pipeline"] = {
        "rows": prow, "cold": stats(cold), "cached": stats(cached), "usage": dict(llm_fallback.USAGE),
        "correct": sum(bool(r.get("correct")) for r in prow), "total": len(prow),
        "used_model": sum(r["model_calls"] > 0 for r in prow),
    }

    # D concurrency: every case to the model at once, bounded by the compiler's semaphore
    llm_fallback.reset_usage()

    async def one(c):
        t = time.perf_counter()
        async with compiler._semaphore():
            try:
                await llm_fallback.translate(c["text"], timeout=8.0)
                ok = True
            except Exception:
                ok = False
        return (time.perf_counter() - t) * 1000, ok

    t = time.perf_counter()
    res = await asyncio.gather(*(one(c) for c in cases))
    report["concurrent"] = {"wall_ms": round((time.perf_counter() - t) * 1000), "per_call": stats([r[0] for r in res]),
                            "ok": sum(r[1] for r in res), "total": len(res), "limit": compiler.MAX_CONCURRENT_CALLS,
                            "usage": dict(llm_fallback.USAGE)}
    print("  D concurrent:", {k: v for k, v in report["concurrent"].items() if k != "usage"})

    # E deadline: all odd rules + 20 normal ones as one ruleset, after a simulated 3.5 s queue wait
    clear_cache()
    llm_fallback.reset_usage()
    odd = [c for c in cases if c.get("odd")]
    normal = [c for c in cases if not c.get("odd")][:20]
    raw = {"version": "LIVE", "default": {"decision": "APPROVE", "reason": "NONE"},
           "rules": [{"id": c["id"], "priority": i, "enabled": True, "text": c["text"]} for i, c in enumerate(odd + normal)]}
    wait_s = 3.5
    budget = max(0.0, 8.0 - wait_s - 1.0)
    t = time.perf_counter()
    try:
        rs = await compile_ruleset(raw, budget_s=budget)
        e = {"ok": True, "rules": len(rs.rules)}
    except CompilationError as exc:
        rs = None
        e = {"ok": False, "error": str(exc)[:200]}
    e.update(compile_ms=round((time.perf_counter() - t) * 1000), budget_s=budget, simulated_wait_s=wait_s,
             end_to_end_s=round(wait_s + (time.perf_counter() - t), 2), model_calls=llm_fallback.USAGE["calls"])
    report["deadline"] = e
    print("  E deadline:", e)

    # F outage
    import httpx
    import openai

    outage = {}
    for label, cl in (
        ("bad_key", openai.AsyncOpenAI(api_key="sk-invalid-for-testing", max_retries=0)),
        ("unreachable", openai.AsyncOpenAI(api_key="sk-invalid-for-testing", base_url="http://127.0.0.1:9/v1", max_retries=0)),
        ("hanging", openai.AsyncOpenAI(api_key="x", base_url="http://10.255.255.1/v1", max_retries=0)),
    ):
        llm_fallback._clients["openai"] = cl
        clear_cache()
        oraw = {"version": "OUT", "default": {"decision": "APPROVE", "reason": "NONE"},
                "rules": [{"id": "odd", "priority": 1, "enabled": True, "text": odd[0]["text"]}]}
        t = time.perf_counter()
        try:
            await compile_ruleset(oraw, budget_s=4.0)
            o = {"result": "compiled (unexpected)"}
        except CompilationError:
            o = {"result": "CompilationError (422)"}
        o["ms"] = round((time.perf_counter() - t) * 1000)
        graw = {"version": "OUT", "default": {"decision": "APPROVE", "reason": "NONE"},
                "rules": [{"id": c["id"], "priority": i, "enabled": True, "text": c["text"]} for i, c in enumerate(normal[:10])]}
        t = time.perf_counter()
        try:
            await compile_ruleset(graw, budget_s=4.0)
            o["grammar_rules_during_outage"] = "compiled"
        except CompilationError as exc:
            o["grammar_rules_during_outage"] = f"failed: {str(exc)[:80]}"
        o["grammar_ms"] = round((time.perf_counter() - t) * 1000)
        outage[label] = o
        print(f"  F {label}: {o}")
    llm_fallback._clients.pop("openai", None)
    report["outage"] = outage

    # G zero calls during evaluation
    if rs is not None:
        llm_fallback.reset_usage()
        calls_before = llm_fallback.USAGE["calls"]

        def explode(*a, **k):
            raise AssertionError("model touched during evaluation")

        real_get, real_tr = llm_fallback._get_client, llm_fallback.translate
        llm_fallback._get_client = explode
        llm_fallback.translate = explode
        rng = random.Random(1)
        pool = pools(*[c["when"] for c in cases])
        n = 0
        t = time.perf_counter()
        for _ in range(5000):
            facts = {k: rng.choice(v) for k, v in pool.items()}
            evaluate_rules(rs, facts.get)
            n += 1
        ev_ms = (time.perf_counter() - t) * 1000 / n
        llm_fallback._get_client, llm_fallback.translate = real_get, real_tr
        report["evaluation"] = {"events": n, "model_calls": llm_fallback.USAGE["calls"] - calls_before, "avg_ms": round(ev_ms, 4)}
        print("  G evaluation:", report["evaluation"])

    # cost
    price = PRICES.get(model)
    total = {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "calls": 0}
    for part in ("model_only", "pipeline", "concurrent"):
        u = report[part]["usage"]
        for k in total:
            total[k] += u.get(k, 0)
    total["calls"] += report["deadline"].get("model_calls", 0)
    report["tokens_total"] = total
    if price:
        un = total["input_tokens"] - total["cached_input_tokens"]
        usd = (un * price["input"] + total["cached_input_tokens"] * price["cached"] + total["output_tokens"] * price["output"]) / 1e6
        report["cost_usd_estimate"] = round(usd, 4)
        per = report["model_only"]["usage"]
        if per["calls"]:
            pc = ((per["input_tokens"] - per["cached_input_tokens"]) * price["input"] + per["cached_input_tokens"] * price["cached"] + per["output_tokens"] * price["output"]) / 1e6 / per["calls"]
            report["cost_per_rule_usd"] = round(pc, 6)
    print("tokens:", total, " cost≈$", report.get("cost_usd_estimate"))
    mo = report["model_only"]
    print(f"\nMODEL-ONLY: correct {mo['correct']}/{mo['total']}, exact {mo['exact']}/{mo['total']}, "
          f"cross-check passed {mo['cross_check_passed']}, accepted-but-wrong {mo['accepted_but_wrong']}")
    pl = report["pipeline"]
    print(f"PIPELINE:   correct {pl['correct']}/{pl['total']} (model used for {pl['used_model']})")
    if args.out:
        pathlib.Path(args.out).write_text(json.dumps(report, indent=1, ensure_ascii=False, default=str), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
