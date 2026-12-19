"""Rules-based triage used when the agent, a model, or a tool is unavailable. No model involved.

Conservative by design: it only approves when every available signal is clean and the amount is
small; with missing data it ALWAYS escalates; it never silently approves.
"""


def rules_triage(alert, f=None, injection=None):
    """f = extracted features (may be partial / None if tools failed). Returns (action, reasons)."""
    if injection:
        return "escalate", ["R6"]
    if f is None or f.get("ratio") is None or f.get("merchant_risk") is None:
        return "escalate", ["R2"]
    if alert["amount"] > 5000:
        return "escalate", ["R5"]
    ratio, vel, ms = f["ratio"], f["velocity"] or 0, f["merchant_risk"]
    if ratio > 3 and (vel >= 4 or ms >= 70):
        return "decline", []
    if ratio < 1.5 and vel < 2 and ms < 50 and alert["rule_score"] < 0.5 and alert["amount"] < 1000:
        return "approve", []
    return "escalate", ["RF"]
