"""Regression check between two versions' evaluation metrics, driven by settings.rollback_policy."""


def check(old, new, policy):
    """old/new = metric dicts from eval.metrics. Returns a list of human-readable breaches."""
    breaches = []
    if new["escalation_rate"] > policy["max_escalation_rate"]:
        breaches.append(f"escalation rate {new['escalation_rate']:.1%} > allowed {policy['max_escalation_rate']:.0%}")
    if new["escalation_precision"] is not None and new["escalation_precision"] < policy["min_escalation_precision"]:
        breaches.append(f"escalation precision {new['escalation_precision']:.1%} < required "
                        f"{policy['min_escalation_precision']:.0%}")
    if new["weighted_cost"] - old["weighted_cost"] > policy["max_weighted_cost_increase"]:
        breaches.append(f"weighted error cost {new['weighted_cost']:.3f} worse than old {old['weighted_cost']:.3f}")
    return breaches
