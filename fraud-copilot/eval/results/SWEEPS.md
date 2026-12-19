# Hyperparameter experiments

60 synthetic alerts. Regenerate: `python -m eval.sweeps`.

## 1. Confidence threshold (v2)

Weighted cost uses FN:FP = 5:1 (config/settings.json). Because escalating is cheap in that matrix, the unconstrained minimum is degenerate: it escalates most alerts and defeats the purpose of the copilot. So the threshold is chosen as the highest value that keeps escalation rate <= 35% and escalation precision >= 60% (the analyst-workload cap, also the rollback policy).

| threshold | accuracy | FN (missed fraud) | FP (wrong decline) | escalation rate | escalation precision | weighted cost |
|---|---|---|---|---|---|---|
| 0.55 | 78.3% | 29.2% | 11.1% | 26.7% | 93.8% | 0.722 |
| 0.6 | 78.3% | 29.2% | 11.1% | 26.7% | 93.8% | 0.722 |
| 0.7 | 78.3% | 29.2% | 11.1% | 30.0% | 88.9% | 0.693 |
| 0.75 | 78.3% | 29.2% | 11.1% | 30.0% | 88.9% | 0.693 |
| 0.8 | 78.3% | 25.0% | 11.1% | 35.0% | 81.0% | 0.587 |
| 0.85 | 73.3% | 20.8% | 11.1% | 41.7% | 68.0% | 0.523 |
| 0.9 | 75.0% | 12.5% | 0.0% | 50.0% | 60.0% | 0.310 |
| 0.95 | 66.7% | 12.5% | 0.0% | 58.3% | 51.4% | 0.335 |

Unconstrained lowest weighted cost: 0.9 (0.310) - rejected as degenerate.
**Chosen (highest threshold within the workload cap): 0.8.** Higher thresholds catch more fraud but exceed the escalation cap, so analysts would be flooded; compare the FN and escalation columns.

## 2. Retrieval similarity cutoff (precision over recall)

A higher cutoff drops weak matches; if NO policy clause survives the cutoff the alert is escalated with R4.

| cutoff | accuracy | alerts escalated by R4 | escalation rate | weighted cost |
|---|---|---|---|---|
| 0.0 | 78.3% | 0 | 35.0% | 0.587 |
| 0.05 | 78.3% | 0 | 35.0% | 0.587 |
| 0.1 | 78.3% | 0 | 35.0% | 0.587 |
| 0.15 | 78.3% | 0 | 35.0% | 0.587 |
| 0.2 | 78.3% | 0 | 35.0% | 0.587 |
| 0.3 | 78.3% | 0 | 35.0% | 0.587 |
| 0.4 | 78.3% | 0 | 36.7% | 0.575 |
| 0.5 | 76.7% | 1 | 38.3% | 0.580 |

## 3. Max reasoning/tool steps

Too few steps -> incomplete investigations escalated with R2. v2 needs up to 6 steps.

| max_steps | accuracy | alerts escalated by R2 (incomplete) | max steps used |
|---|---|---|---|
| 3 | 30.0% | 60 | 3 |
| 4 | 30.0% | 60 | 4 |
| 5 | 56.7% | 37 | 5 |
| 6 | 78.3% | 0 | 6 |
| 7 | 78.3% | 0 | 6 |
| 8 | 78.3% | 0 | 6 |

## 4. Tool retries when every tool fails 30% of the time per attempt

More retries -> fewer fallbacks and higher accuracy. (Weighted cost rises with retries only because the rules fallback escalates almost everything, which this cost matrix treats as cheap; do not read lower cost at 0 retries as better.)

| retries | fallback rate | accuracy | weighted cost |
|---|---|---|---|
| 0 | 85.0% | 45.0% | 0.165 |
| 1 | 53.3% | 53.3% | 0.403 |
| 2 | 41.7% | 61.7% | 0.535 |

Why not 2 retries: worst case would be 6 x 3.0 x 3 = 54 s, over the 45 s deadline. One retry is the most that fits.

Timeout/deadline arithmetic (a reasoned bound, not a measurement): worst case = max_steps x timeout x (retries+1) = 6 x 3.0 x 2 = 36 s, which is under the 45 s deadline and the 60 s target. The in-memory synthetic backends answer in microseconds, so p95 tool latency says nothing about real systems.

## 5. Context budget

Largest assembled context across the test alerts: about 715 tokens (chars/4 estimate) vs budget 6000. Margin: 5285 tokens.

## 6. Policy chunking and retrieval by language register

Clause-boundary chunking: 11 chunks, 0 clauses cut. Fixed 200-char chunking: 13 chunks, **11 of 11 clauses cut across a chunk boundary** (a rule can be retrieved without its condition).

| query register | queries | hit@1 | hit@3 |
|---|---|---|---|
| formal | 6 | 6/6 | 6/6 |
| informal | 6 | 3/6 | 4/6 |

Lexical TF-IDF is the offline stand-in for an embedding model. If informal hit rates are clearly below formal ones, that is the gap a real embedding model must close before production use. The agent's own queries are built from controlled phrases, so it is not affected by this gap in the demo.

