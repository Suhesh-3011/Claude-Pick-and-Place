"""Replaying a saved trial ends where the trial ended."""

import json

import pytest

mujoco = pytest.importorskip("mujoco")

from pickplace.baselines import b2  # noqa: E402
from pickplace.eval.runner import TrialSpec, run_trials  # noqa: E402
from pickplace.sim.backend import MuJoCoBackend  # noqa: E402

pytestmark = pytest.mark.sim


def test_replay_reproduces_a_fault_trial(tmp_path):
    from pickplace.scene import generate_scene

    try:  # rendering needs OpenGL; CI machines without it skip this test
        mujoco.Renderer(MuJoCoBackend(generate_scene(1000, 0)).model, 32, 32)
    except Exception as error:  # noqa: BLE001
        pytest.skip(f"no OpenGL context: {error}")
    from pickplace.sim.replay import replay

    spec = TrialSpec("B2", 1001, 3, "fault_slip")
    run_trials(
        [spec],
        tmp_path,
        make_backend=MuJoCoBackend,
        make_planner=lambda s, sc: b2(),
        log=lambda s: None,
    )
    result = json.loads((tmp_path / "results" / f"{spec.trial_id}.json").read_text())
    backend, error = replay(result, width=64, height=48, fps=5)
    assert error == pytest.approx(result["outcome"]["placement_error"], abs=1e-6)
    assert len(backend.frames) == len(backend.captions) > 10
