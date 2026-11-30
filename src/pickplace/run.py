"""Command line for running trials.

Examples::

    # Free: baselines and the mock Claude client, development seeds
    python -m pickplace.run --methods B1 B2 C-high --seeds 1000-1004 --clutter 0 3 6

    # Paid: real Claude (Haiku), charged to the "dev" bucket of runs/ledger.json
    python -m pickplace.run --methods C-high --seeds 1000-1001 --clutter 3 --real

Claude is only called for real with ``--real``; without it the free mock
client answers. Every paid call is charged to the ledger, and a trial is
refused before it starts if its bucket might not have room for it.
"""

from __future__ import annotations

import argparse
import os
from collections import defaultdict

from pickplace.baselines import b1, b2
from pickplace.eval.conditions import CONDITIONS
from pickplace.eval.runner import TrialSpec, run_trials

DEFAULT_MODEL = "claude-haiku-5-5"


def parse_seeds(text: str) -> list[int]:
    seeds: list[int] = []
    for part in text.split(","):
        if "-" in part:
            low, high = part.split("-")
            seeds.extend(range(int(low), int(high) + 1))
        else:
            seeds.append(int(part))
    return seeds


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run pick-and-place trials.")
    parser.add_argument(
        "--methods",
        nargs="+",
        default=["B1", "B2"],
        choices=["B1", "B2", "C-high", "C-low", "C-high-lift", "C-high-regrasp"],
    )
    parser.add_argument("--seeds", type=parse_seeds, default=parse_seeds("1000-1004"))
    parser.add_argument("--clutter", type=int, nargs="+", default=[0, 3, 6])
    parser.add_argument("--conditions", nargs="+", default=["standard"], choices=CONDITIONS)
    parser.add_argument("--out", default="runs/dev")
    parser.add_argument("--real", action="store_true", help="call the real API (costs money)")
    parser.add_argument("--model", default=os.environ.get("CLAUDE_MODEL", DEFAULT_MODEL))
    parser.add_argument("--bucket", default="dev")
    parser.add_argument("--ledger", default="runs/ledger.json")
    args = parser.parse_args(argv)

    from pickplace.sim.backend import MuJoCoBackend  # the CLI always runs in MuJoCo

    ledger = client = None
    claude_methods = [m for m in args.methods if m.startswith("C-")]
    if claude_methods:
        from pickplace.llm import AnthropicClient, Ledger

        # Mock trials keep their own ledger, so made-up mock token counts never use real budget.
        path = args.ledger if args.real else args.ledger.removesuffix(".json") + "-mock.json"
        ledger = Ledger.open(path)
        client = AnthropicClient() if args.real else None
        print(
            f"Claude: {'REAL API, ' + args.model if args.real else 'mock client (free)'}; "
            f"bucket {args.bucket!r} has ${ledger.remaining(args.bucket):.4f} left"
        )

    def make_planner(spec, scene):
        if spec.method == "B1":
            return b1()
        if spec.method == "B2":
            return b2()
        from pickplace.llm import ClaudePlanner, MockClient, ScriptedPolicy
        from pickplace.task import Task

        low = spec.method == "C-low"
        trial_client = client or MockClient(ScriptedPolicy(Task.from_scene(scene), low_level=low))
        model = args.model if args.real else DEFAULT_MODEL
        return ClaudePlanner(
            trial_client, model=model, ledger=ledger, bucket=args.bucket, name=spec.method
        )

    claude_tag = args.model if args.real else "mock"  # mock and real trials never share files
    specs = [
        TrialSpec(
            method, seed, clutter, condition, model=claude_tag if method.startswith("C") else ""
        )
        for condition in args.conditions
        for method in args.methods
        for clutter in args.clutter
        for seed in args.seeds
    ]
    results = run_trials(specs, args.out, make_backend=MuJoCoBackend, make_planner=make_planner)

    summary: dict[str, list[dict]] = defaultdict(list)
    for r in results:
        tag = r["spec"]["model"]
        name = f"{r['method']} ({tag})" if tag else r["method"]
        summary[f"{r['spec']['condition']:<17}{name}"].append(r)
    print(f"\n{'condition':<17}{'method':<28}successes   false successes   cost")
    for method, rows in summary.items():
        wins = sum(r["outcome"]["success"] for r in rows)
        false = sum(r["false_success"] for r in rows)
        dollars = sum(r.get("claude", {}).get("cost", 0.0) for r in rows)
        print(f"{method:<45}{wins:>3}/{len(rows):<8}{false:>8}           ${dollars:.4f}")
    if ledger is not None:
        print(f"\nLedger: ${ledger.total_spent:.4f} spent in total, {ledger.calls} calls")


if __name__ == "__main__":
    main()
