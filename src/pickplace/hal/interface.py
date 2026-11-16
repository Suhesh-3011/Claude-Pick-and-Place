"""The hardware abstraction layer: four narrow ports onto one backend.

Planner code (baselines, Claude tools) is handed ``RobotHAL`` and
``Perception`` and nothing else. ``GroundTruth`` is for the success checker
and failure labeller, ``FaultPort`` for the fault injector. Keeping them
apart means a planner cannot read true object poses even by accident, so
failure labels always come from simulator state rather than from what the
planner believes.

Conventions shared by every backend:

* Commands block until they finish or time out, then return a result.
* Time limits are in backend seconds (simulation time), never wall time.
* Physical failure is reported in the result. Exceptions are for programming
  errors only: an unknown object name, a malformed pose, a negative timeout.
* A collision is not reported directly. The planner sees what a real robot
  would see: a ``timeout`` with a position error.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from pickplace.hal.types import (
    Contact,
    Detection,
    GripperResult,
    MotionResult,
    ObjectState,
    Pose,
    RobotState,
)

DEFAULT_SPEED = 0.25  # m/s
DEFAULT_TIMEOUT = 10.0  # backend seconds


@runtime_checkable
class Backend(Protocol):
    """All four ports on one object. Only the code that sets up and referees a
    trial may hold this; planners are handed ``RobotHAL`` and ``Perception``."""

    def reset(self) -> RobotState: ...
    def get_state(self) -> RobotState: ...
    def move_ee(
        self, target: Pose, *, speed: float = ..., timeout: float = ...
    ) -> MotionResult: ...
    def open_gripper(self) -> GripperResult: ...
    def close_gripper(self) -> GripperResult: ...
    def wait(self, seconds: float) -> RobotState: ...
    def detect(self) -> list[Detection]: ...
    def object_states(self) -> dict[str, ObjectState]: ...
    def contacts(self) -> list[Contact]: ...
    def displace_object(self, name: str, pose: Pose) -> None: ...
    def set_grip_strength(self, scale: float) -> None: ...


@runtime_checkable
class RobotHAL(Protocol):
    """Arm and gripper. Given to planners."""

    def reset(self) -> RobotState:
        """Restore the scene and the robot to their initial state."""
        ...

    def get_state(self) -> RobotState: ...

    def move_ee(
        self, target: Pose, *, speed: float = DEFAULT_SPEED, timeout: float = DEFAULT_TIMEOUT
    ) -> MotionResult:
        """Move the end effector in a straight line to ``target``."""
        ...

    def open_gripper(self) -> GripperResult: ...

    def close_gripper(self) -> GripperResult: ...

    def wait(self, seconds: float) -> RobotState:
        """Let the world evolve for ``seconds`` without commanding the robot."""
        ...


@runtime_checkable
class Perception(Protocol):
    """Object detection. Given to planners."""

    def detect(self) -> list[Detection]:
        """Every visible object, sorted by name so order carries no information."""
        ...


@runtime_checkable
class GroundTruth(Protocol):
    """True world state. Success checker and failure labeller only."""

    def object_states(self) -> dict[str, ObjectState]: ...

    def contacts(self) -> list[Contact]: ...


@runtime_checkable
class FaultPort(Protocol):
    """Physical perturbations. Fault injector only."""

    def displace_object(self, name: str, pose: Pose) -> None:
        """Move an object to ``pose``. If it was held, it is no longer held."""
        ...

    def set_grip_strength(self, scale: float) -> None:
        """Scale grip strength: 1.0 is nominal, 0.0 cannot hold anything."""
        ...
