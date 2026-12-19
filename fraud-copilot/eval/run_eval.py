"""Run the full evaluation: v1, v2, router ablation, fallback-only.  python -m eval.run_eval"""
import os
import shutil

from src.agent.orchestrator import investigate
from src.common import load_json, load_settings, path, save_json
from src.versioning import monitor
from eval.metrics import compute, fmt

CONFIGS = [
    ("v1 (router on)", dict(version="v1")),
    ("v2 (router on)", dict(version="v2")),
    ("v2 forced small model", dict(version="v2", force_model="small")),
    ("v2 forced large model", dict(version="v2", force_model="large")),
    ("fallback-only (rules triage)", dict(version="v2", faults={"model": "all"})),
]


def run_config(name, kw, alerts, truth, S, log_dir):
    safe = name.split(" (")[0].replace(" ", "_")
    log_path = os.path.join(log_dir, f"tool_calls_{safe}.jsonl")
    if os.path.exists(log_path):
        os.remove(log_path)
    rows = []
    for a in alerts:
        b = investigate(a["alert_id"], log_path=log_path, settings=S, **kw)
        rows.append({"alert_id": a["alert_id"], "truth": truth[a["alert_id"]]["truth"],
                     "scenario": truth[a["alert_id"]]["scenario"], "pred": b["recommendation"],
                     "reason_codes": b["reason_codes"], "wall_ms": b["wall_ms"],
                     "modeled_latency_s": b["modeled_latency_s"], "modeled_cost_units": b["modeled_cost_units"],
                     "grounding_rate": b["grounding_rate"], "mode": b["mode"], "steps": b["steps"],
                     "models": b["route"]["models_used"], "context_tokens_est": b["context_tokens_est"]})
    return rows


def main():
    S = load_settings()
    alerts = load_json("data", "alerts.json")
    truth = load_json("data", "ground_truth.json")
    log_dir = path("eval", "results", "logs")
    shutil.rmtree(log_dir, ignore_errors=True)
    os.makedirs(log_dir)
    results, per_alert = {}, {}
    for name, kw in CONFIGS:
        rows = run_config(name, kw, alerts, truth, S, log_dir)
        results[name] = compute(rows, S)
        per_alert[name] = rows
    save_json({"metrics": results, "per_alert": per_alert}, "eval", "results", "eval_results.json")

    breaches = monitor.check(results["v1 (router on)"], results["v2 (router on)"], S["rollback_policy"])
    md = ["# Evaluation results", "",
          f"{len(alerts)} synthetic test alerts, ground truth in `data/ground_truth.json`. "
          "Regenerate with `python -m eval.run_eval`.", "",
          "| Config | Accuracy | Missed-fraud rate (FN) | Wrong-decline rate (FP) | Escalation rate | "
          "Escalation precision | Weighted cost | Grounding | Mean wall ms | Mean modeled s | p95 modeled s |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for name, m in results.items():
        md.append(f"| {name} | {fmt(m['accuracy'])} | {fmt(m['fn_rate_missed_fraud'])} | "
                  f"{fmt(m['fp_rate_wrong_decline'])} | {fmt(m['escalation_rate'])} | "
                  f"{fmt(m['escalation_precision'])} | {fmt(m['weighted_cost'], 'f3')} | {fmt(m['grounding_rate'])} | "
                  f"{fmt(m['mean_wall_ms'], 'f1')} | {fmt(m['mean_modeled_latency_s'], 'f1')} | "
                  f"{fmt(m['p95_modeled_latency_s'], 'f1')} |")
    md += ["", "## Model router: cost and accuracy", "",
           "| Config | Accuracy | Weighted cost | Mean cost units/alert |", "|---|---|---|---|"]
    for name in ("v2 (router on)", "v2 forced small model", "v2 forced large model"):
        m = results[name]
        md.append(f"| {name} | {fmt(m['accuracy'])} | {fmt(m['weighted_cost'], 'f3')} | {fmt(m['mean_cost_units'], 'f3')} |")
    md += ["", "## Rollback policy check (v2 vs v1)", ""]
    md += [f"- BREACH: {b}" for b in breaches] or ["- No breach of the rollback policy thresholds."]
    ts = S["time_saved_assumptions"]
    m2 = results["v2 (router on)"]
    md += ["", "## Investigator time saved (ESTIMATE from stated assumptions, not measured)", "",
           f"Assumptions: {ts['manual_minutes_per_alert']} min manual per alert; {ts['review_minutes_approve_or_decline']} min "
           f"to review an approve/decline draft; {ts['review_minutes_escalate']} min for an escalation; "
           f"{ts['alerts_per_day']} alerts/day.", "",
           f"v2: about {m2['est_minutes_saved_per_alert']:.1f} min saved per alert, about "
           f"{m2['est_hours_saved_per_day']:.0f} analyst-hours/day.", "",
           "## Confusion matrices (rows = truth, columns = predicted)", ""]
    for name, m in results.items():
        md += [f"**{name}**", "", "| truth \\ pred | approve | decline | escalate |", "|---|---|---|---|"]
        for t in ("approve", "decline", "escalate"):
            c = m["confusion"][t]
            md.append(f"| {t} | {c['approve']} | {c['decline']} | {c['escalate']} |")
        md.append("")
    md += ["## Wrong answers, v1 vs v2", "", "| alert | scenario | truth | v1 | v2 |", "|---|---|---|---|---|"]
    for r1, r2 in zip(per_alert["v1 (router on)"], per_alert["v2 (router on)"]):
        if r1["pred"] != r1["truth"] or r2["pred"] != r2["truth"]:
            md.append(f"| {r1['alert_id']} | {r1['scenario']} | {r1['truth']} | {r1['pred']} | {r2['pred']} |")
    with open(path("eval", "results", "RESULTS.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
