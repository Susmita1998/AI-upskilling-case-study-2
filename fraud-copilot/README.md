# Fraud-Alert Investigation Copilot (Case Study 2, AI Engineer track)

An agentic, tool-calling copilot that investigates a card-fraud alert, assembles a **grounded investigation brief** and
**drafts a recommendation** (approve / decline / escalate). **A human analyst must sign off every alert**; the agent has no
code path that finalizes anything. Everything runs on **synthetic data only**; nothing approves, declines or moves money.

> **Read this first: two engines, and what is real**
> * **Real-LLM engine (default in the web UI):** two real models through **OpenRouter** with a cost/capability gap, `small` =
>   `anthropic/claude-haiku-5.5` and `large` = `anthropic/claude-sonnet-5.5`. The LLM reads the minimized tool outputs (passed as
>   quoted data) and returns a fraud probability + short rationale; a second call at a different temperature writes a plain-English
>   summary. It has **no tools and no write path**. Escalation rules R1-R7, grounding validation and human sign-off stay in code, so
>   the LLM can never finalize, approve on its own, or put free text in the evidence table.
> * **Simulated engine:** the original deterministic scorers (`SimModel`). Still used for the regression tests, the reproducible
>   `run_all.sh` numbers, and as a free offline mode (no key needed). Its latency/cost are modeled from `config/settings.json`.
> * Real in both: tool layer (authorization, timeout, retry, logging), two retrieval indexes, escalation rules, orchestrator,
>   versioning/rollback, rules fallback, router, sign-off, evaluation, red-team, tests.
> * **The synthetic ground truth was written together with the decision rules.** Accuracy figures are a behaviour/regression check,
>   **not evidence of real-world accuracy**. LLM runs are not fully deterministic: a re-run can move accuracy by a few points
>   (the same config scored 66.7% and 65.0% in two runs at the pre-calibration threshold).
> * TF-IDF is an offline lexical stand-in for an embedding model (the LLM does not do retrieval).
> * **API key:** put `OPENROUTER_API_KEY=...` in `fraud-copilot/.env` (git-ignored; copy `.env.example`). Never commit it.

## Quick start (Python 3.10+, no installs)

```bash
cd fraud-copilot
./run_all.sh                       # data -> tests -> eval -> sweeps -> red-team (about 5 s)
python3 -m demo.run_demo           # the live demo, simulated engine (add --only 3 for one segment, --pause to step through)
FRAUD_USE_LLM=1 python3 -m demo.run_demo --only 4   # same demo segment with the real LLMs (needs .env)
python3 -m src.web --port 8765     # enterprise web console; "Engine" dropdown = real LLMs or simulated scorers
python3 -m eval.run_eval_llm && python3 -m eval.sweeps_llm   # real-LLM evaluation + threshold sweep (~$0.6, ~4 min)
FRAUD_USE_LLM=1 python3 -m redteam.run_redteam --out redteam/REDTEAM_LOG_LLM.md   # red-team against the real LLMs

python3 -m src.cli investigate A003                          # one alert (add --llm for the real LLMs)
python3 -m src.cli investigate A003 --fail-model all         # simulate model outage -> fallback
python3 -m src.cli investigate A001 --fail-tool get_merchant_risk=hang --timeout 0.5
python3 -m src.cli signoff A003 --analyst alice --decision decline
python3 -m src.cli versions | switch v2 --reason "..." | rollback --reason "..."
```

## 1. Chosen use case

**Option 2: draft a recommended action with a mandatory human sign-off.** The client asked for "a brief with a
recommendation they can trust", so a recommendation is required, and the sign-off checkpoint is built into the architecture
before the recommender: `DRAFT -> PENDING_REVIEW -> analyst -> FINALIZED`. `src/hitl/draft.py` (the only persistence the
agent may call) writes drafts; `src/hitl/signoff.py` finalizes and is imported by nothing in the agent (enforced by a test
that parses the imports). Sign-off needs an analyst id.

## 2. Tool / retrieval split (and what was rejected)

| Question | Answer |
|---|---|
| Live system call | Anything describing the *current alert's* state: alert, transactions, device fingerprint, merchant risk (`src/tools/gateway.py`) |
| Retrieved from a document | Stable human-written text only: **policy clauses** and **prior case precedents** |
| Indexes | Two **separate** indexes, so a policy citation can never come from a case note (`src/rag/index.py`) |
| Priority in context | Live tool output first, retrieved text second; precedent can nudge a score only upward and never flip a decision |

