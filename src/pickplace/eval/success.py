"""The referee: did the trial succeed, judged from ground truth only.

Success means all three hold after the world has settled:

* the target's centre is within the zone tolerance of the zone centre,
  measured in the table plane;
* the target is at rest;
* the target is on the table: touching it, and not touching the robot.

Nothing here looks at what the planner reported.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from pickplace.hal.interface import GroundTruth
from pickplace.scene.spec import SceneSpec

SETTLE_SECONDS = 1.0  # the runner waits this long before judging
REST_LINEAR_SPEED = 0.005  # m/s; resting cylinders jitter at about 0.0002
REST_ANGULAR_SPEED = 0.1  # rad/s
TABLE = "table"
FLOOR = "floor"


@dataclass(frozen=True)
class Outcome:
    success: bool
    placement_error: float  # metres from the zone centre, in the table plane
    within_tolerance: bool
    at_rest: bool
    on_table: bool


def evaluate(truth: GroundTruth, scene: SceneSpec) -> Outcome:
    state = truth.object_states()[scene.target]
    x, y, _ = state.pose.position
    placement_error = math.hypot(x - scene.zone.x, y - scene.zone.y)
    within_tolerance = placement_error <= scene.zone.tolerance
    at_rest = state.linear_speed <= REST_LINEAR_SPEED and state.angular_speed <= REST_ANGULAR_SPEED

    not_robot = {TABLE, FLOOR} | {obj.name for obj in scene.objects}
    touching = set()
    for contact in truth.contacts():
        if contact.body_a == scene.target:
            touching.add(contact.body_b)
        elif contact.body_b == scene.target:
            touching.add(contact.body_a)
    on_table = TABLE in touching and touching <= not_robot

    return Outcome(
        success=within_tolerance and at_rest and on_table,
        placement_error=placement_error,
        within_tolerance=within_tolerance,
        at_rest=at_rest,
        on_table=on_table,
    )
