"""Evidence -> features -> flags -> score -> decision.

The two 'models' (small / large) are DETERMINISTIC SIMULATED scorers standing in for two LLMs of
different cost and capability. The escalation rules (R1-R6) are plain code, not model output.
"""
import math
from datetime import datetime

# Fields the reasoner actually reads from each tool (used by the data-minimization audit).
FIELDS_USED = {
    "get_alert": {"alert_id", "card_id", "device_id", "merchant_id", "amount", "currency", "country", "timestamp",
                  "rule_score", "rule_triggered", "merchant_name", "memo"},
    "get_transactions": {"transactions[].amount", "transactions[].country", "transactions[].ts"},
    "get_device_fingerprint": {"first_seen_days", "linked_cards", "emulator", "vpn"},
    "get_merchant_risk": {"risk_score", "chargeback_rate", "category"},
    "search_policy": {"results[].clause_id", "results[].title", "results[].text", "results[].score"},
    "search_case_notes": {"results[].case_id", "results[].outcome", "results[].category", "results[].score",
                          "results[].text"},
}

REASON_TEXT = {
    "R1": "confidence below version threshold",
    "R2": "required tool/step failed or ran out of budget",
    "R3": "conflicting risk and trust signals",
    "R4": "no policy clause retrieved above cutoff",
    "R5": "amount above high-value limit",
    "R6": "embedded instruction detected in an untrusted field",
    "RF": "fallback rules could not reach a confident answer",
    "R7": "brief failed grounding validation",
}


def _ts(s):
    return datetime.fromisoformat(s)


def sigmoid(z):
    return 1 / (1 + math.exp(-z))


def extract(alert, txn, mer, dev):
    f = {"amount": alert["amount"], "country": alert["country"], "rule_score": alert["rule_score"],
         "ratio": None, "velocity": None, "n_txn": None, "new_country": None,
         "merchant_risk": None, "chargeback": None, "category": None, "device": dev}
    if txn is not None:
        rows = txn["transactions"]
        f["n_txn"] = len(rows)
        if rows:
            t_alert = _ts(alert["timestamp"])
            f["ratio"] = alert["amount"] / (sum(r["amount"] for r in rows) / len(rows))
            f["velocity"] = sum(1 for r in rows if (t_alert - _ts(r["ts"])).total_seconds() <= 3600)
            f["new_country"] = alert["country"] not in {r["country"] for r in rows}
    if mer is not None:
        f["merchant_risk"], f["chargeback"], f["category"] = mer["risk_score"], mer["chargeback_rate"], mer["category"]
    return f


def flags(f):
    risk, mild, trust = [], [], []
    r = f["ratio"]
    if r is not None:
        if r > 3:
            risk.append("high_ratio")
        elif r > 2:
            mild.append("mid_ratio")
        if r < 1.5:
            trust.append("normal_amount")
    v = f["velocity"]
    if v is not None:
        if v >= 4:
            risk.append("burst")
        elif v >= 2:
            mild.append("elevated_velocity")
    if f["new_country"]:
        risk.append("new_country")
    ms = f["merchant_risk"]
    if ms is not None:
        if ms >= 70 or f["chargeback"] > 0.05:
            risk.append("high_risk_merchant")
        elif ms >= 50:
            mild.append("watch_merchant")
        if ms < 25 and f["chargeback"] < 0.02:
            trust.append("low_risk_merchant")
    d = f["device"]
    if d:
        if d["emulator"] or d["first_seen_days"] < 3 or d["linked_cards"] >= 4:
            risk.append("bad_device")
        elif d["first_seen_days"] > 180 and d["linked_cards"] <= 1 and not d["vpn"]:
            trust.append("trusted_device")
    conflict = bool(risk) and ("trusted_device" in trust or len(trust) >= 3)
    return {"risk": risk, "mild": mild, "trust": trust, "conflict": conflict}


