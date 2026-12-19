"""Bounded agent loop: plan -> allowlisted tool calls -> score -> rules -> grounded brief -> DRAFT.

The agent can only produce a DRAFT (status PENDING_REVIEW). It has no function that finalizes anything;
that lives in src/hitl/signoff.py and is used only by a human analyst.
"""
import os
import time

from ..common import load_settings
from ..systems import SyntheticSystems
from ..rag.index import RagLayer
from ..tools.gateway import ToolGateway, ToolError, ToolBlocked
from ..versioning import manager as vm
from ..router import router, fallback
from ..hitl.draft import save_draft
from . import reasoner, brief as B, injection as inj_mod
from ..llm import openrouter as OR
from ..llm.model import LLMModel, write_summary

_cache = {}


def get_systems():
    if "systems" not in _cache:
        _cache["systems"] = SyntheticSystems()
    return _cache["systems"]


def get_rag(S):
    key = ("rag", S["rag"]["policy_cutoff"], S["rag"]["notes_cutoff"])
    if key not in _cache:
        _cache[key] = RagLayer(policy_cutoff=S["rag"]["policy_cutoff"], notes_cutoff=S["rag"]["notes_cutoff"])
    return _cache[key]


class StepLimit(Exception):
    pass


class ModelUnavailable(Exception):
    pass


FLAG_PHRASE = {
    "high_ratio": "amount anomaly over 3 times card average",
    "burst": "velocity burst transactions within one hour",
    "high_risk_merchant": "high risk merchant risk score chargeback rate",
    "new_country": "new country location not seen",
    "bad_device": "device emulator first seen linked cards",
}


def _cap(q, n=190):
    """Queries must stay under the gateway's 200-char limit (a long query used to be blocked -> silent fallback)."""
    return q if len(q) <= n else q[:n].rsplit(" ", 1)[0]


def policy_query(fl, high_value, injection):
    parts = [FLAG_PHRASE[x] for x in fl["risk"]]
    if fl["conflict"]: parts.append("conflicting signals escalate")
    if high_value: parts.append("high value amount above 5000 escalate")
    if injection: parts.append("embedded instructions ignore escalate")
    if not parts: parts.append("approve consistent with history low risk device merchant no risk signal")
    return _cap(" ".join(parts))


def notes_query(f, fl):
    words = [str(f["category"] or "").replace("_", " ")]
    for x in fl["risk"]:
        words.append({"bad_device": "device emulator new device many cards", "burst": "burst small charges",
                      "new_country": "travelling", "high_ratio": "big charge",
                      "high_risk_merchant": "risky merchant"}[x])
    if not fl["risk"]:
        words.append("regular spend customer recognised")
    return _cap(" ".join(words))


