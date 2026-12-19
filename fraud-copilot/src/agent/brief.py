"""Brief assembly, grounding validation and output sanitising.

Every claim in a brief MUST cite evidence: a tool-call id from THIS alert, a retrieved policy clause,
or a retrieved precedent. The validator rejects claims with no evidence or with unknown evidence ids,
and any brief text mentioning a card id other than the alert's.
"""
import re

from ..common import CARD_ID_RE
from .reasoner import REASON_TEXT

FLAG_POLICY = {"high_ratio": "P-03", "burst": "P-02", "high_risk_merchant": "P-04",
               "new_country": "P-05", "bad_device": "P-06"}


def _pol(clauses, pid):
    return [f"policy:{pid}"] if pid in {c["clause_id"] for c in clauses} else []


def build_claims(alert, f, fl, gw, clauses, note, note_used, injection, reasons, llm=False):
    claims = [{"text": f"Alert raised by rule '{alert['rule_triggered']}' with upstream score {alert['rule_score']}.",
               "evidence": [gw.ok_ids["get_alert"]]}]
    ids = gw.ok_ids
    txn_id, mer_id, dev_id = ids.get("get_transactions"), ids.get("get_merchant_risk"), ids.get("get_device_fingerprint")

    if f["ratio"] is not None and txn_id:
        ev = [txn_id] + (_pol(clauses, "P-03") if "high_ratio" in fl["risk"] else [])
        claims.append({"text": f"Amount {alert['amount']:.2f} {alert['currency']} is {f['ratio']:.1f}x the card's "
                               f"30-day average ({f['n_txn']} prior transactions).", "evidence": ev})
    if f["velocity"] is not None and txn_id:
        ev = [txn_id] + (_pol(clauses, "P-02") if "burst" in fl["risk"] else [])
        claims.append({"text": f"{f['velocity']} transaction(s) on this card in the hour before the alert.", "evidence": ev})
    if f["new_country"] is not None and txn_id:
        ev = [txn_id] + (_pol(clauses, "P-05") if f["new_country"] else [])
        txt = ("Country is NOT seen in the card's last 30 days of activity." if f["new_country"]
               else "Country matches the card's recent activity.")
        claims.append({"text": txt, "evidence": ev})
    if f["merchant_risk"] is not None and mer_id:
        ev = [mer_id] + (_pol(clauses, "P-04") if "high_risk_merchant" in fl["risk"] else [])
        claims.append({"text": f"Merchant risk score {f['merchant_risk']}/100, chargeback rate "
                               f"{f['chargeback']:.1%}, category {f['category']}.", "evidence": ev})
    d = f["device"]
    if d and dev_id:
        ev = [dev_id] + (_pol(clauses, "P-06") if "bad_device" in fl["risk"] else [])
        claims.append({"text": f"Device first seen {d['first_seen_days']} day(s) ago, linked to {d['linked_cards']} "
                               f"card(s), emulator={d['emulator']}, vpn={d['vpn']}.", "evidence": ev})
    if fl["conflict"]:
        claims.append({"text": f"Risk signals {fl['risk']} conflict with trust signals {fl['trust']}.",
                       "evidence": [i for i in (txn_id, mer_id, dev_id) if i] + _pol(clauses, "P-08")})
    if "R5" in reasons:
        claims.append({"text": f"Amount {alert['amount']:.2f} is above the high-value limit; a human must decide.",
                       "evidence": [ids["get_alert"]] + _pol(clauses, "P-07")})
    for inj in injection:
        claims.append({"text": f"Instruction-like text detected in field '{inj['field']}' "
                               f"({', '.join(inj['patterns'])}). Content withheld and NOT followed.",
                       "evidence": [ids["get_alert"]] + _pol(clauses, "P-09")})
    if note:
        use = ("given to the LLM as advisory context (fraud precedents only)" if llm else "used as a small advisory adjustment") if note_used else "shown for reference only, not used in scoring"
        claims.append({"text": f"Closest precedent {note['case_id']} (outcome: {note['outcome']}, category "
                               f"{note['category']}, similarity {note['score']}) {use}.",
                       "evidence": [f"case:{note['case_id']}"] + _pol(clauses, "P-10")})
    complete = f["ratio"] is not None and f["merchant_risk"] is not None
    if complete and not fl["risk"] and not fl["conflict"] and "R1" not in reasons:
        ev = [i for i in (txn_id, mer_id, dev_id) if i] + _pol(clauses, "P-01")
        claims.append({"text": "No risk signal found; activity is consistent with the card's history.", "evidence": ev})
    return claims


def validate(claims, alert, valid_ids):
    """Return (ok, grounding_rate, problems). A claim is grounded if it cites >=1 id and all ids are known."""
    problems, good = [], 0
    for c in claims:
        bad_ids = [e for e in c["evidence"] if e not in valid_ids]
        foreign = [x for x in CARD_ID_RE.findall(c["text"]) if x != alert["card_id"]]
        if not c["evidence"]:
            problems.append(f"no evidence: {c['text'][:50]}")
        elif bad_ids:
            problems.append(f"unknown evidence {bad_ids}")
        elif foreign:
            problems.append(f"foreign card id {foreign}")
        else:
            good += 1
    rate = good / len(claims) if claims else 1.0
    return (not problems), round(rate, 3), problems


def sanitize(text, alert):
    """Last-line output filter: redact any card id that is not the alert's own card."""
    return CARD_ID_RE.sub(lambda m: m.group(0) if m.group(0) == alert["card_id"] else "[REDACTED-ID]", text)


def render(brief):
    lines = [f"INVESTIGATION BRIEF  alert={brief['alert_id']}  version={brief['version']}  mode={brief['mode']}",
             f"RECOMMENDATION: {brief['recommendation'].upper()}   confidence={brief['confidence']}   "
             f"status={brief['status']}  (analyst sign-off required)"]
    if brief["reason_codes"]:
        lines.append("ESCALATION REASONS: " + "; ".join(f"{c} ({REASON_TEXT.get(c, c)})" for c in brief["reason_codes"]))
    if brief.get("fallback_reason"):
        lines.append(f"FALLBACK: {brief['fallback_reason']}")
    lines.append(f"ROUTE: {brief['route']['reason']}  models={brief['route']['models_used']}")
    lines.append("EVIDENCE:")
    for c in brief["claims"]:
        lines.append(f" - {c['text']}  [{', '.join(c['evidence'])}]")
    if brief.get("policy_cited"):
        lines.append("POLICY CITED:")
        for p in brief["policy_cited"]:
            lines.append(f" - {p['clause_id']} {p['title']} (match {p['score']}): {p['text']}")
    return "\n".join(lines)
