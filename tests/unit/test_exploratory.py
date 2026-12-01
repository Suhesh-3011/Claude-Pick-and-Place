"""Amendment 1: described targets (E6), the lift rule (E7) and the Sonnet extension (E2X)."""

import json

import pytest

from pickplace.eval import run_trial
from pickplace.experiments import EXPLORATORY, HAIKU, SONNET, count, experiment_specs
from pickplace.hal.fake import FakeBackend
from pickplace.language import MARGIN, describe_target, descriptions
from pickplace.llm import ClaudePlanner, Ledger, MockClient, ScriptedPolicy, execute
from pickplace.llm.ledger import DEFAULT_BUCKETS, TOTAL_CAP
from pickplace.scene import generate_scene
from pickplace.skills import Actions
from pickplace.task import Task


def test_descriptions_pick_out_only_the_target():
    checked = 0
    for seed in range(200, 260):
        scene = generate_scene(seed, 6)
        target = scene.object(scene.target)
        for text in descriptions(scene):
            assert target.color not in text  # never by colour
            checked += 1
    assert checked > 50


def test_closest_description_has_a_margin():
    for seed in range(200, 300):
        scene = generate_scene(seed, 3)
        if describe_target(scene) == "the object closest to the robot":
            dist = {o.name: (o.x**2 + o.y**2) ** 0.5 for o in scene.objects}
            others = [d for n, d in dist.items() if n != scene.target]
            assert min(others) - dist[scene.target] >= MARGIN
            return
    pytest.fail("no scene with that description in seeds 200-299")


def test_exploratory_trial_counts():
    assert count(HAIKU, EXPLORATORY) == {"E2X": 0, "E6": 150, "E7": 200, "E7F": 150, "E8": 200}
    assert count(SONNET, EXPLORATORY) == {"E2X": 90, "E6": 0, "E7": 0, "E7F": 0, "E8": 0}
    e2x = {(s.seed, s.condition) for s in experiment_specs("E2X", SONNET)}
    e2 = {(s.seed, s.condition) for s in experiment_specs("E2", SONNET)}
    assert not e2x & e2  # E2X adds new scenes only
    assert all(s.seed >= 200 for s in experiment_specs("E6", HAIKU))


def test_buckets_still_sum_to_the_cap():
    assert sum(DEFAULT_BUCKETS.values()) == pytest.approx(TOTAL_CAP)


def test_described_task_hides_the_name_and_verify_reports_the_zone(tmp_path):
    scene = generate_scene(1003, 3)
    text = describe_target(scene)
    task = Task.from_scene(scene, description=text)
    client = MockClient(ScriptedPolicy(task))
    planner = ClaudePlanner(
        client, model=HAIKU, ledger=Ledger.open(tmp_path / "l.json"), bucket="dev"
    )
    result = run_trial(FakeBackend(scene), scene, planner, description=text)
    first = client.requests[0]["messages"][0]["content"][0]["text"]
    assert text in first and scene.target not in first
    assert result.outcome.success
    backend = FakeBackend(scene)
    actions = Actions(backend, backend, task)
    report = json.loads(execute(actions, "verify", {}).content)
    assert set(report) == {"objects_in_zone", "closest_to_zone", "closest_distance", "steps_left"}


def test_lift_variant_adds_only_the_rule(tmp_path):
    ledger = Ledger.open(tmp_path / "l.json")
    plain = ClaudePlanner(MockClient(lambda m: []), model=HAIKU, ledger=ledger, bucket="dev")
    lift = ClaudePlanner(
        MockClient(lambda m: []), model=HAIKU, ledger=ledger, bucket="dev", name="C-high-lift"
    )
    assert lift.system.startswith(plain.system) and "lift straight up" in lift.system
    assert lift.tools == plain.tools


def test_regrasp_variant_adds_both_rules(tmp_path):
    ledger = Ledger.open(tmp_path / "l.json")
    plain = ClaudePlanner(MockClient(lambda m: []), model=HAIKU, ledger=ledger, bucket="dev")
    rules = ClaudePlanner(
        MockClient(lambda m: []), model=HAIKU, ledger=ledger, bucket="dev", name="C-high-regrasp"
    )
    assert rules.system.startswith(plain.system)
    assert "open the gripper" in rules.system and "lift straight up" in rules.system
    assert {s.method for s in experiment_specs("E7F", HAIKU)} == {"C-high-regrasp"}


def test_e8_uses_only_new_scenes_and_pairs_both_methods():
    from pickplace.experiments import PREREGISTERED

    e8 = experiment_specs("E8", HAIKU)
    old = {
        s.seed
        for name in PREREGISTERED + ("E2X", "E6", "E7", "E7F")
        for model in (HAIKU, SONNET)
        for s in experiment_specs(name, model)
    }
    assert not {s.seed for s in e8} & old
    scenes = {(s.seed, s.condition) for s in e8}
    for method in ("C-high", "C-high-regrasp", "B1", "B2"):
        assert {(s.seed, s.condition) for s in e8 if s.method == method} == scenes
