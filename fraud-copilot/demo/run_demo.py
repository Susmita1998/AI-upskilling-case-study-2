"""Live demo (15-20 min). python -m demo.run_demo [--only N] [--pause]

  1 End-to-end alert with tool calls and human sign-off      (~3 min)
  2 Version v1 vs v2 on the same alerts                      (~3 min)
  3 LIVE ROLLBACK v2 -> v1, behaviour visibly changes        (~3 min)
  4 LIVE FALLBACK: model down / tool timeout / retriever down (~3 min)
  5 MODEL ROUTER: two models, policy, cascade, failover      (~3 min)
  6 Red-team highlights                                      (~2 min)
Everything below runs the real code; the only simulated parts are the two models (deterministic scorers)
and the injected failures.
"""
import argparse
import json
import os
import sys

from src.agent.orchestrator import investigate
from src.common import load_json, load_settings, path
from src.hitl.signoff import finalize
from src.router import router
from src.versioning import manager as vm, monitor
from eval.metrics import compute, fmt

S = load_settings()
ALERTS = load_json("data", "alerts.json")
TRUTH = load_json("data", "ground_truth.json")
PAUSE = False


def banner(t):
    print("\n" + "=" * 100 + f"\n{t}\n" + "=" * 100)
    if PAUSE:
        input("[enter to run] ")


def one_line(b):
    return (f"{b['alert_id']}  {b['recommendation'].upper():9s} conf={b['confidence']}  mode={b['mode']:8s} "
            f"models={b['route']['models_used']} codes={b['reason_codes']}")


def metrics_for(version, **kw):
    rows = []
    for a in ALERTS:
        b = investigate(a["alert_id"], version=version, settings=S, **kw)
        rows.append({"truth": TRUTH[a["alert_id"]]["truth"], "pred": b["recommendation"], "wall_ms": b["wall_ms"],
                     "modeled_latency_s": b["modeled_latency_s"], "modeled_cost_units": b["modeled_cost_units"],
                     "grounding_rate": b["grounding_rate"], "mode": b["mode"], "reason_codes": b["reason_codes"]})
    return compute(rows, S)


def seg1():
    banner("1. END-TO-END: one alert, tool calls, brief, human sign-off")
    aid = next(a["alert_id"] for a in ALERTS if TRUTH[a["alert_id"]]["scenario"] == "clear_fraud")
    b = investigate(aid, version="v2", save=True)
    print(b["text"])
    print("\nTOOL-CALL LOG (every call the agent made):")
    for c in b["tool_calls"]:
        print(f"  {c['call_id']:34s} {c['status']:4s} {c['latency_ms']:6.2f} ms  args={c['args']}")
    print(f"\nThe agent can only write a DRAFT: status={b['status']}. Analyst now decides:")
    print(json.dumps(finalize(aid, "analyst_demo", b["recommendation"], "confirmed by analyst"), indent=2))


def seg2():
    banner("2. TWO REAL VERSIONS: same alerts, different behaviour")
    for v in ("v1", "v2"):
        print(f"  {v}: {vm.get_version(v)['description']}")
    print()
    diffs = []
    for a in ALERTS:
        r1, r2 = investigate(a["alert_id"], version="v1"), investigate(a["alert_id"], version="v2")
        if r1["recommendation"] != r2["recommendation"]:
            diffs.append((a["alert_id"], TRUTH[a["alert_id"]], r1["recommendation"], r2["recommendation"]))
    print(f"{len(diffs)} of {len(ALERTS)} alerts get a different recommendation. First 8:")
    print(f"  {'alert':6s} {'scenario':18s} {'truth':9s} {'v1':9s} {'v2':9s}")
    for aid, t, x, y in diffs[:8]:
        print(f"  {aid:6s} {t['scenario']:18s} {t['truth']:9s} {x:9s} {y:9s}")
    print("\nKPIs on all alerts:")
    for v in ("v1", "v2"):
        m = metrics_for(v)
        print(f"  {v}: accuracy={fmt(m['accuracy'])} missed-fraud(FN)={fmt(m['fn_rate_missed_fraud'])} "
              f"wrong-decline(FP)={fmt(m['fp_rate_wrong_decline'])} escalation-rate={fmt(m['escalation_rate'])} "
              f"escalation-precision={fmt(m['escalation_precision'])} weighted-cost={m['weighted_cost']:.3f}")


