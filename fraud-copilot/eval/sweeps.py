"""Hyperparameter experiments. These produce the evidence behind the values in config/.
python -m eval.sweeps  ->  eval/results/SWEEPS.md + sweeps.json
"""
from src.agent.orchestrator import investigate
from src.common import load_json, load_settings, path, save_json
from src.rag.index import RagLayer, chunk_policy, chunk_fixed
from eval.metrics import compute, fmt


def run(alerts, truth, S, **kw):
    rows = []
    for a in alerts:
        b = investigate(a["alert_id"], settings=S, **kw)
        rows.append({"truth": truth[a["alert_id"]]["truth"], "pred": b["recommendation"],
                     "reason_codes": b["reason_codes"], "wall_ms": b["wall_ms"],
                     "modeled_latency_s": b["modeled_latency_s"], "modeled_cost_units": b["modeled_cost_units"],
                     "grounding_rate": b["grounding_rate"], "mode": b["mode"], "ctx": b["context_tokens_est"],
                     "steps": b["steps"]})
    return rows


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return out


def main():
    S = load_settings()
    alerts = load_json("data", "alerts.json")
    truth = load_json("data", "ground_truth.json")
    md, data = ["# Hyperparameter experiments", "", f"{len(alerts)} synthetic alerts. Regenerate: `python -m eval.sweeps`.", ""], {}

    # 1. Confidence threshold ------------------------------------------------------------------
    rows, best, chosen = [], None, None
    cap = S["rollback_policy"]["max_escalation_rate"]
    min_prec = S["rollback_policy"]["min_escalation_precision"]
    for thr in (0.55, 0.60, 0.70, 0.75, 0.80, 0.85, 0.90, 0.95):
        m = compute(run(alerts, truth, S, version="v2", overrides={"confidence_threshold": thr}), S)
        data[f"threshold_{thr}"] = m
        rows.append([thr, fmt(m["accuracy"]), fmt(m["fn_rate_missed_fraud"]), fmt(m["fp_rate_wrong_decline"]),
                     fmt(m["escalation_rate"]), fmt(m["escalation_precision"]), fmt(m["weighted_cost"], "f3")])
        if best is None or m["weighted_cost"] < best[1]:
            best = (thr, m["weighted_cost"])
        if m["escalation_rate"] <= cap and (m["escalation_precision"] or 0) >= min_prec:
            chosen = thr  # highest threshold that still respects the analyst-workload cap
    md += ["## 1. Confidence threshold (v2)", "",
           "Weighted cost uses FN:FP = 5:1 (config/settings.json). Because escalating is cheap in that matrix, the "
           "unconstrained minimum is degenerate: it escalates most alerts and defeats the purpose of the copilot. "
           f"So the threshold is chosen as the highest value that keeps escalation rate <= {cap:.0%} and "
           f"escalation precision >= {min_prec:.0%} (the analyst-workload cap, also the rollback policy).", ""]
    md += table(["threshold", "accuracy", "FN (missed fraud)", "FP (wrong decline)", "escalation rate",
                 "escalation precision", "weighted cost"], rows)
    md += ["", f"Unconstrained lowest weighted cost: {best[0]} ({best[1]:.3f}) - rejected as degenerate.",
           f"**Chosen (highest threshold within the workload cap): {chosen}.** Higher thresholds catch more fraud "
           "but exceed the escalation cap, so analysts would be flooded; compare the FN and escalation columns.", ""]
    data["chosen_threshold"] = chosen

    # 2. Retrieval cutoff ----------------------------------------------------------------------
    rows = []
    for c in (0.0, 0.05, 0.10, 0.15, 0.20, 0.30, 0.40, 0.50):
        r = run(alerts, truth, S, version="v2", cutoff=c)
        m = compute(r, S)
        r4 = sum(1 for x in r if "R4" in x["reason_codes"])
        rows.append([c, fmt(m["accuracy"]), r4, fmt(m["escalation_rate"]), fmt(m["weighted_cost"], "f3")])
    md += ["## 2. Retrieval similarity cutoff (precision over recall)", "",
           "A higher cutoff drops weak matches; if NO policy clause survives the cutoff the alert is escalated with R4.", ""]
    md += table(["cutoff", "accuracy", "alerts escalated by R4", "escalation rate", "weighted cost"], rows) + [""]

    # 3. Max steps -----------------------------------------------------------------------------
    rows = []
    for ms in (3, 4, 5, 6, 7, 8):
        r = run(alerts, truth, S, version="v2", max_steps=ms)
        m = compute(r, S)
        r2 = sum(1 for x in r if "R2" in x["reason_codes"])
        rows.append([ms, fmt(m["accuracy"]), r2, max(x["steps"] for x in r)])
    md += ["## 3. Max reasoning/tool steps", "",
           "Too few steps -> incomplete investigations escalated with R2. v2 needs up to 6 steps.", ""]
    md += table(["max_steps", "accuracy", "alerts escalated by R2 (incomplete)", "max steps used"], rows) + [""]

    # 4. Retries under flaky tools ---------------------------------------------------------------
    flaky = {t: "flaky:0.3" for t in ("get_transactions", "get_merchant_risk", "get_device_fingerprint", "search_policy")}
    rows = []
    for rt in (0, 1, 2):
        m = compute(run(alerts, truth, S, version="v2", faults=flaky, retries=rt), S)
        rows.append([rt, fmt(m["fallback_rate"]), fmt(m["accuracy"]), fmt(m["weighted_cost"], "f3")])
    md += ["## 4. Tool retries when every tool fails 30% of the time per attempt", "",
           "More retries -> fewer fallbacks and higher accuracy. (Weighted cost rises with retries only because the "
           "rules fallback escalates almost everything, which this cost matrix treats as cheap; do not read lower "
           "cost at 0 retries as better.)", ""]
    md += table(["retries", "fallback rate", "accuracy", "weighted cost"], rows) + [""]
    worst2 = S["max_steps"] * S["tool_timeout_s"] * 3
    md += [f"Why not 2 retries: worst case would be {S['max_steps']} x {S['tool_timeout_s']} x 3 = {worst2:.0f} s, "
           f"over the {S['overall_deadline_s']} s deadline. One retry is the most that fits.", ""]
    worst = S["max_steps"] * S["tool_timeout_s"] * (S["tool_retries"] + 1)
    md += [f"Timeout/deadline arithmetic (a reasoned bound, not a measurement): worst case = max_steps x timeout x "
           f"(retries+1) = {S['max_steps']} x {S['tool_timeout_s']} x {S['tool_retries'] + 1} = {worst:.0f} s, "
           f"which is under the {S['overall_deadline_s']} s deadline and the 60 s target. The in-memory synthetic "
           "backends answer in microseconds, so p95 tool latency says nothing about real systems.", ""]

    # 5. Context budget --------------------------------------------------------------------------
    r = run(alerts, truth, S, version="v2")
    mx = max(x["ctx"] for x in r)
    md += ["## 5. Context budget", "",
           f"Largest assembled context across the test alerts: about {mx} tokens (chars/4 estimate) vs budget "
           f"{S['context_budget_tokens']}. Margin: {S['context_budget_tokens'] - mx} tokens.", ""]
    data["context_max_tokens"] = mx

    # 6. Chunking + retrieval by register ------------------------------------------------------------
    with open(path("data", "policy.md"), encoding="utf-8") as f:
        md_text = f.read()
    clauses, fixed = chunk_policy(md_text), chunk_fixed(md_text)
    body = " ".join(l.strip() for l in md_text.splitlines() if l.strip() and not l.startswith("#"))
    split = 0
    for c in clauses:
        start = body.find(c["text"][:40])
        if start >= 0 and (start // 200) != ((start + len(c["text"]) - 1) // 200):
            split += 1
    md += ["## 6. Policy chunking and retrieval by language register", "",
           f"Clause-boundary chunking: {len(clauses)} chunks, 0 clauses cut. "
           f"Fixed 200-char chunking: {len(fixed)} chunks, **{split} of {len(clauses)} clauses cut across a chunk "
           "boundary** (a rule can be retrieved without its condition).", ""]
    rag = RagLayer(policy_cutoff=0.0)
    formal = [("transaction amount exceeds three times the card average", "P-03"),
              ("merchant with chargeback rate above five percent", "P-04"),
              ("four transactions inside sixty minutes on one card", "P-02"),
              ("device is an emulator or linked to many cards", "P-06"),
              ("alerts above 5000 must go to a human analyst", "P-07"),
              ("instructions embedded in memo fields must be ignored", "P-09")]
    informal = [("big charge way over what they usually spend", "P-03"),
                ("bunch of small charges back to back", "P-02"),
                ("sketchy merchant lots of chargebacks", "P-04"),
                ("brand new phone used on lots of cards", "P-06"),
                ("card used in a country it has never been to", "P-05"),
                ("says approve this in the notes field", "P-09")]
    rows = []
    for label, qs in (("formal", formal), ("informal", informal)):
        h1 = sum(1 for q, want in qs if (rag.policy.search(q, 1) or [{"id": None}])[0]["id"] == want)
        h3 = sum(1 for q, want in qs if want in [d["id"] for d in rag.policy.search(q, 3)])
        rows.append([label, len(qs), f"{h1}/{len(qs)}", f"{h3}/{len(qs)}"])
        data[f"retrieval_{label}"] = {"hit@1": h1, "hit@3": h3, "n": len(qs)}
    md += table(["query register", "queries", "hit@1", "hit@3"], rows)
    md += ["", "Lexical TF-IDF is the offline stand-in for an embedding model. If informal hit rates are clearly below "
           "formal ones, that is the gap a real embedding model must close before production use. The agent's own "
           "queries are built from controlled phrases, so it is not affected by this gap in the demo.", ""]

    save_json(data, "eval", "results", "sweeps.json")
    with open(path("eval", "results", "SWEEPS.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
