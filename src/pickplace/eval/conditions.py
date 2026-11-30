"""Experimental conditions: faults and perception noise, applied as wrappers.

Every condition is built from the same seed in the same way for every method,
so all methods face the same fault at the same moment of the task (the first
detection, the first transport move) and the same noise.

Conditions (frozen with the pre-registration, Nov 30; "language" added by amendment 1):

``standard``
    No change.
``fault_moved``
    Right after the target is first detected, it is moved 8 cm toward the
    middle of the work area. The first detection is out of date before the
    planner can act on it.
``fault_wrong_pose``
    The first detection reports the target 4 cm from where it is, in a
    direction drawn from the seed. Later detections are correct.
``fault_slip``
    On the first move that carries the target sideways (more than 5 cm), the
    grip is released: the target drops near where the move starts. Grip
    strength comes back for later grasps.
``noise_<level>``
    Every detection of every object is off by Gaussian noise in x and y, and
    in yaw: low 5 mm / 0.05 rad, mid 10 mm / 0.1 rad, high 20 mm / 0.2 rad.
    The noise for the n-th detection call is drawn from (seed, n), so it is
    the same for methods that look the same number of times.
"""

from __future__ import annotations

import dataclasses
import math
import random
from dataclasses import dataclass
from typing import Any

from pickplace.hal import Pose
from pickplace.hal.interface import Backend
from pickplace.hal.types import Detection
from pickplace.scene.spec import SceneSpec

MOVED_SHIFT = 0.08
WRONG_POSE_OFFSET = 0.04
SLIP_MIN_TRAVEL = 0.05
NOISE_LEVELS = {"low": (0.005, 0.05), "mid": (0.010, 0.10), "high": (0.020, 0.20)}

CONDITIONS = (
    "standard",
    "language",  # exploratory E6: standard scene, target described in words (see language.py)
    "fault_moved",
    "fault_wrong_pose",
    "fault_slip",
    *(f"noise_{level}" for level in NOISE_LEVELS),
)


class _Delegate:
    """Pass every attribute not defined here through to the wrapped object."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


def _rng(*parts: object) -> random.Random:
    # String seeds give the same stream on every platform and Python version.
    return random.Random("|".join(str(p) for p in parts))


@dataclass
class FaultLog:
    """What a condition did, saved with the trial."""

    condition: str
    fired: bool = False
    detail: dict[str, Any] = dataclasses.field(default_factory=dict)


class MovedAfterFirstDetect(_Delegate):
    """Perception: the target is moved right after its first detection."""

    def __init__(self, backend: Backend, scene: SceneSpec, log: FaultLog) -> None:
        super().__init__(backend)
        self._scene, self._log = scene, log

    def detect(self) -> list[Detection]:
        detections = self._inner.detect()
        if not self._log.fired:
            self._log.fired = True
            target = self._scene.object(self._scene.target)
            shift = -MOVED_SHIFT if target.y > 0 else MOVED_SHIFT
            height = self._scene.table.height + target.size[2] / 2
            pose = Pose.from_yaw((target.x, target.y + shift, height), target.yaw)
            self._inner.displace_object(target.name, pose)
            self._log.detail = {"shift_y": shift}
        return detections


class WrongPoseOnFirstDetect(_Delegate):
    """Perception: the first report of the target's position is 4 cm off."""

    def __init__(self, backend: Backend, scene: SceneSpec, log: FaultLog) -> None:
        super().__init__(backend)
        self._scene, self._log = scene, log
        angle = _rng(scene.seed, "wrong_pose").uniform(0, 2 * math.pi)
        self._offset = (WRONG_POSE_OFFSET * math.cos(angle), WRONG_POSE_OFFSET * math.sin(angle))

    def detect(self) -> list[Detection]:
        detections = self._inner.detect()
        if self._log.fired:
            return detections
        self._log.fired = True
        self._log.detail = {"offset": [round(v, 4) for v in self._offset]}
        out = []
        for d in detections:
            if d.name == self._scene.target:
                x, y, z = d.pose.position
                pose = Pose.from_yaw((x + self._offset[0], y + self._offset[1], z), d.pose.yaw)
                d = dataclasses.replace(d, pose=pose)
            out.append(d)
        return out


class SlipOnFirstTransport(_Delegate):
    """Robot: the grip lets go on the first sideways move while holding something."""

    def __init__(self, backend: Backend, scene: SceneSpec, log: FaultLog) -> None:
        super().__init__(backend)
        self._log = log
        self._holding = False

    def close_gripper(self, *args, **kwargs):
        result = self._inner.close_gripper(*args, **kwargs)
        self._holding = result.holding
        return result

    def open_gripper(self, *args, **kwargs):
        self._holding = False
        return self._inner.open_gripper(*args, **kwargs)

    def move_ee(self, target: Pose, *args, **kwargs):
        start = self._inner.get_state().ee_pose.position
        travel = math.dist(start[:2], target.position[:2])
        if self._holding and not self._log.fired and travel > SLIP_MIN_TRAVEL:
            self._log.fired = True
            self._log.detail = {"from": [round(v, 3) for v in start]}
            self._inner.set_grip_strength(0.0)
            try:
                return self._inner.move_ee(target, *args, **kwargs)
            finally:
                self._inner.set_grip_strength(1.0)
                self._holding = False
        return self._inner.move_ee(target, *args, **kwargs)


class NoisyPerception(_Delegate):
    """Perception: Gaussian noise on every detection's x, y and yaw."""

    def __init__(self, backend: Backend, scene: SceneSpec, level: str, log: FaultLog) -> None:
        super().__init__(backend)
        self._seed, self._log = scene.seed, log
        self._sigma_xy, self._sigma_yaw = NOISE_LEVELS[level]
        self._calls = 0
        log.fired = True
        log.detail = {"sigma_xy": self._sigma_xy, "sigma_yaw": self._sigma_yaw}

    def detect(self) -> list[Detection]:
        detections = self._inner.detect()
        rng = _rng(self._seed, "noise", self._calls)
        self._calls += 1
        out = []
        for d in sorted(detections, key=lambda d: d.name):
            x, y, z = d.pose.position
            pose = Pose.from_yaw(
                (x + rng.gauss(0, self._sigma_xy), y + rng.gauss(0, self._sigma_xy), z),
                d.pose.yaw + rng.gauss(0, self._sigma_yaw),
            )
            out.append(dataclasses.replace(d, pose=pose))
        return out


def apply_condition(condition: str, backend: Backend, scene: SceneSpec):
    """Return (hal, perception, log) for a trial under ``condition``."""
    log = FaultLog(condition)
    if condition in ("standard", "language"):
        return backend, backend, log
    if condition == "fault_moved":
        return backend, MovedAfterFirstDetect(backend, scene, log), log
    if condition == "fault_wrong_pose":
        return backend, WrongPoseOnFirstDetect(backend, scene, log), log
    if condition == "fault_slip":
        return SlipOnFirstTransport(backend, scene, log), backend, log
    if condition.startswith("noise_") and condition[6:] in NOISE_LEVELS:
        return backend, NoisyPerception(backend, scene, condition[6:], log), log
    raise ValueError(f"unknown condition {condition!r}; known: {CONDITIONS}")
