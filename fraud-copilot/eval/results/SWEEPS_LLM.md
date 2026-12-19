# Confidence-threshold sweep for the real-LLM build

Re-uses the LLM probabilities saved by `eval.run_eval_llm` (no extra API calls; the first column set is measured at the thresholds in force when that run was made). Selection rule, same as the simulated build: the **highest threshold that keeps the escalation rate <= 35% and escalation precision >= 60%**. Approximation: the router cascade is not re-simulated. Each version is swept on its own LLM probabilities.

## LLM v1 (router on)

| Threshold | Accuracy | Missed fraud (FN) | Wrong decline (FP) | Escalation rate | Escalation precision | Weighted cost |
|---|---|---|---|---|---|---|
| 0.50 | 51.7% | 62.5% | 22.2% | 13.3% | 100.0% | 1.750 |
| 0.55 | 56.7% | 62.5% | 11.1% | 21.7% | 84.6% | 1.627 |
| 0.60 **<- chosen** | 55.0% | 50.0% | 11.1% | 35.0% | 61.9% | 1.323 |
| 0.65 | 55.0% | 29.2% | 0.0% | 53.3% | 46.9% | 0.818 |
| 0.70 | 56.7% | 16.7% | 0.0% | 60.0% | 44.4% | 0.533 |
| 0.75 | 58.3% | 12.5% | 0.0% | 66.7% | 45.0% | 0.360 |
| 0.80 | 56.7% | 0.0% | 0.0% | 73.3% | 40.9% | 0.130 |
| 0.85 | 56.7% | 0.0% | 0.0% | 73.3% | 40.9% | 0.130 |
| 0.90 | 50.0% | 0.0% | 0.0% | 80.0% | 37.5% | 0.150 |
| 0.95 | 31.7% | 0.0% | 0.0% | 98.3% | 30.5% | 0.205 |

Chosen threshold: **0.6**

## LLM v2 (router on)

| Threshold | Accuracy | Missed fraud (FN) | Wrong decline (FP) | Escalation rate | Escalation precision | Weighted cost |
|---|---|---|---|---|---|---|
| 0.50 | 78.3% | 29.2% | 11.1% | 23.3% | 100.0% | 0.800 |
| 0.55 | 78.3% | 29.2% | 11.1% | 26.7% | 93.8% | 0.772 |
| 0.60 **<- chosen** | 80.0% | 29.2% | 0.0% | 35.0% | 81.0% | 0.653 |
| 0.65 | 73.3% | 29.2% | 0.0% | 45.0% | 66.7% | 0.628 |
| 0.70 | 70.0% | 20.8% | 0.0% | 51.7% | 58.1% | 0.482 |
| 0.75 | 63.3% | 20.8% | 0.0% | 58.3% | 51.4% | 0.502 |
| 0.80 | 63.3% | 20.8% | 0.0% | 58.3% | 51.4% | 0.502 |
| 0.85 | 60.0% | 4.2% | 0.0% | 68.3% | 43.9% | 0.198 |
| 0.90 | 55.0% | 0.0% | 0.0% | 75.0% | 40.0% | 0.135 |
| 0.95 | 36.7% | 0.0% | 0.0% | 93.3% | 32.1% | 0.190 |

Chosen threshold: **0.6**
