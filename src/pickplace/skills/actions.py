"""The high-level actions every planner uses, with one shared step budget.

These six actions are the vocabulary of the scripted baselines and of the
high-level Claude tools: detect, plan_grasp, move_to, grasp, release, verify.
Both go through this class, so a step means the same thing for every method
and the budget is enforced in one place.

``Actions`` holds only a ``RobotHAL`` and a ``Perception``. It has no access to
ground truth, so ``verify`` can be wrong when perception is wrong.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from pickplace.hal.interface import DEFAULT_SPEED, Perception, RobotHAL
from pickplace.hal.types import Detection, GripperResult, MotionResult, Pose, RobotState
from pickplace.skills.grasp import GraspError, GraspPlan, canonical_yaw, plan_grasp
from pickplace.task import Task


class BudgetExhausted(RuntimeError):
    """The trial's step budget is used up; no further action is carried out."""


class ActionError(ValueError):
    """An action was called in a way that cannot be carried out."""


@dataclass(frozen=True)
class VerifyResult:
    found: bool  # the target was detected at all
    distance: float  # detected distance from the zone centre, metres; inf if not found
    within_tolerance: bool


@dataclass(frozen=True)
class Step:
    index: int  # 1-based
    action: str
    arguments: dict[str, Any]
    result: dict[str, Any]
    time: float  # backend clock when the action finished


class Actions:
    def __init__(self, hal: RobotHAL, perception: Perception, task: Task) -> None:
        self._hal = hal
        self._perception = perception
        self._task = task
        self._steps: list[Step] = []
        self._detections: dict[str, Detection] | None = None

    @property
    def task(self) -> Task:
        return self._task

    @property
    def detections(self) -> tuple[Detection, ...]:
        """What the most recent detect or verify reported."""
        return tuple(self._detections.values()) if self._detections else ()

    @property
    def steps(self) -> tuple[Step, ...]:
        return tuple(self._steps)

    @property
    def steps_used(self) -> int:
        return len(self._steps)

    @property
    def steps_left(self) -> int:
        return self._task.step_budget - len(self._steps)

    def robot_state(self) -> RobotState:
        """The robot's own state. Free: does not use a step."""
        return self._hal.get_state()

    # ----- the six actions -----

    def detect(self) -> list[Detection]:
        self._check_budget()
        detections = self._perception.detect()
        self._detections = {d.name: d for d in detections}
        self._record("detect", {}, {"objects": [d.name for d in detections]})
        return detections

    def plan_grasp(self, name: str) -> GraspPlan:
        self._check_budget()
        arguments = {"name": name}
        try:
            if self._detections is None:
                raise ActionError("plan_grasp needs a detection first")
            if name not in self._detections:
                raise ActionError(f"{name!r} was not in the last detection")
            others = [d for d in self._detections.values() if d.name != name]
            plan = plan_grasp(self._detections[name], others, self._task.table_height)
        except (ActionError, GraspError) as error:
            self._record("plan_grasp", arguments, {"error": str(error)})
            raise
        self._record(
            "plan_grasp",
            arguments,
            {"x": plan.x, "y": plan.y, "z": plan.z, "yaw": plan.yaw, "clearance": plan.clearance},
        )
        return plan

    def move_to(
        self, x: float, y: float, z: float, yaw: float, speed: float = DEFAULT_SPEED
    ) -> MotionResult:
        """Move the gripper, pointing straight down, to (x, y, z) turned by ``yaw``."""
        self._check_budget()
        arguments = {"x": x, "y": y, "z": z, "yaw": yaw, "speed": speed}
        if not all(math.isfinite(v) for v in (x, y, z, yaw, speed)) or speed <= 0:
            self._record("move_to", arguments, {"error": "arguments must be finite, speed > 0"})
            raise ActionError("move_to needs finite coordinates and a positive speed")
        result = self._hal.move_ee(Pose.top_down((x, y, z), canonical_yaw(yaw)), speed=speed)
        self._record(
            "move_to", arguments, {"status": result.status, "position_error": result.position_error}
        )
        return result

    def grasp(self) -> GripperResult:
        self._check_budget()
        result = self._hal.close_gripper()
        self._record("grasp", {}, {"holding": result.holding, "width": result.width})
        return result

    def release(self) -> GripperResult:
        self._check_budget()
        result = self._hal.open_gripper()
        self._record("release", {}, {"width": result.width})
        return result

    def verify(self) -> VerifyResult:
        """Look again and report where the target appears to be relative to the zone."""
        self._check_budget()
        detections = self._perception.detect()
        self._detections = {d.name: d for d in detections}
        target = self._detections.get(self._task.target)
        if target is None:
            result = VerifyResult(found=False, distance=math.inf, within_tolerance=False)
        else:
            distance = math.hypot(
                target.pose.position[0] - self._task.zone_x,
                target.pose.position[1] - self._task.zone_y,
            )
            result = VerifyResult(True, distance, distance <= self._task.tolerance)
        self._record(
            "verify",
            {},
            {
                "found": result.found,
                "distance": result.distance if result.found else None,
                "within_tolerance": result.within_tolerance,
            },
        )
        return result

    # ----- internals -----

    def _check_budget(self) -> None:
        if len(self._steps) >= self._task.step_budget:
            raise BudgetExhausted(f"all {self._task.step_budget} steps are used")

    def _record(self, action: str, arguments: dict[str, Any], result: dict[str, Any]) -> None:
        self._steps.append(
            Step(
                index=len(self._steps) + 1,
                action=action,
                arguments=arguments,
                result=result,
                time=self._hal.get_state().time,
            )
        )