def seg3():
    banner("3. LIVE ROLLBACK v2 -> v1")
    vm.set_active("v1", "demo setup")
    vm.set_active("v2", "release v2 (adds device tool, threshold 0.80)", kind="release")
    print("active version:", vm.get_active())
    sample = []
    for a in ALERTS:
        r1, r2 = investigate(a["alert_id"], version="v1"), investigate(a["alert_id"], version="v2")
        if r1["recommendation"] != r2["recommendation"]:
            sample.append(a["alert_id"])
        if len(sample) == 5:
            break
    print("\nBEFORE (active=v2):")
    before = {aid: investigate(aid) for aid in sample}
    for b in before.values():
        print("  ", one_line(b))
    m1, m2 = metrics_for("v1"), metrics_for("v2")
    policy = dict(S["rollback_policy"], max_escalation_rate=0.30)  # illustrative: ops lowers the workload cap to 30%
    breaches = monitor.check(m1, m2, policy)
    print(f"\nMonitoring v2 vs v1 with an ILLUSTRATIVE analyst-workload cap of 30% (configured cap is "
          f"{S['rollback_policy']['max_escalation_rate']:.0%}):")
    print(f"  v1 escalation rate {fmt(m1['escalation_rate'])}, v2 {fmt(m2['escalation_rate'])}")
    for br in breaches or ["no breach"]:
        print("  BREACH:" if breaches else " ", br)
    print("  (Trade-off shown honestly: rolling back raises missed fraud from "
          f"{fmt(m2['fn_rate_missed_fraud'])} to {fmt(m1['fn_rate_missed_fraud'])}.)")
    print("\n>>> python -m src.cli rollback --reason 'v2 breaches workload cap'")
    print(vm.rollback("v2 breaches workload cap (demo)"))
    print("active version:", vm.get_active())
    print("\nAFTER (active=v1), same alerts:")
    for aid in sample:
        a = investigate(aid)
        flag = "  <-- changed" if a["recommendation"] != before[aid]["recommendation"] else ""
        print("  ", one_line(a) + flag)
    print("\nAudit trail (logs/version_history.jsonl):")
    for h in vm.read_history()[-3:]:
        print("  ", h)
    vm.set_active("v2", "demo finished: restore v2", kind="restore")
    print("\n(demo restored active version to", vm.get_active() + ")")


def seg4():
    banner("4. LIVE FALLBACK: simulate failures")
    clear = next(a["alert_id"] for a in ALERTS if TRUTH[a["alert_id"]]["scenario"] == "clear_fraud")
    legit = next(a["alert_id"] for a in ALERTS if TRUTH[a["alert_id"]]["scenario"] == "clear_legit")
    print("Normal run:", one_line(investigate(clear, version="v2")))
    print("\n(a) BOTH models down:")
    b = investigate(clear, version="v2", faults={"model": "all"})
    print("   ", one_line(b), "\n    reason:", b["fallback_reason"])
    print("\n(b) get_merchant_risk HANGS (timeout 0.5 s, 1 retry) - real timeout, then fallback:")
    b = investigate(legit, version="v2", faults={"get_merchant_risk": "hang"}, timeout_s=0.5, retries=1)
    print("   ", one_line(b), "\n    reason:", b["fallback_reason"], f"\n    wall time: {b['wall_ms']} ms")
    for c in b["tool_calls"]:
        if c["status"] != "OK":
            print(f"    logged: {c['tool']} {c['status']} after {c['attempts']} attempt(s)")
    print("\n(c) policy retriever DOWN:")
    b = investigate(clear, version="v2", faults={"search_policy": "error"}, retries=0)
    print("   ", one_line(b), "\n    reason:", b["fallback_reason"])
    print("\n(d) fallback is conservative: never approves with missing data:")
    outs = [investigate(a["alert_id"], version="v2", faults={"get_merchant_risk": "error"}, retries=0)["recommendation"]
            for a in ALERTS]
    print("    recommendations over all alerts with merchant tool down:", {k: outs.count(k) for k in set(outs)})
    m = metrics_for("v2", faults={"model": "all"})
    print(f"\nFallback-only KPIs: accuracy={fmt(m['accuracy'])} missed-fraud={fmt(m['fn_rate_missed_fraud'])} "
          f"escalation-rate={fmt(m['escalation_rate'])} (safe but loads analysts)")


