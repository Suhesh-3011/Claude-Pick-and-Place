"""B1 and B2 in MuJoCo. Needs mujoco (pip install -e .[sim]).

These check that the baselines work at all. They are not the experiment: the
experiment seeds, counts and analysis are fixed in docs/preregistration.md.
"""

import pytest

pytest.importorskip("mujoco")

from pickplace.baselines import b1, b2  # noqa: E402
from pickplace.eval import run_trial  # noqa: E402
from pickplace.scene import generate_scene  # noqa: E402
from pickplace.sim.backend import MuJoCoBackend  # noqa: E402
from tests.helpers import DisplaceAfterFirstDetect  # noqa: E402

pytestmark = pytest.mark.sim


@pytest.mark.parametrize("make, steps", [(b1, 10), (b2, 11)])
@pytest.mark.parametrize("seed, clutter", [(0, 0), (1, 3), (2, 6), (3, 6)])
def test_baselines_complete_the_task(make, steps, seed, clutter):
    scene = generate_scene(seed, clutter)
    result = run_trial(MuJoCoBackend(scene), scene, make())
    assert result.outcome.success
    assert result.outcome.placement_error < scene.zone.tolerance
    assert result.outcome.at_rest and result.outcome.on_table
    assert result.claims_success and not result.false_success
    assert result.steps == steps
    assert result.max_distractor_shift < 0.002


def test_b1_fails_silently_when_the_object_moves():
    scene = generate_scene(4, 3)
    backend = MuJoCoBackend(scene)
    result = run_trial(backend, scene, b1(), perception=DisplaceAfterFirstDetect(backend, scene))
    assert not result.outcome.success
    assert result.false_success


def test_b2_recovers_when_the_object_moves():
    scene = generate_scene(4, 3)
    backend = MuJoCoBackend(scene)
    result = run_trial(backend, scene, b2(), perception=DisplaceAfterFirstDetect(backend, scene))
    assert result.outcome.success
    assert result.attempts == 2
    assert result.steps <= 25


def test_trials_are_repeatable():
    scene = generate_scene(2, 6)
    first = run_trial(MuJoCoBackend(scene), scene, b2())
    second = run_trial(MuJoCoBackend(scene), scene, b2())
    assert first == second
