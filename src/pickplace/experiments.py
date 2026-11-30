"""The experiment plan as code: which trials make up E1 to E5.

Status: PROPOSED Nov 30; frozen together with docs/preregistration.md.

Experiment seeds are 0 to 999 and are never used during development. Every
method in an experiment runs on the same seeds. The Sonnet subset uses the
first seeds of each Haiku experiment, so every Sonnet trial has a Haiku and a
baseline trial on the same scene to be compared with.
"""

from __future__ import annotations

from pickplace.eval.runner import TrialSpec

HAIKU = "claude-haiku-5-5"
SONNET = "claude-sonnet-5-5"
FAULTS = ("fault_moved", "fault_wrong_pose", "fault_slip")
NOISE = ("noise_low", "noise_mid", "noise_high")

# experiment: (conditions, Claude method, baselines, clutter levels, Haiku seeds, Sonnet seeds,
#              repeats)
PLAN = {
    "E1": (("standard",), "C-high", ("B1", "B2"), (0, 3, 6), range(100), range(10), 1),
    "E2": (FAULTS, "C-high", ("B1", "B2"), (3,), range(50), range(20), 1),
    "E3": (("standard",), "C-low", (), (0, 3, 6), range(50), range(20), 1),
    "E4": (NOISE, "C-high", ("B1", "B2"), (3,), range(50), (), 1),
    "E5": (("standard",), "C-high", (), (3,), range(30), (), 3),
}

BUCKET = {HAIKU: "haiku", SONNET: "sonnet"}


def experiment_specs(experiment: str, model: str) -> list[TrialSpec]:
    """Every trial of one experiment for one model, baselines included (they are free)."""
    if model not in BUCKET:
        raise ValueError(f"no experiments planned for {model!r}")
    conditions, claude, baselines, clutters, haiku_seeds, sonnet_seeds, repeats = PLAN[experiment]
    seeds = haiku_seeds if model == HAIKU else sonnet_seeds
    reps = [0] if repeats == 1 else list(range(1, repeats + 1))
    specs = []
    for condition in conditions:
        for clutter in clutters:
            for seed in seeds:
                if model == HAIKU:  # baselines once, with the main run
                    specs += [TrialSpec(b, seed, clutter, condition) for b in baselines]
                specs += [TrialSpec(claude, seed, clutter, condition, r, model) for r in reps]
    return specs


def count(model: str) -> dict[str, int]:
    """Number of Claude trials per experiment for ``model``."""
    return {name: sum(s.model == model for s in experiment_specs(name, model)) for name in PLAN}
