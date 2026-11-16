"""Top-down grasp planning from detections.

Given the detected target and the other detected objects, choose how to turn
the gripper so that it closes on the target and its open fingers stay clear of
the neighbours. Works only from what perception reports, so it inherits any
error in the detections.

A parallel gripper is symmetric: turning it half a turn gives the same grasp.
Every plan therefore uses a yaw in [0, pi), which is the range the arm reaches
without running its wrist joint into a limit.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from pickplace.hal.types import Detection

HOME_YAW = math.pi / 2  # gripper yaw at the arm's home pose
GRASPABLE_WIDTH = 0.075  # widest object the 80 mm gripper is asked to take
FINGER_OFFSET = 0.045  # open finger centre to grasp centre, metres
FINGER_RADIUS = 0.012  # footprint of one finger, as a circle
SAFE_CLEARANCE = 0.01  # beyond this, extra clearance is not worth turning the wrist for
MIN_GRASP_HEIGHT = 0.015  # lowest grasp point above the table, keeps fingertips off it
CYLINDER_YAW_STEP = math.radians(15)
CLEARANCE_CAP = 1.0  # reported clearance when nothing is nearby, so plans stay JSON-friendly


class GraspError(ValueError):
    """The target cannot be grasped top-down by this gripper."""


@dataclass(frozen=True)
class GraspPlan:
    name: str
    x: float
    y: float
    z: float  # height of the grasp point
    yaw: float  # gripper yaw, in [0, pi)
    width: float  # how wide the object is where the fingers close on it
    clearance: (
        float  # gap between the open fingers and the nearest neighbour; negative if they overlap
    )


def canonical_yaw(yaw: float) -> float:
    """The equivalent gripper yaw in [0, pi)."""
    wrapped = math.fmod(yaw, math.pi)
    if wrapped < 0:
        wrapped += math.pi
    return 0.0 if math.isclose(wrapped, math.pi) else wrapped


def footprint_radius(detection: Detection) -> float:
    """Radius of the smallest circle on the table containing the object."""
    if detection.shape == "cylinder":
        return detection.size[0] / 2
    return math.hypot(detection.size[0], detection.size[1]) / 2


def finger_clearance(x: float, y: float, yaw: float, others: Sequence[Detection]) -> float:
    """Smallest gap between either open finger and any other object."""
    axis = (math.sin(yaw), -math.cos(yaw))  # the direction the fingers move in
    gap = math.inf
    for sign in (1.0, -1.0):
        fx = x + sign * FINGER_OFFSET * axis[0]
        fy = y + sign * FINGER_OFFSET * axis[1]
        for other in others:
            ox, oy = other.pose.position[0], other.pose.position[1]
            distance = math.hypot(fx - ox, fy - oy) - footprint_radius(other) - FINGER_RADIUS
            gap = min(gap, distance)
    return gap


def _candidates(target: Detection) -> list[tuple[float, float]]:
    """Possible (yaw, grasped width) pairs for the target."""
    if target.shape == "cylinder":
        count = round(math.pi / CYLINDER_YAW_STEP)
        return [(i * CYLINDER_YAW_STEP, target.size[0]) for i in range(count)]
    object_yaw = target.pose.yaw
    return [
        (canonical_yaw(object_yaw), target.size[1]),  # fingers close across the local y faces
        (canonical_yaw(object_yaw + math.pi / 2), target.size[0]),  # across the local x faces
    ]


def plan_grasp(target: Detection, others: Sequence[Detection], table_height: float) -> GraspPlan:
    x, y, z = target.pose.position
    options = [(yaw, width) for yaw, width in _candidates(target) if width <= GRASPABLE_WIDTH]
    if not options:
        raise GraspError(f"{target.name} is too wide for the gripper")

    def score(option: tuple[float, float]) -> tuple[float, float]:
        yaw, _ = option
        clearance = finger_clearance(x, y, yaw, others)
        return (min(clearance, SAFE_CLEARANCE), -abs(yaw - HOME_YAW))

    yaw, width = max(options, key=score)
    return GraspPlan(
        name=target.name,
        x=x,
        y=y,
        z=max(z, table_height + MIN_GRASP_HEIGHT),
        yaw=yaw,
        width=width,
        clearance=min(finger_clearance(x, y, yaw, others), CLEARANCE_CAP),
    )
