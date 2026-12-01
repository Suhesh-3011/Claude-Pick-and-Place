"""The experiment plan as code: which trials make up each experiment.

E1 to E5 are pre-registered (docs/preregistration.md, frozen Nov 30). E2X, E6
and E7 are exploratory, added by amendment 1 on Nov 30, and are reported
separately from the pre-registered results.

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
    # ----- exploratory (amendment 1) -----
    # E2X: Sonnet on the rest of E2's scenes (seeds 20-49), so Sonnet covers all of E2.
    # Baselines and Haiku already ran on these scenes in E2.
    "E2X": (FAULTS, "C-high", (), (3,), (), range(20, 50), 1),
    # E7: C-high with one added motion rule, on E1's clutter 3 and 6 scenes.
    "E7": (("standard",), "C-high-lift", (), (3, 6), range(100), (), 1),
    # E7F (amendment 3, revised before any E7F trial ran): rules aimed at the E2 failure
    # (reopen and lift after an empty grasp; lift first after grasping) on E2's fault scenes.
    "E7F": (FAULTS, "C-high-regrasp", (), (3,), range(50), (), 1),
    # E8 (amendment 4, registered before any E8 trial ran): the E7F rule on 50 new
    # scenes (seeds 500-549, never used before) for the two faults where Haiku failed,
    # with plain C-high and the baselines on the same scenes for comparison.
    "E8": (
        ("fault_moved", "fault_wrong_pose"),
        ("C-high", "C-high-regrasp"),
        ("B1", "B2"),
        (3,),
        range(500, 550),
        (),
        1,
    ),
}
PREREGISTERED = ("E1", "E2", "E3", "E4", "E5")
EXPLORATORY = ("E2X", "E6", "E7", "E7F", "E8")
NEW_SCENE_SEEDS = range(500, 550)  # E8
LANGUAGE_PER_CLUTTER = 75
LANGUAGE_FIRST_SEED = 200

BUCKET = {HAIKU: "haiku", SONNET: "sonnet"}


def language_seeds(clutter: int) -> list[int]:
    """E6: the first seeds from 200 whose scene has an unambiguous description."""
    from pickplace.language import describe_target
    from pickplace.scene import generate_scene

    seeds, seed = [], LANGUAGE_FIRST_SEED
    while len(seeds) < LANGUAGE_PER_CLUTTER:
        if describe_target(generate_scene(seed, clutter)):
            seeds.append(seed)
        seed += 1
    return seeds


def experiment_specs(experiment: str, model: str) -> list[TrialSpec]:
    """Every trial of one experiment for one model, baselines included (they are free)."""
    if model not in BUCKET:
        raise ValueError(f"no experiments planned for {model!r}")
    if experiment == "E6":
        # Exploratory: the target described in words, clutter 3 and 6, Haiku only. No
        # baselines: the scripted pipeline has no way to read a description.
        if model != HAIKU:
            return []
        return [
            TrialSpec("C-high", seed, clutter, "language", 0, model)
            for clutter in (3, 6)
            for seed in language_seeds(clutter)
        ]
    conditions, claude, baselines, clutters, haiku_seeds, sonnet_seeds, repeats = PLAN[experiment]
    methods = (claude,) if isinstance(claude, str) else claude
    seeds = haiku_seeds if model == HAIKU else sonnet_seeds
    reps = [0] if repeats == 1 else list(range(1, repeats + 1))
    specs = []
    for condition in conditions:
        for clutter in clutters:
            for seed in seeds:
                if model == HAIKU:  # baselines once, with the main run
                    specs += [TrialSpec(b, seed, clutter, condition) for b in baselines]
                specs += [
                    TrialSpec(method, seed, clutter, condition, r, model)
                    for method in methods
                    for r in reps
                ]
    return specs


def count(model: str, experiments: tuple[str, ...] = PREREGISTERED) -> dict[str, int]:
    """Number of Claude trials per experiment for ``model``."""
    return {
        name: sum(s.model == model for s in experiment_specs(name, model)) for name in experiments
    }
