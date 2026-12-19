"""Command line for the copilot.

  python -m src.cli investigate A001 [--version v1] [--fail-tool get_merchant_risk=hang]
                                     [--fail-model large|small|all] [--force-model small] [--json]
  python -m src.cli signoff A001 --analyst alice --decision decline [--note "..."]
  python -m src.cli versions
  python -m src.cli switch v2 --reason "..."
  python -m src.cli rollback --reason "..." [--to v1]
"""
import argparse
import json
import sys

from .agent.orchestrator import investigate
from .common import path
from .hitl.signoff import finalize
from .versioning import manager as vm


def parse_faults(tool_fails, model_fail):
    faults = {}
    for item in tool_fails or []:
        tool, _, kind = item.partition("=")
        faults[tool] = kind or "error"
    if model_fail:
        faults["model"] = "all" if model_fail == "all" else [model_fail]
    return faults


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fraud-copilot")
    sub = ap.add_subparsers(dest="cmd", required=True)
    inv = sub.add_parser("investigate")
    inv.add_argument("alert_id")
    inv.add_argument("--version")
    inv.add_argument("--fail-tool", action="append", help="tool=hang|error|flaky:0.3 (simulated failure)")
    inv.add_argument("--fail-model", help="small|large|all (simulated failure)")
    inv.add_argument("--force-model", choices=["small", "large"])
    inv.add_argument("--timeout", type=float, help="tool timeout seconds (override)")
    inv.add_argument("--json", action="store_true")
    inv.add_argument("--llm", action="store_true", help="use real LLMs via OpenRouter (needs OPENROUTER_API_KEY in .env)")
    inv.add_argument("--no-save", action="store_true")
    so = sub.add_parser("signoff")
    so.add_argument("alert_id")
    so.add_argument("--analyst", required=True)
    so.add_argument("--decision", required=True, choices=["approve", "decline", "escalate"])
    so.add_argument("--note", default="")
    sub.add_parser("versions")
    sw = sub.add_parser("switch")
    sw.add_argument("version")
    sw.add_argument("--reason", required=True)
    rb = sub.add_parser("rollback")
    rb.add_argument("--reason", required=True)
    rb.add_argument("--to")
    a = ap.parse_args(argv)

    if a.cmd == "investigate":
        b = investigate(a.alert_id, version=a.version, faults=parse_faults(a.fail_tool, a.fail_model),
                        force_model=a.force_model, timeout_s=a.timeout, save=not a.no_save, use_llm=a.llm,
                        log_path=path("logs", "tool_calls.jsonl"))
        print(json.dumps({k: v for k, v in b.items() if k != "text"}, indent=2) if a.json else b["text"])
        print(f"\n[{b['steps']} steps, {b['n_tool_calls']} tool calls, wall {b['wall_ms']} ms, "
              f"{'measured' if b.get('llm') else 'modeled'} latency {b['modeled_latency_s']} s]")
        if b.get("llm"):
            L = b["llm"]
            print(f"[LLM: {', '.join(L['models'])} | {L['tokens']} tokens | ${L['cost_usd']:.4f}]")
            if L.get("summary"):
                print("AI SUMMARY:", L["summary"])
            if L.get("rationale"):
                print("MODEL RATIONALE (not evidence):", L["rationale"])
    elif a.cmd == "signoff":
        print(json.dumps(finalize(a.alert_id, a.analyst, a.decision, a.note), indent=2))
    elif a.cmd == "versions":
        print("active:", vm.get_active(), "| available:", vm.list_versions())
        for h in vm.read_history():
            print("  ", h)
    elif a.cmd == "switch":
        print(vm.set_active(a.version, a.reason))
    elif a.cmd == "rollback":
        print(vm.rollback(a.reason, a.to))


if __name__ == "__main__":
    sys.exit(main())