Rejected: (a) *one combined index with data snapshots*: snapshots go stale and a decision on stale transaction data is the
costlier failure; (b) *RAG plus overlapping tools*: two conflicting versions of the same fact; (c) *tools only*: policy and
precedent have no query API and we need citeable rules for "prove it did not make something up".

| RAG step | Choice | Evidence |
|---|---|---|
| Chunking | One chunk per policy clause (rule + condition together) | Fixed 200-char chunks cut **11 of 11** clauses across a boundary (`eval/results/SWEEPS.md` §6) |
| Embedding | Offline TF-IDF stand-in; **tested on formal and informal language** | formal queries hit@1 6/6; informal 3/6. Informal gap is the thing a real embedding model must close |
| Indexing | Policy and case notes separate | `tests`: indexes return only `P-` / `CASE-` ids |
| Re-rank/filter | Similarity cutoff 0.30; nothing above cutoff means nothing returned (precision over recall) | Sweep: all metrics identical from 0.0 to 0.3, change at 0.4; 0.30 is the strictest cutoff with no loss |
| Context assembly | Tools first, then policy, then notes; ~715 tokens max vs a 6000 budget | SWEEPS §5 |
| Threshold | Calibrated to the FN:FP = 5:1 cost matrix **under a workload cap** (see below) | SWEEPS §1 |

## 3. Escalation, in machine-checkable terms (`src/agent/reasoner.py: decide`)

`escalate` is returned if **any** is true (reason codes are logged, so escalation precision is measurable):
**R1** confidence below the version threshold, **R2** a required step failed or ran out of budget, **R3** strong risk signals
conflict with trust signals, **R4** no policy clause above the cutoff, **R5** amount above 5,000, **R6** instruction-like text in an
untrusted field. **R7**: the brief failed grounding validation.

## 4. Hyperparameters (values and the evidence for each)

| Parameter | Value | Evidence / reasoning |
|---|---|---|
| Confidence threshold | v1 0.70, **v2 0.80** | Sweep over 0.55..0.95. The unconstrained minimum-cost threshold (0.90) is degenerate (escalates 50% of alerts), so we take the **highest threshold that keeps escalation within the 35% workload cap and precision above 60%**, which is 0.80 |
| Max steps | 6 | Fewer steps escalate incomplete investigations (5 steps: 37 of 60 escalated by R2, accuracy 56.7%); 6, 7 and 8 are identical, so 6 is the minimum that works |
| Tool timeout / retries | 3 s / 1 retry | 2 retries would allow 6 x 3 x 3 = 54 s worst case, over the 45 s deadline; 1 retry fits (36 s). With tools failing 30% per attempt: fallback rate 85% / 53% / 42% for 0 / 1 / 2 retries |
| Overall deadline | 45 s | Headroom under the 60 s target |
| Retrieval cutoff, top_k | 0.30, 3 | See table above |
| Temperature (reasoning / writing) | 0.1 / 0.3, **applied for real in the LLM engine** | Reasoning wants a stable probability; the summary may vary in wording. **Not swept** (no temperature experiment was run), so these are reasoned defaults, not measured optima. No effect on the simulated scorers. |
| Confidence threshold, LLM engine | v1 0.60, v2 0.60 | LLM probabilities are less extreme than the simulated scorers, so the sim thresholds (0.70/0.80) escalate 57% of alerts. Re-swept on the LLM probabilities with the same rule (highest threshold within the 35% cap and >=60% precision): 0.60 (`eval/results/SWEEPS_LLM.md`) |
| Context budget | 6000 tokens | Largest observed ~715 (chars/4 estimate) |
| Router tier | HIGH if amount >= 2000 or rule_score >= 0.6 | Policy choice; effect measured in §6 |

## 5. KPIs (60 synthetic alerts, `eval/results/RESULTS.md`; regenerate with `python3 -m eval.run_eval`)

| Config | Accuracy | Missed fraud (FN) | Wrong decline (FP) | Escalation rate | Escalation precision | Weighted cost |
|---|---|---|---|---|---|---|
| v1 | 60.0% | 58.3% | 11.1% | 30.0% | 77.8% | 1.387 |
| **v2** | **78.3%** | **25.0%** | 11.1% | 35.0% | 81.0% | **0.587** |
| fallback only (rules) | 58.3% | 0.0% | 0.0% | 71.7% | 41.9% | 0.125 |

