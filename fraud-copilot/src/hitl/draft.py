"""The ONLY persistence function the agent may call: it can write a DRAFT, never a final decision."""
import json
import os

from ..common import path


def record_path(alert_id):
    return path("records", f"{alert_id}.json")


def save_draft(brief):
    assert brief["status"] == "PENDING_REVIEW", "agent may only write PENDING_REVIEW drafts"
    os.makedirs(path("records"), exist_ok=True)
    rec = {"draft": brief, "final": None}
    with open(record_path(brief["alert_id"]), "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=2, ensure_ascii=False)
    return rec
