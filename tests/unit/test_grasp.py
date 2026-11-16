import math

import pytest

from pickplace.hal import Detection, Pose
from pickplace.skills.grasp import (
    FINGER_OFFSET,
    HOME_YAW,
    MIN_GRASP_HEIGHT,
    GraspError,
    canonical_yaw,
    finger_clearance,
    plan_grasp,
)


def cube(name, x, y, yaw=0.0, size=(0.04, 0.04, 0.04)):
    return Detection(name, Pose.from_yaw((x, y, size[2] / 2), yaw), size, "box")


def cylinder(name, x, y):
    return Detection(name, Pose.from_yaw((x, y, 0.025), 0.0), (0.04, 0.04, 0.05), "cylinder")


@pytest.mark.parametrize(
    "yaw, expected",
    [(0.0, 0.0), (math.pi, 0.0), (-0.3, math.pi - 0.3), (4.0, 4.0 - math.pi), (1.2, 1.2)],
)
def test_canonical_yaw_is_in_half_turn(yaw, expected):
    assert canonical_yaw(yaw) == pytest.approx(expected)
    assert 0.0 <= canonical_yaw(yaw) < math.pi


def test_finger_clearance_measures_from_the_open_fingers():
    # At yaw 0 the fingers sit at y = +-FINGER_OFFSET.
    neighbour = cylinder("n", 0.5, FINGER_OFFSET + 0.05)
    gap = finger_clearance(0.5, 0.0, 0.0, [neighbour])
    assert gap == pytest.approx(0.05 - 0.02 - 0.012)
    assert finger_clearance(0.5, 0.0, 0.0, []) == math.inf


@pytest.mark.parametrize("object_yaw", [0.0, 0.3, 1.0, -2.0, 2.9])
def test_box_grasp_is_square_to_the_faces_and_near_home(object_yaw):
    plan = plan_grasp(cube("t", 0.5, 0.0, object_yaw), [], 0.0)
    off_axis = math.remainder(plan.yaw - object_yaw, math.pi / 2)
    assert off_axis == pytest.approx(0.0, abs=1e-9)
    assert abs(plan.yaw - HOME_YAW) <= math.pi / 4 + 1e-9
    assert plan.width == pytest.approx(0.04)
    assert (plan.x, plan.y, plan.z) == pytest.approx((0.5, 0.0, 0.02))


def test_box_grasp_turns_away_from_a_neighbour():
    target = cube("t", 0.5, 0.0, 0.0)
    # Home yaw (pi/2) puts the fingers at x = 0.5 +- 0.045. Block that side.
    blocker = cube("b", 0.5 + FINGER_OFFSET + 0.02, 0.0)
    free = plan_grasp(target, [], 0.0)
    blocked = plan_grasp(target, [blocker], 0.0)
    assert free.yaw == pytest.approx(math.pi / 2)
    assert blocked.yaw == pytest.approx(0.0)
    assert free.clearance == 1.0  # nothing nearby: reported as the cap, not infinity
    assert blocked.clearance > finger_clearance(0.5, 0.0, math.pi / 2, [blocker])


def test_cylinder_grasp_picks_a_clear_direction():
    target = cylinder("t", 0.5, 0.0)
    blocker = cylinder("b", 0.5 + FINGER_OFFSET, 0.0)
    plan = plan_grasp(target, [blocker], 0.0)
    assert plan.clearance > 0.0
    assert plan_grasp(target, [], 0.0).yaw == pytest.approx(HOME_YAW)


def test_long_box_is_grasped_across_its_narrow_side():
    long_box = cube("t", 0.5, 0.0, 0.0, size=(0.10, 0.03, 0.03))
    plan = plan_grasp(long_box, [], 0.0)
    assert plan.width == pytest.approx(0.03)
    assert plan.yaw == pytest.approx(0.0)  # fingers close along y, across the 3 cm side


def test_object_too_wide_for_the_gripper_is_refused():
    with pytest.raises(GraspError):
        plan_grasp(cube("t", 0.5, 0.0, size=(0.10, 0.10, 0.05)), [], 0.0)


def test_grasp_height_never_goes_below_the_minimum():
    flat = cube("t", 0.5, 0.0, size=(0.04, 0.04, 0.01))
    assert plan_grasp(flat, [], 0.0).z == pytest.approx(MIN_GRASP_HEIGHT)