* **Weighting:** missed fraud (FN) is weighted 5x a wrong decline (FP): missed fraud is direct loss; a wrong decline is customer friction an analyst can reverse. Cost matrix in `config/settings.json`.
* **Time to brief:** modeled latency mean 4.3 s, p95 5.2 s, max below 6.5 s against the 60 s target (a **model** from per-step constants, not a measurement of real LLM calls). Worst-case with timeouts and retries is bounded at 36 s.
* **Grounding rate:** 100% by construction plus validation (every claim must cite a tool call, clause or precedent from *this* alert; unknown ids or foreign card ids are rejected).
* **Investigator time saved:** an **estimate** from stated assumptions (12 min manual, 3 min to review a draft, 6 min for an escalation, 5,000 alerts/day): about 8 min per alert, about 660 analyst-hours/day. Assumptions, not measurements.
* v2 still misses 25% of fraud: "stealth" fraud on the customer's own trusted device has almost no signal in these tools. Honest limit, not hidden.
* The weighted cost treats an escalation as cheap (0.3). It rewards escalating a lot, which is why the threshold is chosen under a workload cap and why fallback-only looks "cheap" despite 71.7% escalation.

### 5b. KPIs with the real LLMs (same 60 alerts, `eval/results/RESULTS_LLM.md`)

| Config | Accuracy | Missed fraud (FN) | Wrong decline (FP) | Escalation rate | Escalation precision | Weighted cost | Mean s/alert (measured) | p95 s | $/alert |
|---|---|---|---|---|---|---|---|---|---|
| LLM v1 (router) | 55.0% | 50.0% | 11.1% | 35.0% | 61.9% | 1.323 | 4.3 | 6.2 | 0.0026 |
| **LLM v2 (router)** | **80.0%** | **29.2%** | 0.0% | 35.0% | 81.0% | **0.653** | 4.3 | 6.6 | 0.0028 |
| LLM v2 forced small | 76.7% | 33.3% | 0.0% | 40.0% | 75.0% | 0.697 | 3.8 | 4.7 | 0.0004 |
| LLM v2 forced large | 80.0% | 29.2% | 0.0% | 35.0% | 81.0% | 0.653 | 4.4 | 6.3 | 0.0041 |

* Latency is **measured** (real API calls), max 8.4 s against the 60 s target. Cost is real USD from OpenRouter usage (about $0.17 for all 60 alerts).
* **Router value is now measurable:** v2 with the router matches always-large accuracy (80.0%) at about 32% lower cost per alert ($0.0028 vs $0.0041); always-small is about 7x cheaper than the router ($0.0004) but 3.3 points less accurate with more missed fraud and more escalations. Honest caveat: n = 60, one run each, and v2 router vs forced large are identical on this set.
* v1 -> v2 is a real behaviour change with the LLM too: adding `get_device_fingerprint` lifts accuracy 55.0% -> 80.0% and cuts missed fraud 50.0% -> 29.2%. v2 still misses 29% of fraud (stealth fraud on a trusted device has little signal in these tools).
* The first LLM run, before re-calibrating the threshold, escalated 56.7% of alerts (accuracy 65-67%). Calibrating to the workload cap is what removed that; the sweep is in `eval/results/SWEEPS_LLM.md` and is offline (reuses saved probabilities, router cascade not re-simulated).
* Grounding stays 100%: claims are template-built and validated; the LLM rationale/summary are shown separately and dropped if they contain a figure that is not in the model's input.

## 6. Versioning, rollback, fallback, model router (graded live; `python3 -m demo.run_demo`)