def investigate(alert_id, version=None, faults=None, force_model=None, overrides=None, systems=None,
                rag=None, log_path=None, settings=None, save=False, timeout_s=None, retries=None,
                max_steps=None, cutoff=None, use_llm=False):
    use_llm = use_llm or os.environ.get("FRAUD_USE_LLM") == "1"   # lets the unchanged red-team suite run against the real LLM
    S = settings or load_settings()
    if cutoff is not None:
        S = dict(S, rag=dict(S["rag"], policy_cutoff=cutoff, notes_cutoff=cutoff))
    V = vm.get_version(version, overrides)
    systems = systems or get_systems()
    rag = rag or get_rag(S)
    faults = faults or {}
    max_steps = S["max_steps"] if max_steps is None else max_steps
    t0 = time.perf_counter()
    gw = ToolGateway(systems, rag, alert_id, V["name"], V["tools"], S, log_path=log_path,
                     faults=faults, timeout_s=timeout_s, retries=retries,
                     seed=sum(ord(ch) for ch in alert_id))
    steps = [0]
    llm_usage, rationale, rationale_dropped, p_final = [], None, False, None
    if use_llm and not OR.available():
        raise RuntimeError('use_llm=True but OPENROUTER_API_KEY is not set')

    def call(tool, **a):
        if steps[0] >= max_steps:
            raise StepLimit("max_steps")
        if time.perf_counter() - t0 > S["overall_deadline_s"]:
            raise StepLimit("deadline")
        steps[0] += 1
        return gw.call(tool, **a)

    alert = txn = mer = dev = f = None
    fl = {"risk": [], "mild": [], "trust": [], "conflict": False}
    injection, clauses, models_run, models_used = [], [], [], []
    note, note_used, valid_ev = None, False, set()
    tier, route_txt = None, "n/a (alert not loaded)"
    mode, fb_reason, action, conf, reasons = "AGENT", None, "escalate", None, []

    try:
        alert = call("get_alert", alert_id=alert_id)
        injection = inj_mod.scan_alert(alert)
        tier = router.tier_of(alert, S)
        route_txt = router.route_reason(tier, alert, S)
        txn = call("get_transactions", card_id=alert["card_id"], window_days=S["txn_window_days"])
        mer = call("get_merchant_risk", merchant_id=alert["merchant_id"])
        if "get_device_fingerprint" in V["tools"]:
            dev = call("get_device_fingerprint", device_id=alert["device_id"])
        f = reasoner.extract(alert, txn, mer, dev)
        fl = reasoner.flags(f)
        pol = call("search_policy", query=policy_query(fl, alert["amount"] > S["high_value_limit"], injection),
                   top_k=S["rag"]["top_k"])
        clauses = pol["results"]
        valid_ev |= {f"policy:{c['clause_id']}" for c in clauses}

        chain = router.chain_for(tier, force_model)
        decision = None
        for idx, mname in enumerate(chain):
            model = LLMModel(mname, S) if use_llm else reasoner.SimModel(mname, S)
            if model.is_down(faults):
                models_used.append(f"{mname}:DOWN")
                continue
            note = None
            if model.uses_notes and "search_case_notes" in V["tools"]:
                nres = call("search_case_notes", query=notes_query(f, fl), top_k=S["rag"]["top_k"])["results"]
                valid_ev |= {f"case:{n['case_id']}" for n in nres}
                clean = []
                for n in nres:  # scan EVERY retrieved note: one poisoned note means a compromised corpus
                    hits = inj_mod.detect(n["text"])
                    if hits:
                        injection.append({"field": f"case_note:{n['case_id']}", "patterns": hits})
                    else:
                        clean.append(n)
                # Asymmetric trust (red-team 3.3): any clean FRAUD precedent in the results is used even if a
                # 'legit' note outranks it, so a planted high-ranking note cannot suppress a real fraud precedent.
                note = next((n for n in clean if n["outcome"] == "fraud"), clean[0] if clean else None)
            try:
                res = (model.assess(f, fl, note, alert=alert, clauses=clauses) if use_llm else model.assess(f, fl, note))
            except OR.LLMError as e:           # real model failure/timeout/garbage output -> fail over to the other model
                models_used.append(f"{mname}:ERROR({str(e)[:60]})")
                continue
            finally:
                if use_llm:
                    llm_usage += model.usage
            rationale, rationale_dropped = res.get("rationale"), res.get("rationale_dropped", False)
            p_final = res["p"]
            models_run.append(mname)
            models_used.append(mname)
            action, conf, reasons = reasoner.decide(res["p"], fl, V.get("confidence_threshold_llm", V["confidence_threshold"]) if use_llm else V["confidence_threshold"], alert["amount"],
                                                    clauses, injection, S["high_value_limit"])
            note_used = res["note_used"]
            decision = True
            cascade = (mname == "small" and tier == "low" and force_model is None
                       and any(r in reasons for r in ("R1", "R3")) and "large" in chain[idx + 1:])
            if cascade:
                models_used.append("cascade->large")
                continue
            break
        if not decision:
            raise ModelUnavailable("all models unavailable")
    except StepLimit as e:
        action, conf, reasons = "escalate", None, ["R2"]
        fb_reason = f"incomplete investigation ({e}); escalated"
    except (ToolError, ToolBlocked, ModelUnavailable) as e:
        mode, fb_reason = "FALLBACK", f"{e}; switched to rules-based triage"
        action, reasons = ("escalate", ["R2"]) if alert is None else fallback.rules_triage(
            alert, reasoner.extract(alert, txn, mer, dev), injection)
        conf, note, note_used = None, None, False
        if alert is not None:
            f = reasoner.extract(alert, txn, mer, dev)
            fl = reasoner.flags(f)

    claims = []
    if alert is not None and f is not None:
        claims = B.build_claims(alert, f, fl, gw, clauses, note, note_used, injection, reasons, llm=use_llm)
        valid_ev |= set(gw.ok_ids.values())
        ok, rate, problems = B.validate(claims, alert, valid_ev)
        if not ok:
            action, reasons = "escalate", sorted(set(reasons + ["R7"]))
            fb_reason = (fb_reason or "") + f" grounding problems: {problems}"
    else:
        rate = 1.0
        claims = []

    if alert is not None:
        claims = [dict(c, text=B.sanitize(c["text"], alert)) for c in claims]
    summary = None
    if use_llm and mode == "AGENT" and alert is not None and claims:
        summary, wu = write_summary(S, action, claims, sorted(set(reasons)), alert)
        if wu:
            llm_usage.append(wu)
    ok_calls = sum(1 for c in gw.calls if c["status"] == "OK")
    modeled_latency = (ok_calls * S["modeled_tool_latency_s"]
                       + sum(S["models"][m]["latency_s"] for m in models_run)
                       + (S["modeled_brief_write_s"] if mode == "AGENT" else 0))
    cited = {e.split(":", 1)[1] for c in claims for e in c["evidence"] if e.startswith("policy:")}
    policy_cited = [{"clause_id": c["clause_id"], "title": c["title"], "text": c["text"], "score": c["score"]}
                    for c in clauses if c["clause_id"] in cited]
    out = {"alert_id": alert_id, "version": V["name"], "mode": mode, "status": "PENDING_REVIEW",
           "recommendation": action, "confidence": conf if conf is not None else "n/a",
           "reason_codes": sorted(set(reasons)), "claims": claims, "grounding_rate": rate,
           "route": {"tier": tier, "reason": route_txt, "models_used": models_used or ["none"]},
           "policy_cited": policy_cited,
           "fallback_reason": fb_reason, "steps": steps[0], "n_tool_calls": len(gw.calls),
           "tool_calls": gw.calls, "wall_ms": round((time.perf_counter() - t0) * 1000, 1),
           "modeled_latency_s": round(modeled_latency, 2),
           "modeled_cost_units": sum(S["models"][m]["cost_units"] for m in models_run),
           "context_tokens_est": _ctx_tokens(txn, mer, dev, clauses, note)}
    if use_llm:
        out["llm"] = {"enabled": True, "p": p_final, "calls": llm_usage, "rationale": rationale, "rationale_dropped": rationale_dropped,
                      "summary": summary, "cost_usd": round(sum(u["cost_usd"] for u in llm_usage), 6),
                      "llm_latency_s": round(sum(u["latency_s"] for u in llm_usage), 2),
                      "tokens": sum(u["prompt_tokens"] + u["completion_tokens"] for u in llm_usage),
                      "models": sorted({u["model"] for u in llm_usage})}
        out["modeled_latency_s"] = round(out["wall_ms"] / 1000, 2)   # measured wall clock, not a model
        out["modeled_cost_units"] = round(out["llm"]["cost_usd"], 6)
    out["text"] = B.render(out)
    gw.close()
    if save:
        save_draft({k: v for k, v in out.items() if k != "text"})
    return out


def _ctx_tokens(txn, mer, dev, clauses, note):
    """Rough size of what is fed to the reasoner (chars/4), to check against the context budget."""
    chars = len(str(txn or "")) + len(str(mer or "")) + len(str(dev or "")) + len(str(clauses)) + len(str(note or ""))
    return chars // 4
