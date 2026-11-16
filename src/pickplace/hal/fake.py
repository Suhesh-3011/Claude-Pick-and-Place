"""An in-memory backend for testing everything above the HAL without MuJoCo.

This is a kinematic stand-in, not physics. The end effector teleports along
straight lines, a grasp succeeds when the gripper closes around an object's
centre, and a released object drops straight down onto the table. There are no
collisions and nothing ever tips over. It exists so planners, tools, the
referee and the fault injector can be tested quickly and deterministically.
No number produced with it is an experimental result.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from pickplace.hal.interface import DEFAULT_SPEED, DEFAULT_TIMEOUT
from pickplace.hal.types import (
    Contact,
    Detection,
    GripperResult,
    MotionResult,
    MotionStatus,
    ObjectState,
    Pose,
    Quat,
    RobotState,
    Workspace,
)
from pickplace.scene.spec import ObjectSpec, SceneSpec

TOP_DOWN: Quat = (0.0, 1.0, 0.0, 0.0)  # gripper pointing straight down
HOME_POSITION = (0.4, 0.0, 0.4)
MAX_REACH = 0.855  # metres from the base, Panda's nominal reach
MAX_GRIPPER_WIDTH = 0.08
GRIPPER_TIME = 0.5  # seconds to open or close
GRASP_XY_TOLERANCE = 0.015  # how far off-centre the gripper may be and still grasp
SLIP_THRESHOLD = 0.5  # below this grip strength a held object slips when the arm moves
NOMINAL_GRIP_FORCE = 20.0  # newtons
GRAVITY = 9.81


@dataclass
class _Body:
    spec: ObjectSpec
    x: float
    y: float
    z: float
    yaw: float

    @property
    def pose(self) -> Pose:
        return Pose.from_yaw((self.x, self.y, self.z), self.yaw)


class FakeBackend:
    """Implements RobotHAL, Perception, GroundTruth and FaultPort in plain Python."""

    def __init__(self, scene: SceneSpec, workspace: Workspace | None = None) -> None:
        self._scene = scene
        floor = scene.table.height
        self.workspace = workspace or Workspace(
            x=(0.2, 0.75), y=(-0.4, 0.4), z=(floor, floor + 0.7)
        )
        self.reset()

    # ----- RobotHAL -----

    def reset(self) -> RobotState:
        self._time = 0.0
        self._ee = Pose(HOME_POSITION, TOP_DOWN)
        self._width = MAX_GRIPPER_WIDTH
        self._held: str | None = None
        self._grip_strength = 1.0
        self._bodies = {
            obj.name: _Body(obj, obj.x, obj.y, self._rest_height(obj), obj.yaw)
            for obj in self._scene.objects
        }
        return self.get_state()

    def get_state(self) -> RobotState:
        return RobotState(
            ee_pose=self._ee, gripper_width=self._width, joint_positions=(), time=self._time
        )

    def move_ee(
        self, target: Pose, *, speed: float = DEFAULT_SPEED, timeout: float = DEFAULT_TIMEOUT
    ) -> MotionResult:
        if speed <= 0 or timeout <= 0:
            raise ValueError("speed and timeout must be positive")
        if not self.workspace.contains(target.position):
            return self._motion_result("out_of_workspace", target, 0.0)
        if math.hypot(*target.position) > MAX_REACH:
            return self._motion_result("unreachable", target, 0.0)

        if self._held is not None and self._grip_strength < SLIP_THRESHOLD:
            self._drop()

        start = self._ee.position
        needed = math.dist(start, target.position) / speed
        if needed <= timeout:
            status: MotionStatus = "reached"
            duration = needed
            new_ee = target
        else:
            status = "timeout"
            duration = timeout
            frac = timeout / needed
            reached = tuple(s + frac * (t - s) for s, t in zip(start, target.position, strict=True))
            new_ee = Pose(reached, self._ee.quaternion)

        if self._held is not None:
            body = self._bodies[self._held]
            body.x += new_ee.position[0] - start[0]
            body.y += new_ee.position[1] - start[1]
            body.z += new_ee.position[2] - start[2]
        self._ee = new_ee
        self._time += duration
        return self._motion_result(status, target, duration)

    def open_gripper(self) -> GripperResult:
        self._time += GRIPPER_TIME
        if self._held is not None:
            self._drop()
        self._width = MAX_GRIPPER_WIDTH
        return GripperResult(width=self._width, holding=False, state=self.get_state())

    def close_gripper(self) -> GripperResult:
        self._time += GRIPPER_TIME
        if self._held is None:
            self._held = self._graspable()
            if self._held is None:
                self._width = 0.0
            else:
                size = self._bodies[self._held].spec.size
                self._width = min(size[0], size[1])
        return GripperResult(
            width=self._width, holding=self._held is not None, state=self.get_state()
        )

    def wait(self, seconds: float) -> RobotState:
        if seconds < 0:
            raise ValueError("seconds must not be negative")
        self._time += seconds
        return self.get_state()

    # ----- Perception -----

    def detect(self) -> list[Detection]:
        return [
            Detection(name=name, pose=body.pose, size=body.spec.size, shape=body.spec.shape)
            for name, body in sorted(self._bodies.items())
        ]

    # ----- GroundTruth -----

    def object_states(self) -> dict[str, ObjectState]:
        return {
            name: ObjectState(pose=body.pose, linear_speed=0.0, angular_speed=0.0)
            for name, body in sorted(self._bodies.items())
        }

    def contacts(self) -> list[Contact]:
        out = []
        for name, body in sorted(self._bodies.items()):
            if name == self._held:
                out.append(Contact("gripper", name, NOMINAL_GRIP_FORCE * self._grip_strength))
            else:
                out.append(Contact("table", name, body.spec.mass * GRAVITY))
        return out

    # ----- FaultPort -----

    def displace_object(self, name: str, pose: Pose) -> None:
        body = self._bodies[name]  # KeyError for an unknown name is intended
        if self._held == name:
            self._held = None
        body.x, body.y = pose.position[0], pose.position[1]
        body.z = self._rest_height(body.spec)
        body.yaw = pose.yaw

    def set_grip_strength(self, scale: float) -> None:
        if not 0.0 <= scale <= 1.0:
            raise ValueError("grip strength scale must be between 0 and 1")
        self._grip_strength = scale

    # ----- internals -----

    def _rest_height(self, obj: ObjectSpec) -> float:
        return self._scene.table.height + obj.size[2] / 2

    def _drop(self) -> None:
        assert self._held is not None
        body = self._bodies[self._held]
        body.z = self._rest_height(body.spec)
        self._held = None

    def _graspable(self) -> str | None:
        """Nearest object whose centre lies between the open fingers, if any."""
        ex, ey, ez = self._ee.position
        best: tuple[float, str] | None = None
        for name, body in sorted(self._bodies.items()):
            offset = math.hypot(body.x - ex, body.y - ey)
            fits = min(body.spec.size[0], body.spec.size[1]) <= self._width
            level = abs(body.z - ez) <= body.spec.size[2] / 2
            if offset <= GRASP_XY_TOLERANCE and fits and level:
                if best is None or offset < best[0]:
                    best = (offset, name)
        return None if best is None else best[1]

    def _motion_result(self, status: MotionStatus, target: Pose, duration: float) -> MotionResult:
        return MotionResult(
            status=status,
            state=self.get_state(),
            position_error=self._ee.distance_to(target),
            rotation_error=self._ee.angle_to(target),
            duration=duration,
        )
