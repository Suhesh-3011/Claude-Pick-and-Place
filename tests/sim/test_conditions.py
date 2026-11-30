"""Faults, noise and failure labels on the MuJoCo backend, with the scripted baselines."""

import pytest

pytest.importorskip("mujoco")

from pickplace.baselines import b1, b2  # noqa: E402
from pickplace.eval.conditions import CONDITIONS, apply_condition  # noqa: E402
from pickplace.eval.labels import TruthRecorder, label_trial  # noqa: E402
from pickplace.eval.trial import run_trial  # noqa: E402
from pickplace.scene import generate_scene  # noqa: E402
from pickplace.sim.backend import MuJoCoBackend  # noqa: E402

pytestmark = pytest.mark.sim


def run(condition, planner, seed=1000, clutter=3):
    scene = generate_scene(seed, clutter)
    backend = MuJoCoBackend(scene)
    hal, perception, fault = apply_condition(condition, backend, scene)
    recorder = TruthRecorder(hal, backend, scene)
    result = run_trial(backend, scene, planner, hal=recorder, perception=perception)
    return result, label_trial(result, recorder), fault


@pytest.mark.parametrize(
    "condition, b1_label",
    [
        ("fault_moved", "grasp_failed"),
        ("fault_wrong_pose", "grasp_failed"),
        ("fault_slip", "dropped"),
    ],
)
def test_each_fault_defeats_b1_and_b2_recovers(condition, b1_label):
    result, labels, fault = run(condition, b1())
    assert fault.fired
    assert not result.outcome.success and result.false_success
    assert labels["label"] == b1_label and labels["false_success"]
    result, labels, _ = run(condition, b2())
    assert result.outcome.success and labels["label"] == "success"


def test_standard_trials_are_labelled_success():
    result, labels, fault = run("standard", b1())
    assert result.outcome.success and labels["label"] == "success" and not fault.fired
    assert not labels["blocked_move"] and not labels["disturbed"]


def test_every_condition_has_a_builder():
    scene = generate_scene(1000, 0)
    for condition in CONDITIONS:
        apply_condition(condition, MuJoCoBackend(scene), scene)
    with pytest.raises(ValueError):
        apply_condition("fault_gremlins", MuJoCoBackend(scene), scene)


def test_noise_is_the_same_for_the_same_seed_and_call():
    scene = generate_scene(1000, 3)
    first = apply_condition("noise_mid", MuJoCoBackend(scene), scene)[1].detect()
    again = apply_condition("noise_mid", MuJoCoBackend(scene), scene)[1].detect()
    assert first == again
    truth = MuJoCoBackend(scene).detect()
    assert [d.pose for d in first] != [d.pose for d in truth]