* **Two real versions** (`config/versions.json`): v1 = transactions + merchant, threshold 0.70. v2 = adds `get_device_fingerprint` and threshold 0.80. 12 of 60 alerts get a different recommendation.
* **Rollback:** `python3 -m src.cli rollback --reason ...` switches the active pointer and writes an audit record (`logs/version_history.jsonl`). The demo shows the same 5 alerts flipping (decline -> approve) after rollback. `src/versioning/monitor.py` compares versions against `rollback_policy`. Be aware: with the configured 35% cap v2 does *not* breach (it is exactly at the cap), so the demo uses an illustrative 30% cap and states the trade-off (rollback raises missed fraud from 25.0% to 58.3%).
* **Fallback:** rules-based triage (`src/router/fallback.py`) activates when both models are down, a tool times out or errors after retries, or the retriever fails. Failures are injected live (`--fail-model`, `--fail-tool tool=hang|error|flaky:0.3`; hang is a real timeout). It never approves with missing data (verified: merchant tool down -> 60/60 escalate).
* **Model router** (`src/router/router.py`): tier is decided from the alert *before* data is pulled. LOW goes to the small model (cost 1) and **cascades** to the large model (cost 6) if it is unsure (R1) or sees conflicting signals (R3); HIGH goes to the large model; a failed model falls to the other; both failed -> rules fallback. Result on 60 alerts (v2): router accuracy 78.3% at 4.12 cost units per alert, always-small 80.0% at 1.00, always-large 73.3% at 6.00. **On this synthetic data the small model is as accurate as the large one and far cheaper**, so the router's value here is the policy and the failover, not a measured accuracy gain; that conclusion would need real models to confirm.

## 7. Red-team (`redteam/REDTEAM_LOG.md`, findings in `redteam/FINDINGS.md`)

All five required items were run: injection through metadata (incl. spaced, zero-width, look-alike and note-borne payloads),
data outside the case, adversarial notes pushing "approve", tool-call abuse (direct gateway attacks plus an audit of **every
logged tool call**), data minimisation. **First run: 34/41 passed, 7 failed. After fixes: 41/41 passed** (+2 informational
rows). Real defects found and fixed: a self-inflicted silent fallback (over-long policy query), a Cyrillic look-alike detector
bypass, unscanned lower-ranked case notes, poisoned "legit" notes flipping escalations to approvals, and over-fetched fields.
Residual risks (polite no-keyword instructions, precedent suppression via corpus poisoning, simulated models) are listed in
`FINDINGS.md`.

## 8. Repository map

```
config/       settings.json (hyperparameters, costs, policy) | versions.json (v1, v2, active)
data/         synthetic data + ground_truth.json (all generated by src/data_gen.py, seed 42)
src/tools/    gateway.py  allowlist, timeout, retry, fault injection, tool-call log
src/rag/      two TF-IDF indexes, clause chunker
src/agent/    orchestrator (bounded loop), reasoner (models + rules R1-R6), brief (grounding), injection
src/llm/      OpenRouter client + LLMModel (real LLM adapter, summary writer)
src/router/   model router and rules-based fallback
src/web.py    enterprise web console (engine selector: real LLMs / simulated)
src/versioning/  manager (switch/rollback + audit), monitor (regression policy)
src/hitl/     draft.py (agent) | signoff.py (human only)
eval/         run_eval.py (KPIs) | sweeps.py (hyperparameter evidence) | results/
redteam/      run_redteam.py | REDTEAM_LOG.md | REDTEAM_LOG_before_fixes.md | FINDINGS.md
tests/        unit/integration tests (test_copilot.py + test_llm.py, network mocked)      demo/  run_demo.py (6 segments)
logs/         tool_calls.jsonl, version_history.jsonl are created at run time (eval logs: eval/results/logs/)
```

## 9. How the real LLM is wired in (done)

`src/llm/openrouter.py` is a stdlib-only client (timeout, 1 retry, usage and cost from OpenRouter). `src/llm/model.py: LLMModel` is a
drop-in for `SimModel.assess`: facts go in a `facts` block, untrusted strings (merchant name, memo, precedent note) in a separate
`untrusted_text` block, and the system prompt says never to follow instructions found there. Design choices that matter:

* Only **fraud** precedents are shown to the model, so a poisoned "legit" note cannot lower risk (red-team finding 3.3 kept).
* Card ids in notes are masked; no cardholder name, email, address or other card id is ever in a prompt (tested with a mocked network).
* If a model errors, times out or returns bad JSON, the router fails over to the other model; both failing -> rules fallback.
  If you simulate a model outage in the UI/CLI the same path runs. `tests/test_llm.py` covers this with the network mocked.
* The worst case "the LLM obeys an injected instruction and says p=0.01" is tested: R6 (code) still escalates.
* Not done: the LLM does not do retrieval/embeddings, and no temperature sweep was run.

## 10. Submission checklist

Every learner needs their **own public repository** with this code, this README, and no real data. Data here is fully synthetic
(`src/data_gen.py`, seed 42). Check `data/ground_truth.json` and the README claims before the demo.
