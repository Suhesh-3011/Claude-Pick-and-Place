@echo off
rem Runs every pre-registered experiment in order: Haiku E1-E5, then Sonnet E1-E3.
rem Safe to stop and start again: finished trials are kept and skipped.
rem Run from the project folder with the environment active (.venv\Scripts\activate).

for %%E in (E1 E2 E3 E4 E5) do (
    python -m pickplace.run_experiment %%E --model claude-haiku-5-5
)
for %%E in (E1 E2 E3) do (
    python -m pickplace.run_experiment %%E --model claude-sonnet-5-5
)
python -m pickplace.analysis runs/experiments > runs/experiments/summary.md
echo.
echo All experiments finished. Summary written to runs\experiments\summary.md
