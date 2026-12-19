"""Model router.

Policy (explainable in one breath):
  * Tier is decided BEFORE any data is pulled, from the alert itself:
        HIGH if amount >= high_amount OR upstream rule_score >= high_rule_score, else LOW.
  * LOW  tier -> cheap `small` model first. If it ends up unsure (R1) or sees conflicting signals (R3),
                 CASCADE to the `large` model.
  * HIGH tier -> `large` model first.
  * If the chosen model is down/times out, try the other model; if both fail, rules-based fallback.
Rationale: spend the expensive model only where a wrong answer is costly or the small one is unsure.
"""


def tier_of(alert, settings):
    r = settings["router"]
    high = alert["amount"] >= r["high_amount"] or alert["rule_score"] >= r["high_rule_score"]
    return "high" if high else "low"


def chain_for(tier, force_model=None):
    if force_model:
        return [force_model]
    return ["small", "large"] if tier == "low" else ["large", "small"]


def route_reason(tier, alert, settings):
    r = settings["router"]
    return (f"tier={tier} (amount {alert['amount']} vs {r['high_amount']}, "
            f"rule_score {alert['rule_score']} vs {r['high_rule_score']})")
