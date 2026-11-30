"""The experiment plan: trial counts, shared seeds, and the freeze guard."""

from pickplace.experiments import FAULTS, HAIKU, SONNET, count, experiment_specs


def test_trial_counts_match_the_plan():
    assert count(HAIKU) == {"E1": 300, "E2": 150, "E3": 150, "E4": 150, "E5": 90}
    assert sum(count(SONNET).values()) == 150


def test_every_experiment_uses_only_reserved_seeds_and_unique_ids():
    for name in ("E1", "E2", "E3", "E4", "E5"):
        for model in (HAIKU, SONNET):
            specs = experiment_specs(name, model)
            assert all(s.seed < 1000 for s in specs)
            assert len({s.trial_id for s in specs}) == len(specs)


def test_sonnet_seeds_are_a_subset_of_haiku_seeds():
    for name in ("E1", "E2", "E3"):
        haiku = {(s.seed, s.clutter, s.condition) for s in experiment_specs(name, HAIKU) if s.model}
        sonnet = {(s.seed, s.clutter, s.condition) for s in experiment_specs(name, SONNET)}
        assert sonnet <= haiku


def test_baselines_run_once_with_haiku_and_face_every_fault():
    e2 = experiment_specs("E2", HAIKU)
    assert {s.condition for s in e2 if s.method == "B1"} == set(FAULTS)
    assert not [s for s in experiment_specs("E2", SONNET) if not s.model]
