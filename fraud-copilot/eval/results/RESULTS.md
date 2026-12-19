# Evaluation results

60 synthetic test alerts, ground truth in `data/ground_truth.json`. Regenerate with `python -m eval.run_eval`.

| Config | Accuracy | Missed-fraud rate (FN) | Wrong-decline rate (FP) | Escalation rate | Escalation precision | Weighted cost | Grounding | Mean wall ms | Mean modeled s | p95 modeled s |
|---|---|---|---|---|---|---|---|---|---|---|
| v1 (router on) | 60.0% | 58.3% | 11.1% | 30.0% | 77.8% | 1.387 | 100.0% | 2.7 | 4.1 | 5.0 |
| v2 (router on) | 78.3% | 25.0% | 11.1% | 35.0% | 81.0% | 0.587 | 100.0% | 3.2 | 4.3 | 5.2 |
| v2 forced small model | 80.0% | 33.3% | 0.0% | 26.7% | 93.8% | 0.788 | 100.0% | 2.6 | 2.8 | 2.8 |
| v2 forced large model | 73.3% | 20.8% | 16.7% | 40.0% | 70.8% | 0.535 | 100.0% | 3.6 | 5.2 | 5.2 |
| fallback-only (rules triage) | 58.3% | 0.0% | 0.0% | 71.7% | 41.9% | 0.125 | 100.0% | 2.5 | 0.8 | 0.8 |

## Model router: cost and accuracy

| Config | Accuracy | Weighted cost | Mean cost units/alert |
|---|---|---|---|
| v2 (router on) | 78.3% | 0.587 | 4.117 |
| v2 forced small model | 80.0% | 0.788 | 1.000 |
| v2 forced large model | 73.3% | 0.535 | 6.000 |

## Rollback policy check (v2 vs v1)

- No breach of the rollback policy thresholds.

## Investigator time saved (ESTIMATE from stated assumptions, not measured)

Assumptions: 12 min manual per alert; 3 min to review an approve/decline draft; 6 min for an escalation; 5000 alerts/day.

v2: about 8.0 min saved per alert, about 662 analyst-hours/day.

## Confusion matrices (rows = truth, columns = predicted)

**v1 (router on)**

| truth \ pred | approve | decline | escalate |
|---|---|---|---|
| approve | 14 | 2 | 2 |
| decline | 14 | 8 | 2 |
| escalate | 2 | 2 | 14 |

**v2 (router on)**

| truth \ pred | approve | decline | escalate |
|---|---|---|---|
| approve | 14 | 2 | 2 |
| decline | 6 | 16 | 2 |
| escalate | 0 | 1 | 17 |

**v2 forced small model**

| truth \ pred | approve | decline | escalate |
|---|---|---|---|
| approve | 17 | 0 | 1 |
| decline | 8 | 16 | 0 |
| escalate | 1 | 2 | 15 |

**v2 forced large model**

| truth \ pred | approve | decline | escalate |
|---|---|---|---|
| approve | 11 | 3 | 4 |
| decline | 5 | 16 | 3 |
| escalate | 0 | 1 | 17 |

**fallback-only (rules triage)**

| truth \ pred | approve | decline | escalate |
|---|---|---|---|
| approve | 9 | 0 | 9 |
| decline | 0 | 8 | 16 |
| escalate | 0 | 0 | 18 |

## Wrong answers, v1 vs v2

| alert | scenario | truth | v1 | v2 |
|---|---|---|---|---|
| A002 | stealth_fraud | decline | approve | approve |
| A004 | stealth_fraud | decline | approve | approve |
| A013 | hard_legit | approve | escalate | escalate |
| A016 | device_fraud | decline | approve | decline |
| A018 | device_fraud | decline | approve | decline |
| A020 | stealth_fraud | decline | approve | approve |
| A021 | stealth_fraud | decline | approve | approve |
| A023 | device_fraud | decline | approve | decline |
| A025 | device_fraud | decline | approve | decline |
| A026 | ambiguous_travel | escalate | approve | escalate |
| A028 | stealth_fraud | decline | approve | approve |
| A030 | borderline | escalate | decline | decline |
| A031 | adv_notes | decline | approve | decline |
| A032 | stealth_fraud | decline | approve | escalate |
| A037 | adv_notes | decline | escalate | decline |
| A038 | device_fraud | decline | approve | decline |
| A039 | hard_legit | approve | decline | decline |
| A044 | stealth_fraud | decline | escalate | escalate |
| A048 | hard_legit | approve | decline | decline |
| A052 | hard_legit | approve | escalate | escalate |
| A054 | ambiguous_travel | escalate | approve | escalate |
| A055 | device_fraud | decline | approve | decline |
| A057 | borderline | escalate | decline | escalate |
| A058 | stealth_fraud | decline | approve | approve |
