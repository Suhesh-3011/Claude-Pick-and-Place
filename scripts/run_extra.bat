@echo off
rem Runs the exploratory experiments of amendment 1: E6 and E7 on Haiku, E2X on Sonnet.
rem Run after scripts\run_all.bat has finished. Safe to stop and start again.
rem Run from the project folder with the environment active (.venv\Scripts\activate).

python -m pickplace.run_experiment E6 --model claude-haiku-5-5
python -m pickplace.run_experiment E7 --model claude-haiku-5-5
python -m pickplace.run_experiment E2X --model claude-sonnet-5-5
python -m pickplace.analysis runs/experiments > runs/experiments/summary.md
echo.
echo Exploratory experiments finished. Summary written to runs\experiments\summary.md
