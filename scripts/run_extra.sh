#!/usr/bin/env bash
# Runs the exploratory experiments (pre-registration amendments 1, 3 and 4):
# E6 and E7 on Haiku, E2X on Sonnet, then E7F and E8 on Haiku.
# Run after scripts/run_all.sh. Safe to stop and start again.
set -euo pipefail

python -m pickplace.run_experiment E6 --model claude-haiku-5-5
python -m pickplace.run_experiment E7 --model claude-haiku-5-5
python -m pickplace.run_experiment E2X --model claude-sonnet-5-5
python -m pickplace.run_experiment E7F --model claude-haiku-5-5
python -m pickplace.run_experiment E8 --model claude-haiku-5-5
python -m pickplace.analysis runs/experiments > runs/experiments/summary.md
echo
echo "Exploratory experiments finished. Summary written to runs/experiments/summary.md"
