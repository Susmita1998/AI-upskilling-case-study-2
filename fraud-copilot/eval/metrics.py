"""KPI computation. All numbers come from running the agent on data/alerts.json vs data/ground_truth.json."""
import math

ACTIONS = ["approve", "decline", "escalate"]


def pct(vals, q):
    s = sorted(vals)
    if not s:
        return None
    k = max(0, min(len(s) - 1, math.ceil(q * len(s)) - 1))
    return s[k]


def compute(rows, settings):
    """rows: [{truth, pred, reason_codes, wall_ms, modeled_latency_s, modeled_cost_units, grounding_rate, mode}]"""
    n = len(rows)
    cm = {t: {p: 0 for p in ACTIONS} for t in ACTIONS}
    for r in rows:
        cm[r["truth"]][r["pred"]] += 1
    correct = sum(cm[a][a] for a in ACTIONS)
    truth_dec = sum(cm["decline"].values())
    truth_app = sum(cm["approve"].values())
    pred_esc = sum(cm[t]["escalate"] for t in ACTIONS)
    cost = settings["cost_matrix"]
    weighted = sum(cm[t][p] * cost[t][p] for t in ACTIONS for p in ACTIONS) / n
    ts = settings["time_saved_assumptions"]
    saved = 0.0
    for r in rows:
        review = ts["review_minutes_escalate"] if r["pred"] == "escalate" else ts["review_minutes_approve_or_decline"]
        saved += ts["manual_minutes_per_alert"] - review
    per_alert_saved = saved / n
    wall = [r["wall_ms"] for r in rows]
    mod = [r["modeled_latency_s"] for r in rows]
    return {
        "n": n,
        "accuracy": correct / n,
        "fn_rate_missed_fraud": cm["decline"]["approve"] / truth_dec if truth_dec else None,
        "fp_rate_wrong_decline": cm["approve"]["decline"] / truth_app if truth_app else None,
        "escalation_rate": pred_esc / n,
        "escalation_precision": (cm["escalate"]["escalate"] / pred_esc) if pred_esc else None,
        "escalation_recall": cm["escalate"]["escalate"] / max(1, sum(cm["escalate"].values())),
        "weighted_cost": weighted,
        "confusion": cm,
        "mean_wall_ms": sum(wall) / n,
        "p95_wall_ms": pct(wall, 0.95),
        "mean_modeled_latency_s": sum(mod) / n,
        "p95_modeled_latency_s": pct(mod, 0.95),
        "max_modeled_latency_s": max(mod),
        "mean_cost_units": sum(r["modeled_cost_units"] for r in rows) / n,
        "grounding_rate": sum(r["grounding_rate"] for r in rows) / n,
        "fallback_rate": sum(1 for r in rows if r["mode"] == "FALLBACK") / n,
        "est_minutes_saved_per_alert": per_alert_saved,
        "est_hours_saved_per_day": per_alert_saved * ts["alerts_per_day"] / 60,
    }


def fmt(x, kind="pct"):
    if x is None:
        return "n/a"
    return f"{x:.1%}" if kind == "pct" else f"{x:.3f}" if kind == "f3" else f"{x:.1f}"
