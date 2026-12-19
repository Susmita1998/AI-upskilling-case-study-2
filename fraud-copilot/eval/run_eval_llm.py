"""Evaluate the REAL-LLM build (OpenRouter) on the same 60 synthetic alerts.  python -m eval.run_eval_llm
Costs a few cents. Latency here is MEASURED wall clock (real API calls), cost is real USD from OpenRouter usage."""
import os
import time
from concurrent.futures import ThreadPoolExecutor

from src.agent.orchestrator import investigate
from src.common import load_json, load_settings, path, save_json
from src.llm.model import model_ids
from eval.metrics import compute, fmt

CONFIGS = [
    ("LLM v1 (router on)", dict(version="v1")),
    ("LLM v2 (router on)", dict(version="v2")),
    ("LLM v2 forced small", dict(version="v2", force_model="small")),
    ("LLM v2 forced large", dict(version="v2", force_model="large")),
]


def one(a, truth, S, kw, log_path):
    b = investigate(a["alert_id"], log_path=log_path, settings=S, use_llm=True, **kw)
    return {"alert_id": a["alert_id"], "truth": truth[a["alert_id"]]["truth"], "scenario": truth[a["alert_id"]]["scenario"],
            "pred": b["recommendation"], "reason_codes": b["reason_codes"], "wall_ms": b["wall_ms"],
            "modeled_latency_s": b["modeled_latency_s"], "modeled_cost_units": b["llm"]["cost_usd"],
            "grounding_rate": b["grounding_rate"], "mode": b["mode"], "steps": b["steps"], "models": b["route"]["models_used"],
            "context_tokens_est": b["context_tokens_est"], "cost_usd": b["llm"]["cost_usd"], "tokens": b["llm"]["tokens"],
            "rationale_dropped": b["llm"]["rationale_dropped"], "p": b["llm"]["p"]}


def main():
    S = load_settings()
    alerts, truth = load_json("data", "alerts.json"), load_json("data", "ground_truth.json")
    ids = model_ids(S)
    results, per_alert = {}, {}
    for name, kw in CONFIGS:
        lp = path("eval", "results", "logs", "tool_calls_" + name.replace(" ", "_").replace("(", "").replace(")", "") + ".jsonl")
        if os.path.exists(lp):
            os.remove(lp)
        t0 = time.time()
        with ThreadPoolExecutor(6) as ex:
            rows = list(ex.map(lambda a: one(a, truth, S, kw, lp), alerts))
        m = compute(rows, S)
        m["total_cost_usd"] = sum(r["cost_usd"] for r in rows)
        m["cost_per_alert_usd"] = m["total_cost_usd"] / len(rows)
        m["fallback_rows"] = sum(1 for r in rows if r["mode"] == "FALLBACK")
        results[name], per_alert[name] = m, rows
        print(f"{name}: acc={m['accuracy']:.1%} FN={fmt(m['fn_rate_missed_fraud'])} esc={m['escalation_rate']:.1%} "
              f"cost=${m['total_cost_usd']:.3f} ({time.time()-t0:.0f}s)", flush=True)
    save_json({"models": ids, "metrics": results, "per_alert": per_alert}, "eval", "results", "eval_results_llm.json")
    md = ["# Evaluation results: real LLMs via OpenRouter", "",
          f"Small model: `{ids['small']}`  |  Large model: `{ids['large']}`. Temperatures: reasoning {S['llm']['temperature_reasoning']}, "
          f"brief-writing {S['llm']['temperature_writing']}. Same {len(alerts)} synthetic alerts and ground truth as the simulated run. "
          "Latency is **measured** wall clock (not modeled); cost is **real** USD from OpenRouter usage. "
          "LLM output is not fully deterministic, so a re-run can differ by a few alerts.", "",
          "| Config | Accuracy | Missed fraud (FN) | Wrong decline (FP) | Escalation rate | Escalation precision | Weighted cost | "
          "Mean s/alert | p95 s | Max s | $/alert | Fallbacks |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for n, m in results.items():
        md.append(f"| {n} | {fmt(m['accuracy'])} | {fmt(m['fn_rate_missed_fraud'])} | {fmt(m['fp_rate_wrong_decline'])} | "
                  f"{fmt(m['escalation_rate'])} | {fmt(m['escalation_precision'])} | {fmt(m['weighted_cost'], 'f3')} | "
                  f"{m['mean_modeled_latency_s']:.1f} | {m['p95_modeled_latency_s']:.1f} | {m['max_modeled_latency_s']:.1f} | "
                  f"{m['cost_per_alert_usd']:.4f} | {m['fallback_rows']} |")
    md += ["", "Compare with the simulated models in `RESULTS.md`. Weighted cost uses the same FN:FP = 5:1 matrix.", ""]
    with open(path("eval", "results", "RESULTS_LLM.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__":
    main()