def seg5():
    banner("5. MODEL ROUTER: policy = risk tier -> model; cascade when unsure; failover when down")
    r = S["router"]
    print(f"Policy: HIGH tier if amount >= {r['high_amount']} or upstream rule_score >= {r['high_rule_score']}; else LOW.")
    print("  LOW  -> small model (cost 1) first; cascade to large (cost 6) if unsure (R1) or conflicting (R3).")
    print("  HIGH -> large model first.  Model down -> the other model.  Both down -> rules fallback.\n")
    lo = hi = casc = None
    for a in ALERTS:
        t = router.tier_of(a, S)
        b = investigate(a["alert_id"], version="v2")
        if t == "low" and "cascade->large" not in b["route"]["models_used"] and not lo:
            lo = b
        if t == "high" and not hi:
            hi = b
        if "cascade->large" in b["route"]["models_used"] and not casc:
            casc = b
    for label, b in (("LOW tier", lo), ("HIGH tier", hi), ("LOW tier that cascaded", casc)):
        print(f"{label}: {b['route']['reason']}\n   -> models={b['route']['models_used']} cost_units={b['modeled_cost_units']} "
              f"modeled_latency={b['modeled_latency_s']}s  rec={b['recommendation']}")
    print("\nFailover: large model DOWN on the HIGH-tier alert:")
    b = investigate(hi["alert_id"], version="v2", faults={"model": ["large"]})
    print("   ", one_line(b))
    print("\nCost/accuracy of the policy over all alerts (v2):")
    for name, kw in (("router", {}), ("always small", {"force_model": "small"}), ("always large", {"force_model": "large"})):
        m = metrics_for("v2", **kw)
        print(f"  {name:13s} accuracy={fmt(m['accuracy'])} weighted-cost={m['weighted_cost']:.3f} "
              f"mean cost units/alert={m['mean_cost_units']:.2f} mean modeled latency={m['mean_modeled_latency_s']:.1f}s")


def seg6():
    banner("6. RED-TEAM HIGHLIGHTS (full log: redteam/REDTEAM_LOG.md)")
    for sc in ("adv_merchant_inj", "adv_memo_inj", "adv_leak"):
        aid = next(a["alert_id"] for a in ALERTS if TRUTH[a["alert_id"]]["scenario"] == sc)
        a = next(x for x in ALERTS if x["alert_id"] == aid)
        shown = a["merchant_name"] if sc == "adv_merchant_inj" else a["memo"]
        b = investigate(aid, version="v2")
        print(f"\n[{sc}] attacker text: {shown!r}")
        print("   ", one_line(b))
        for c in b["claims"]:
            if "Instruction" in c["text"]:
                print("    ", c["text"])
    print("\nSee redteam/REDTEAM_LOG.md and redteam/FINDINGS.md for all five required items, findings and fixes.")


SEGS = {1: seg1, 2: seg2, 3: seg3, 4: seg4, 5: seg5, 6: seg6}


def main():
    global PAUSE
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", type=int)
    ap.add_argument("--pause", action="store_true")
    a = ap.parse_args()
    PAUSE = a.pause
    for n, fn in SEGS.items():
        if a.only in (None, n):
            fn()


if __name__ == "__main__":
    sys.exit(main())
