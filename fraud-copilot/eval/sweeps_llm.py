"""Offline confidence-threshold sweep for the REAL-LLM build, re-using the probabilities saved by eval.run_eval_llm
(no extra API calls).  python -m eval.sweeps_llm
Approximation: the router's small->large cascade (which depends on R1) is not re-simulated; the final model's p is reused."""
from src.common import load_json, load_settings, path, save_json
from eval.metrics import compute, fmt

CAP, MIN_PREC = 0.35, 0.60


def apply(rows, t):
    out = []
    for r in rows:
        if r["p"] is None or r["mode"] == "FALLBACK":
            out.append(dict(r))
            continue
        p = r["p"]
        other = [c for c in r["reason_codes"] if c != "R1"]
        reasons = other + (["R1"] if max(p, 1 - p) < t else [])
        pred = "escalate" if reasons else ("decline" if p >= 0.5 else "approve")
        out.append(dict(r, pred=pred, reason_codes=reasons))
    return out


def sweep(name, rows, S, grid):
    res = {t: compute(apply(rows, t), S) for t in grid}
    ok = [t for t in grid if res[t]["escalation_rate"] <= CAP and (res[t]["escalation_precision"] or 0) >= MIN_PREC]
    best = max(ok) if ok else None
    md = [f"## {name}", "", "| Threshold | Accuracy | Missed fraud (FN) | Wrong decline (FP) | Escalation rate | Escalation precision | Weighted cost |",
          "|---|---|---|---|---|---|---|"]
    for t in grid:
        m = res[t]
        mark = " **<- chosen**" if t == best else ""
        md.append(f"| {t:.2f}{mark} | {fmt(m['accuracy'])} | {fmt(m['fn_rate_missed_fraud'])} | {fmt(m['fp_rate_wrong_decline'])} | "
                  f"{fmt(m['escalation_rate'])} | {fmt(m['escalation_precision'])} | {fmt(m['weighted_cost'], 'f3')} |")
    md += ["", f"Chosen threshold: **{best}**" if best else "No threshold satisfies the constraints.", ""]
    return best, md, res


def main():
    S = load_settings()
    data = load_json("eval", "results", "eval_results_llm.json")
    grid = [0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95]
    md = ["# Confidence-threshold sweep for the real-LLM build", "",
          "Re-uses the LLM probabilities saved by `eval.run_eval_llm` (no extra API calls; the first column set is measured at the "
          f"thresholds in force when that run was made). Selection rule, same as the simulated build: the **highest threshold that keeps the "
          f"escalation rate <= {CAP:.0%} and escalation precision >= {MIN_PREC:.0%}**. Approximation: the router cascade is not re-simulated. "
          "Each version is swept on its own LLM probabilities.", ""]
    chosen = {}
    for name in ("LLM v1 (router on)", "LLM v2 (router on)"):
        best, m, _ = sweep(name, data["per_alert"][name], S, grid)
        chosen[name] = best
        md += m
    with open(path("eval", "results", "SWEEPS_LLM.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    save_json({"chosen": chosen}, "eval", "results", "sweeps_llm.json")
    print("\n".join(md))


if __name__ == "__main__":
    main()
