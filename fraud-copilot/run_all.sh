#!/usr/bin/env bash
# Reproduce everything from a clean checkout. Needs only Python 3.10+ (standard library, no installs).
set -euo pipefail
cd "$(dirname "$0")"
python3 -m src.data_gen          # 1. regenerate the synthetic data (seeded)
python3 -m unittest discover -s tests            # 2. unit tests
python3 -m eval.run_eval > /dev/null             # 3. KPIs  -> eval/results/RESULTS.md
python3 -m eval.sweeps  > /dev/null              # 4. hyperparameter evidence -> eval/results/SWEEPS.md
python3 -m redteam.run_redteam > /dev/null       # 5. red-team log -> redteam/REDTEAM_LOG.md
echo "done. Now run the live demo:  python3 -m demo.run_demo"
