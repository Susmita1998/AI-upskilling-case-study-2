# Evaluation results: real LLMs via OpenRouter

Small model: `anthropic/claude-haiku-5.5`  |  Large model: `anthropic/claude-sonnet-5.5`. Temperatures: reasoning 0.1, brief-writing 0.3. Same 60 synthetic alerts and ground truth as the simulated run. Latency is **measured** wall clock (not modeled); cost is **real** USD from OpenRouter usage. LLM output is not fully deterministic, so a re-run can differ by a few alerts.

| Config | Accuracy | Missed fraud (FN) | Wrong decline (FP) | Escalation rate | Escalation precision | Weighted cost | Mean s/alert | p95 s | Max s | $/alert | Fallbacks |
|---|---|---|---|---|---|---|---|---|---|---|---|
| LLM v1 (router on) | 55.0% | 50.0% | 11.1% | 35.0% | 61.9% | 1.323 | 4.3 | 6.2 | 7.1 | 0.0026 | 0 |
| LLM v2 (router on) | 80.0% | 29.2% | 0.0% | 35.0% | 81.0% | 0.653 | 4.3 | 6.6 | 8.4 | 0.0028 | 0 |
| LLM v2 forced small | 76.7% | 33.3% | 0.0% | 40.0% | 75.0% | 0.697 | 3.8 | 4.7 | 5.0 | 0.0004 | 0 |
| LLM v2 forced large | 80.0% | 29.2% | 0.0% | 35.0% | 81.0% | 0.653 | 4.4 | 6.3 | 6.7 | 0.0041 | 0 |

Compare with the simulated models in `RESULTS.md`. Weighted cost uses the same FN:FP = 5:1 matrix.
