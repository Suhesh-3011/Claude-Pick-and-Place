#!/usr/bin/env bash
# Runs every pre-registered experiment in order: Haiku E1-E5, then Sonnet E1-E3.
# Safe to stop and start again: finished trials are kept and skipped.
# Run from the project folder with the environment active (source .venv/bin/activate).
set -euo pipefail

for e in E1 E2 E3 E4 E5; do
    python -m pickplace.run_experiment "$e" --model claude-haiku-5-5
done
for e in E1 E2 E3; do
    python -m pickplace.run_experiment "$e" --model claude-sonnet-5-5
done
python -m pickplace.analysis runs/experiments > runs/experiments/summary.md
echo
echo "All experiments finished. Summary written to runs/experiments/summary.md"
