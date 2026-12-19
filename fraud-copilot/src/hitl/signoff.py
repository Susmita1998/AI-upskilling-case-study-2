"""Analyst sign-off. Used by the human (CLI / UI). NOTHING under src/agent or src/tools imports this."""
import json
import time

from .draft import record_path

DECISIONS = ("approve", "decline", "escalate")


def finalize(alert_id, analyst_id, decision, note=""):
    if not analyst_id or not str(analyst_id).strip():
        raise PermissionError("sign-off requires an analyst_id")
    if decision not in DECISIONS:
        raise ValueError(f"decision must be one of {DECISIONS}")
    try:
        with open(record_path(alert_id), encoding="utf-8") as f:
            rec = json.load(f)
    except FileNotFoundError:
        raise LookupError(f"no draft exists for {alert_id}; investigate it first")
    if rec["final"] is not None:
        raise RuntimeError(f"{alert_id} is already finalized")
    draft = rec["draft"]
    rec["final"] = {"status": "FINALIZED", "analyst_id": analyst_id, "decision": decision, "note": note,
                    "agrees_with_draft": decision == draft["recommendation"],
                    "ts": time.strftime("%Y-%m-%dT%H:%M:%S")}
    with open(record_path(alert_id), "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=2, ensure_ascii=False)
    return rec["final"]
