"""Plain data types that cross the HAL boundary.

Everything here is immutable, JSON-serialisable and free of numpy and mujoco,
so the same values can go into transcripts, tool results and test fixtures.

Units are SI: metres, radians, seconds, newtons. The world frame has its
origin at the robot base with z pointing up. Quaternions are (w, x, y, z).
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

Vec3 = tuple[float, float, float]
Quat = tuple[float, float, float, float]

MotionStatus = Literal["reached", "timeout", "unreachable", "out_of_workspace"]

_QUAT_NORM_TOL = 1e-6


def _floats(values: Iterable[float], n: int, label: str) -> tuple[float, ...]:
    out = tuple(float(v) for v in values)
    if len(out) != n:
        raise ValueError(f"{label} needs {n} numbers, got {len(out)}")
    if not all(math.isfinite(v) for v in out):
        raise ValueError(f"{label} must be finite, got {out}")
    return out


def quat_angle(a: Quat, b: Quat) -> float:
    """Smallest rotation angle in radians between two unit quaternions."""
    dot = abs(sum(x * y for x, y in zip(a, b, strict=True)))
    return 2.0 * math.acos(min(1.0, dot))


def quat_multiply(a: Quat, b: Quat) -> Quat:
    """Hamilton product: the rotation ``b`` followed by the rotation ``a``."""
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    )


@dataclass(frozen=True)
class Pose:
    position: Vec3
    quaternion: Quat = (1.0, 0.0, 0.0, 0.0)

    def __post_init__(self) -> None:
        object.__setattr__(self, "position", _floats(self.position, 3, "position"))
        quat = _floats(self.quaternion, 4, "quaternion")
        norm = math.sqrt(sum(q * q for q in quat))
        if abs(norm - 1.0) > _QUAT_NORM_TOL:
            raise ValueError(f"quaternion must be unit length, got norm {norm:.6f}")
        object.__setattr__(self, "quaternion", quat)

    @classmethod
    def from_yaw(cls, position: Iterable[float], yaw: float) -> Pose:
        """Upright pose rotated by ``yaw`` radians about the world z axis."""
        return cls(tuple(position), (math.cos(yaw / 2), 0.0, 0.0, math.sin(yaw / 2)))

    @classmethod
    def top_down(cls, position: Iterable[float], yaw: float = 0.0) -> Pose:
        """Gripper pointing straight down, turned by ``yaw`` about the world z axis.

        The gripper's approach axis (its local z) points along world -z. Its
        local x axis points along (cos yaw, sin yaw, 0), and the fingers open
        and close along its local y axis, (sin yaw, -cos yaw, 0).
        """
        spin: Quat = (math.cos(yaw / 2), 0.0, 0.0, math.sin(yaw / 2))
        flip: Quat = (0.0, 1.0, 0.0, 0.0)  # half a turn about x
        return cls(tuple(position), quat_multiply(spin, flip))

    @property
    def yaw(self) -> float:
        """Rotation about world z, in (-pi, pi]. Exact for upright poses."""
        w, x, y, z = self.quaternion
        return math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))

    def distance_to(self, other: Pose) -> float:
        return math.dist(self.position, other.position)

    def angle_to(self, other: Pose) -> float:
        return quat_angle(self.quaternion, other.quaternion)


@dataclass(frozen=True)
class Workspace:
    """Axis-aligned box the end effector is allowed to be commanded into."""

    x: tuple[float, float]
    y: tuple[float, float]
    z: tuple[float, float]

    def contains(self, position: Iterable[float]) -> bool:
        px, py, pz = position
        return (
            self.x[0] <= px <= self.x[1]
            and self.y[0] <= py <= self.y[1]
            and self.z[0] <= pz <= self.z[1]
        )


@dataclass(frozen=True)
class RobotState:
    ee_pose: Pose  # point midway between the fingertips
    gripper_width: float  # metres between the fingers
    joint_positions: tuple[float, ...]
    time: float  # seconds on the backend clock (simulation time, never wall time)


@dataclass(frozen=True)
class MotionResult:
    status: MotionStatus
    state: RobotState
    position_error: float  # metres between where the end effector is and the target
    rotation_error: float  # radians
    duration: float  # backend seconds

    @property
    def reached(self) -> bool:
        return self.status == "reached"


@dataclass(frozen=True)
class GripperResult:
    width: float
    holding: bool  # fingers stalled on something before fully closing
    state: RobotState


@dataclass(frozen=True)
class Detection:
    name: str  # unique label, e.g. "red_cube"
    pose: Pose
    size: Vec3  # bounding-box extents in the object's own frame, metres
    shape: str = "box"  # "box" or "cylinder"


@dataclass(frozen=True)
class ObjectState:
    """Ground truth for one object. Referee only, never shown to a planner."""

    pose: Pose
    linear_speed: float  # m/s
    angular_speed: float  # rad/s


@dataclass(frozen=True)
class Contact:
    """Ground-truth contact between two named bodies. Referee only."""

    body_a: str
    body_b: str
    force: float  # newtons, normal component
