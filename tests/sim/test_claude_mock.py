"""The Claude planner loop in MuJoCo, driven by the free mock client.

This proves the tool layer works on the real backend: numbers rounded to 1 mm
in tool results are still precise enough to pick and place. No API calls.
"""

import pytest

pytest.importorskip("mujoco")

from pickplace.eval import run_trial  # noqa: E402
from pickplace.llm import ClaudePlanner, Ledger, MockClient, ScriptedPolicy  # noqa: E402
from pickplace.scene import generate_scene  # noqa: E402
from pickplace.sim.backend import MuJoCoBackend  # noqa: E402
from pickplace.task import Task  # noqa: E402

pytestmark = pytest.mark.sim


@pytest.mark.parametrize("seed, clutter", [(0, 0), (1, 3), (2, 6)])
def test_mock_claude_places_the_target_through_the_tools(tmp_path, seed, clutter):
    scene = generate_scene(seed, clutter)
    client = MockClient(ScriptedPolicy(Task.from_scene(scene)))
    ledger = Ledger.open(tmp_path / "ledger.json")
    planner = ClaudePlanner(client, model="claude-haiku-5-5", ledger=ledger, bucket="dev")
    result = run_trial(MuJoCoBackend(scene), scene, planner)
    assert result.outcome.success
    assert result.claims_success and not result.false_success
    assert result.steps == 11
    assert planner.record.tool_errors == 0