def score_large(f):
    """Fine-grained scorer. Returns (z, parts)."""
    z, parts = -1.5, []

    def add(name, v):
        nonlocal z
        z += v
        parts.append((name, v))

    r = f["ratio"]
    if r is not None:
        if r > 5: add("ratio>5", 2.0)
        elif r > 3: add("ratio>3", 1.2)
        elif r > 2: add("ratio>2", 0.6)
        elif r < 1.5: add("ratio<1.5", -0.4)
    v = f["velocity"]
    if v is not None:
        if v >= 4: add("velocity>=4", 2.0)
        elif v >= 2: add("velocity>=2", 0.8)
    if f["new_country"]: add("new_country", 1.5)
    ms = f["merchant_risk"]
    if ms is not None:
        if ms >= 70: add("merchant>=70", 1.8)
        elif ms >= 50: add("merchant>=50", 0.8)
        elif ms < 25: add("merchant<25", -0.6)
        if f["chargeback"] > 0.05: add("chargeback>5%", 0.8)
    d = f["device"]
    if d:
        if d["emulator"]: add("emulator", 2.0)
        if d["linked_cards"] >= 4: add("linked_cards>=4", 2.0)
        if d["first_seen_days"] < 3: add("device_new", 1.5)
        if d["vpn"]: add("vpn", 0.6)
        if d["first_seen_days"] > 180 and d["linked_cards"] <= 1 and not d["vpn"]: add("trusted_device", -1.2)
    return z, parts


def score_small(f):
    """Coarse scorer: fewer features, no location logic, no precedent notes."""
    z, parts = -1.5, []

    def add(name, v):
        nonlocal z
        z += v
        parts.append((name, v))

    if f["ratio"] is not None and f["ratio"] > 3: add("ratio>3", 1.5)
    if f["velocity"] is not None and f["velocity"] >= 3: add("velocity>=3", 1.5)
    if f["merchant_risk"] is not None and (f["merchant_risk"] >= 60 or f["chargeback"] > 0.08): add("merchant_high", 1.5)
    d = f["device"]
    if d:
        if d["emulator"] or d["linked_cards"] >= 4 or d["first_seen_days"] < 3: add("device_bad", 3.0)
        elif d["first_seen_days"] > 180 and d["linked_cards"] <= 1: add("device_trusted", -0.8)
    return z, parts


class SimModel:
    def __init__(self, name, settings):
        self.name = name
        self.cfg = settings["models"][name]
        self.uses_notes = name == "large"

    def is_down(self, faults):
        down = (faults or {}).get("model")
        return bool(down) and (down == "all" or self.name in down)

    def assess(self, f, fl, note=None):
        """Return dict(p, parts, note_used). `note` = top trusted precedent or None."""
        z, parts = (score_large if self.name == "large" else score_small)(f)
        note_used = False
        if note and self.uses_notes:
            # P-10 + red-team finding 3.3: precedents are asymmetric. A fraud precedent may raise the score;
            # a 'legit' precedent may NEVER lower it (a wrong precedent cited with confidence is unrecoverable).
            delta = 0.8 if note["outcome"] == "fraud" else 0.0
            z2 = z + delta
            if delta and (z2 >= 0) == (z >= 0):  # and a precedent never flips the direction
                z, note_used = z2, True
                parts.append((f"precedent:{note['case_id']}", delta))
        return {"p": sigmoid(z), "parts": parts, "note_used": note_used}


def decide(p, fl, threshold, amount, clauses, injection, high_value_limit, need_clause=True):
    """Apply the machine-checkable escalation rules. Returns (action, confidence, reason_codes)."""
    conf = max(p, 1 - p)
    reasons = []
    if conf < threshold: reasons.append("R1")
    if fl["conflict"]: reasons.append("R3")
    if need_clause and not clauses: reasons.append("R4")
    if amount > high_value_limit: reasons.append("R5")
    if injection: reasons.append("R6")
    action = "escalate" if reasons else ("decline" if p >= 0.5 else "approve")
    return action, round(conf, 3), reasons
