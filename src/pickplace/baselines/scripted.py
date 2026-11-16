"""The classical baselines: a fixed pick-and-place sequence on the shared actions.

B1 runs the sequence once, open loop. It never looks at what its actions
returned, so it cannot notice a missed grasp or a moved object.

B2 runs the same sequence but checks each result, verifies the placement at
the end, and starts over when something went wrong, up to ``max_retries``
times within the same step budget. It exists so that the fault-recovery
comparison with Claude is against a baseline that can also recover.

Sequence (one step each): detect, plan_grasp, move above the target, descend,
grasp, lift, carry above the zone, lower, release, retreat. B2 adds verify.
"""

from __future__ import annotations

from pickplace.planner import PlannerReport
from pickplace.skills.actions import ActionError, Actions
from pickplace.skills.grasp import HOME_YAW, GraspError
from pickplace.task import Task

HOVER_HEIGHT = 0.15  # travel height above the table, clear of every object
APPROACH_SPEED = 0.1  # m/s for the vertical moves next to objects
RELEASE_GAP = 0.002  # let go this far above where the object was picked up
OPEN_WIDTH = 0.07  # a gripper narrower than this needs opening before a new attempt
HOLDING_WIDTH = 0.005  # a gripper narrower than this has lost the object
B2_MAX_RETRIES = 3


class ScriptedBaseline:
    def __init__(self, name: str, *, recover: bool, max_retries: int = 0) -> None:
        self.name = name
        self.recover = recover
        self.max_retries = max_retries
        self._yaw = HOME_YAW

    def run(self, actions: Actions, task: Task) -> PlannerReport:
        self._yaw = HOME_YAW  # gripper yaw of the latest grasp plan
        attempts = 0
        while True:
            attempts += 1
            try:
                placed = self._attempt(actions, task, first=attempts == 1)
            except (ActionError, GraspError) as error:
                return PlannerReport(False, attempts, f"stopped: {error}")
            if not self.recover:
                return PlannerReport(True, attempts, "open loop, nothing was checked")
            if placed:
                return PlannerReport(True, attempts)
            if attempts > self.max_retries:
                return PlannerReport(False, attempts, "gave up after retries")

    def _attempt(self, actions: Actions, task: Task, *, first: bool) -> bool:
        """One pass through the sequence. Returns whether B2 believes it worked."""
        check = self.recover
        hover = task.table_height + HOVER_HEIGHT

        if check and not first:
            state = actions.robot_state()
            if state.gripper_width < OPEN_WIDTH:
                actions.release()
            x, y, z = state.ee_pose.position
            if z < hover - 0.02:
                actions.move_to(x, y, hover, self._yaw)

        detections = actions.detect()
        if task.target not in {d.name for d in detections}:
            if check:
                return False
            raise ActionError(f"{task.target} was not detected")
        plan = actions.plan_grasp(task.target)
        self._yaw = plan.yaw

        above = actions.move_to(plan.x, plan.y, hover, plan.yaw)
        if check and not above.reached:
            return False
        down = actions.move_to(plan.x, plan.y, plan.z, plan.yaw, speed=APPROACH_SPEED)
        if check and not down.reached:
            return False
        grip = actions.grasp()
        if check and not grip.holding:
            return False
        lift = actions.move_to(plan.x, plan.y, hover, plan.yaw, speed=APPROACH_SPEED)
        if check and (not lift.reached or lift.state.gripper_width < HOLDING_WIDTH):
            return False
        carry = actions.move_to(task.zone_x, task.zone_y, hover, plan.yaw)
        if check and (not carry.reached or carry.state.gripper_width < HOLDING_WIDTH):
            return False

        actions.move_to(
            task.zone_x, task.zone_y, plan.z + RELEASE_GAP, plan.yaw, speed=APPROACH_SPEED
        )
        actions.release()
        actions.move_to(task.zone_x, task.zone_y, hover, plan.yaw)
        if check:
            return actions.verify().within_tolerance
        return True


def b1() -> ScriptedBaseline:
    """Scripted baseline without recovery."""
    return ScriptedBaseline("B1", recover=False)


def b2() -> ScriptedBaseline:
    """Scripted baseline with a verify-and-retry loop."""
    return ScriptedBaseline("B2", recover=True, max_retries=B2_MAX_RETRIES)
