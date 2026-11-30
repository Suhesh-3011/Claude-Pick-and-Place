"""Run one pre-registered experiment.

    python -m pickplace.run_experiment E1 --model claude-haiku-5-5 --dry-run
    python -m pickplace.run_experiment E1 --model claude-haiku-5-5

Experiments use the reserved seeds below 1000, so this refuses to run until
docs/preregistration.md says ``Status: FROZEN``. Results go to
runs/experiments/, the cost to the model's own ledger bucket. A run that is
stopped can be started again with the same command: finished trials are kept.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from pickplace.experiments import BUCKET, EXPLORATORY, HAIKU, PLAN, experiment_specs

PREREG = Path("docs/preregistration.md")
# Estimated cost per Claude trial, used only for the dry-run printout. Haiku is
# the pilot's measured mean; Sonnet is that token count at Sonnet prices.
ESTIMATE = {HAIKU: 0.0009, "claude-sonnet-5-5": 0.018}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run a pre-registered experiment.")
    parser.add_argument("experiment", choices=sorted({*PLAN, *EXPLORATORY}))
    parser.add_argument("--model", default=HAIKU, choices=sorted(BUCKET))
    parser.add_argument("--out", default="runs/experiments")
    parser.add_argument("--ledger", default="runs/ledger.json")
    parser.add_argument("--dry-run", action="store_true", help="count trials, spend nothing")
    args = parser.parse_args(argv)

    specs = experiment_specs(args.experiment, args.model)
    claude = [s for s in specs if s.model]
    done = sum((Path(args.out) / "results" / f"{s.trial_id}.json").exists() for s in specs)
    print(
        f"{args.experiment} on {args.model}: {len(specs)} trials, {len(claude)} with Claude, "
        f"{done} already done. Estimated Claude cost ${len(claude) * ESTIMATE[args.model]:.2f} "
        f"(estimate), charged to bucket {BUCKET[args.model]!r}."
    )
    if args.dry_run:
        return
    if not specs:
        return
    prereg = PREREG.read_text(encoding="utf-8")
    if "Status: FROZEN" not in prereg:
        raise SystemExit("docs/preregistration.md is not frozen yet; experiments cannot start.")
    if args.experiment in EXPLORATORY and "Amendment 1" not in prereg:
        raise SystemExit("exploratory experiments need amendment 1 in docs/preregistration.md.")

    from pickplace.baselines import b1, b2
    from pickplace.eval.runner import run_trials
    from pickplace.llm import AnthropicClient, ClaudePlanner, Ledger
    from pickplace.sim.backend import MuJoCoBackend

    ledger = Ledger.open(args.ledger)
    bucket = BUCKET[args.model]
    print(f"Bucket {bucket!r} has ${ledger.remaining(bucket):.4f} left.")
    client = AnthropicClient()

    def make_planner(spec, scene):
        if spec.method == "B1":
            return b1()
        if spec.method == "B2":
            return b2()
        return ClaudePlanner(
            client, model=args.model, ledger=ledger, bucket=bucket, name=spec.method
        )

    run_trials(
        specs,
        args.out,
        make_backend=MuJoCoBackend,
        make_planner=make_planner,
        allow_experiment_seeds=True,
    )
    print(f"Done. Ledger: ${ledger.total_spent:.4f} spent in total.")


if __name__ == "__main__":
    main()
