import json
import math
from dataclasses import asdict

import pytest

from pickplace.hal import Detection, Pose, Workspace, quat_angle


def test_pose_coerces_to_float_tuples():
    pose = Pose([1, 2, 3])
    assert pose.position == (1.0, 2.0, 3.0)
    assert pose.quaternion == (1.0, 0.0, 0.0, 0.0)


@pytest.mark.parametrize(
    "position, quaternion",
    [
        ((0, 0), (1, 0, 0, 0)),
        ((0, 0, math.nan), (1, 0, 0, 0)),
        ((0, 0, 0), (1, 1, 0, 0)),
        ((0, 0, 0), (0, 0, 0, 0)),
        ((0, 0, 0), (1, 0, 0)),
    ],
)
def test_pose_rejects_malformed_input(position, quaternion):
    with pytest.raises(ValueError):
        Pose(position, quaternion)


@pytest.mark.parametrize("yaw", [-3.0, -1.2, 0.0, 0.7, math.pi / 2, 3.1])
def test_yaw_round_trip(yaw):
    assert Pose.from_yaw((0, 0, 0), yaw).yaw == pytest.approx(yaw)


def test_distance_and_angle():
    a = Pose.from_yaw((0, 0, 0), 0.0)
    b = Pose.from_yaw((3, 4, 0), math.pi / 2)
    assert a.distance_to(b) == pytest.approx(5.0)
    assert a.angle_to(b) == pytest.approx(math.pi / 2)
    assert quat_angle(a.quaternion, a.quaternion) == 0.0


def test_quat_angle_treats_q_and_minus_q_as_equal():
    q = Pose.from_yaw((0, 0, 0), 1.0).quaternion
    assert quat_angle(q, tuple(-v for v in q)) == pytest.approx(0.0, abs=1e-7)


def test_workspace_contains():
    ws = Workspace(x=(0, 1), y=(-1, 1), z=(0, 0.5))
    assert ws.contains((0.5, 0, 0.25))
    assert ws.contains((1, 1, 0.5))
    assert not ws.contains((0.5, 0, 0.51))


def test_types_are_json_serialisable():
    detection = Detection("red_cube", Pose.from_yaw((0.5, 0.1, 0.02), 0.3), (0.04, 0.04, 0.04))
    restored = json.loads(json.dumps(asdict(detection)))
    assert restored["name"] == "red_cube"
    assert restored["pose"]["position"] == [0.5, 0.1, 0.02]
