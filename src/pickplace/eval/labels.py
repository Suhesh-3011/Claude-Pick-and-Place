"""Failure labels, assigned from simulator state, never from the planner's own report.

A ``TruthRecorder`` wraps the robot port for the trial and, after every robot
action, writes down from ground truth how high each object is above where it
started, and how high the gripper is. ``label_trial`` turns that timeline and
the trial result into one label, plus flags that can apply alongside any label.

Labels (frozen with the pre-registration, Nov 30):

- ``success``: target in the zone, no other object moved more than 1 cm
- ``success_disturbed``: target in the zone, but another object moved more than 1 cm
- ``no_grasp``: the planner never closed the gripper
- ``wrong_target``: another object was lifted and the target never was
- ``grasp_failed``: the gripper closed but the target was never lifted
- ``dropped``: the target was lifted and came down again before any release
- ``placed_out_of_tolerance``: the target was carried and released, but did not
  end up at rest in the zone

Flags: ``false_success`` (claimed success, referee says no), ``budget_exhausted``,
``blocked_move`` (a move stopped early, usually a collision), ``tool_errors``,
``disturbed`` (another object moved more than 1 cm).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pickplace.hal.interface import Backend
from pickplace.scene.spec import SceneSpec

LIFTED = 0.01  # metres above its starting height counts as lifted
DISTURBED = 0.01  # metres moved counts as disturbed
DROP_GAP = 0.03  # gripper this far above a target lying at rest means the target fell


@dataclass
class TruthRecorder:
    """Wraps the robot port; records object heights after each robot action."""

    inner: Any
    truth: Backend
    scene: SceneSpec
    rest_z: dict[str, float] = field(default_factory=dict)
    # (action, object heights above their starting height, gripper height above the
    # target's starting height), recorded after every robot action
    timeline: list[tuple[str, dict[str, float], float]] = field(default_factory=list)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)

    def _snapshot(self, action: str) -> None:
        states = self.truth.object_states()
        if not self.rest_z:  # first call: the heights everything rests at
            self.rest_z = {n: s.pose.position[2] for n, s in states.items()}
        heights = {n: s.pose.position[2] - self.rest_z[n] for n, s in states.items()}
        gripper = self.inner.get_state().ee_pose.position[2] - self.rest_z[self.scene.target]
        self.timeline.append((action, heights, gripper))

    def move_ee(self, *args, **kwargs):
        result = self.inner.move_ee(*args, **kwargs)
        self._snapshot("move")
        return result

    def close_gripper(self, *args, **kwargs):
        result = self.inner.close_gripper(*args, **kwargs)
        self._snapshot("grasp")
        return result

    def open_gripper(self, *args, **kwargs):
        result = self.inner.open_gripper(*args, **kwargs)
        self._snapshot("release")
        return result


def label_trial(result, recorder: TruthRecorder, tool_errors: int = 0) -> dict[str, Any]:
    target = recorder.scene.target
    timeline = recorder.timeline
    actions = [a for a, _, _ in timeline]
    lifted_at = [i for i, (_, h, _) in enumerate(timeline) if h[target] > LIFTED]
    others_lifted = any(h[name] > LIFTED for _, h, _ in timeline for name in h if name != target)
    disturbed = result.max_distractor_shift > DISTURBED

    if result.outcome.success:
        label = "success_disturbed" if disturbed else "success"
    elif "grasp" not in actions:
        label = "no_grasp"
    elif not lifted_at:
        label = "wrong_target" if others_lifted else "grasp_failed"
    else:
        # Dropped: after the first lift and before the first release, the target is
        # back down on the table while the gripper is still well above it.
        dropped = False
        for action, h, gripper in timeline[lifted_at[0] + 1 :]:
            if action == "release":
                break
            if h[target] <= LIFTED and gripper > DROP_GAP:
                dropped = True
                break
        label = "dropped" if dropped else "placed_out_of_tolerance"

    return {
        "label": label,
        "false_success": result.false_success,
        "budget_exhausted": result.budget_exhausted,
        "blocked_move": any(
            s.action == "move_to" and s.result.get("status") == "timeout" for s in result.step_log
        ),
        "tool_errors": tool_errors,
        "disturbed": disturbed,
    }
