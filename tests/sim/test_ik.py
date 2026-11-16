"""Inverse kinematics on the grasp site. Needs mujoco (pip install -e .[sim])."""

import math

import pytest

pytest.importorskip("mujoco")
np = pytest.importorskip("numpy")

from pickplace.hal import Pose  # noqa: E402
from pickplace.scene import generate_scene  # noqa: E402
from pickplace.sim import build_model  # noqa: E402
from pickplace.sim import model as mdl  # noqa: E402
from pickplace.sim.ik import ArmKinematics, slerp  # noqa: E402

pytestmark = pytest.mark.sim

HOME = np.array(mdl.HOME_ARM_QPOS)


@pytest.fixture(scope="module")
def kinematics():
    model = build_model(generate_scene(0, 0))
    return ArmKinematics(model, mdl.GRASP_SITE, mdl.ARM_JOINTS, mdl.HOME_ARM_QPOS)


def test_slerp_endpoints_and_midpoint():
    a = np.array(Pose.from_yaw((0, 0, 0), 0.0).quaternion)
    b = np.array(Pose.from_yaw((0, 0, 0), 1.0).quaternion)
    assert slerp(a, b, 0.0) == pytest.approx(a)
    assert slerp(a, b, 1.0) == pytest.approx(b)
    assert slerp(a, b, 0.5) == pytest.approx(Pose.from_yaw((0, 0, 0), 0.5).quaternion)
    assert slerp(a, -b, 0.5) == pytest.approx(Pose.from_yaw((0, 0, 0), 0.5).quaternion)


@pytest.mark.parametrize(
    "position, yaw",
    [((0.4, -0.2, 0.05), math.pi / 2), ((0.6, 0.25, 0.3), 0.4), ((0.35, 0.0, 0.5), 2.5)],
)
def test_solve_reaches_poses_over_the_table(kinematics, position, yaw):
    target = Pose.top_down(position, yaw)
    q, reached = kinematics.solve(HOME, np.array(target.position), np.array(target.quaternion))
    assert reached
    assert np.all(q >= kinematics.lower) and np.all(q <= kinematics.upper)
    site_position, site_quaternion = kinematics.pose(q)
    found = Pose(site_position, site_quaternion / np.linalg.norm(site_quaternion))
    assert found.distance_to(target) < 2e-4
    assert found.angle_to(target) < 2e-3


def test_solve_reports_failure_beyond_reach(kinematics):
    target = Pose.top_down((1.2, 0.0, 0.3), math.pi / 2)
    _, reached = kinematics.solve(HOME, np.array(target.position), np.array(target.quaternion))
    assert not reached


def test_solving_does_not_depend_on_earlier_calls(kinematics):
    target = Pose.top_down((0.5, 0.1, 0.2), 1.0)
    args = (HOME, np.array(target.position), np.array(target.quaternion))
    first, _ = kinematics.solve(*args)
    kinematics.solve(HOME, np.array([0.3, -0.3, 0.4]), np.array(target.quaternion))
    second, _ = kinematics.solve(*args)
    assert np.array_equal(first, second)
