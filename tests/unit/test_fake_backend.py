import math

import pytest

from pickplace.hal import FaultPort, GroundTruth, Perception, Pose, RobotHAL
from pickplace.hal.fake import HOME_POSITION, MAX_GRIPPER_WIDTH, TOP_DOWN, FakeBackend
from pickplace.scene import generate_scene


@pytest.fixture
def scene():
    return generate_scene(3, 3)


@pytest.fixture
def backend(scene):
    return FakeBackend(scene)


def above(x, y, z):
    return Pose((x, y, z), TOP_DOWN)


def pick_and_place(backend, scene):
    """The obvious scripted sequence. Returns the result of closing the gripper."""
    target = scene.object(scene.target)
    grasp_z = scene.table.height + target.size[2] / 2
    assert backend.move_ee(above(target.x, target.y, 0.2)).reached
    assert backend.move_ee(above(target.x, target.y, grasp_z)).reached
    grip = backend.close_gripper()
    backend.move_ee(above(target.x, target.y, 0.2))
    backend.move_ee(above(scene.zone.x, scene.zone.y, 0.2))
    backend.move_ee(above(scene.zone.x, scene.zone.y, grasp_z))
    backend.open_gripper()
    return grip


def target_error(backend, scene):
    x, y, _ = backend.object_states()[scene.target].pose.position
    return math.hypot(x - scene.zone.x, y - scene.zone.y)


def test_implements_all_four_ports(backend):
    for port in (RobotHAL, Perception, GroundTruth, FaultPort):
        assert isinstance(backend, port)


def test_initial_state(backend, scene):
    state = backend.get_state()
    assert state.ee_pose.position == HOME_POSITION
    assert state.gripper_width == MAX_GRIPPER_WIDTH
    assert state.time == 0.0
    detections = backend.detect()
    assert [d.name for d in detections] == sorted(obj.name for obj in scene.objects)
    for d in detections:
        spec = scene.object(d.name)
        assert d.pose.position == pytest.approx((spec.x, spec.y, spec.size[2] / 2))
        assert d.pose.yaw == pytest.approx(spec.yaw)


def test_pick_and_place_succeeds(backend, scene):
    grip = pick_and_place(backend, scene)
    assert grip.holding
    assert grip.width == pytest.approx(0.04)
    assert target_error(backend, scene) < scene.zone.tolerance
    resting_z = backend.object_states()[scene.target].pose.position[2]
    assert resting_z == pytest.approx(scene.object(scene.target).size[2] / 2)


def test_distractors_do_not_move(backend, scene):
    before = backend.object_states()
    pick_and_place(backend, scene)
    after = backend.object_states()
    for obj in scene.objects[1:]:
        assert after[obj.name] == before[obj.name]


def test_closing_on_nothing_holds_nothing(backend):
    result = backend.close_gripper()
    assert not result.holding
    assert result.width == 0.0


def test_grasp_misses_when_off_centre(backend, scene):
    target = scene.object(scene.target)
    backend.move_ee(above(target.x + 0.03, target.y, target.size[2] / 2))
    assert not backend.close_gripper().holding


def test_time_advances_with_distance_over_speed(backend):
    result = backend.move_ee(above(0.4, 0.0, 0.2), speed=0.1)
    assert result.duration == pytest.approx(2.0)
    assert result.state.time == pytest.approx(2.0)
    assert backend.wait(1.5).time == pytest.approx(3.5)


def test_timeout_stops_part_way(backend):
    result = backend.move_ee(above(0.4, 0.0, 0.2), speed=0.1, timeout=1.0)
    assert result.status == "timeout"
    assert result.position_error == pytest.approx(0.1)
    assert result.state.ee_pose.position == pytest.approx((0.4, 0.0, 0.3))


def test_out_of_workspace_and_unreachable_do_not_move(backend, scene):
    below_table = backend.move_ee(above(0.4, 0.0, scene.table.height - 0.05))
    assert below_table.status == "out_of_workspace"
    far_corner = backend.move_ee(above(0.75, 0.4, 0.7))
    assert far_corner.status == "unreachable"
    assert backend.get_state().ee_pose.position == HOME_POSITION
    assert backend.get_state().time == 0.0


def test_weak_grip_slips_in_transit(backend, scene):
    target = scene.object(scene.target)
    backend.move_ee(above(target.x, target.y, target.size[2] / 2))
    assert backend.close_gripper().holding
    backend.set_grip_strength(0.2)
    backend.move_ee(above(target.x, target.y, 0.2))
    x, y, z = backend.object_states()[scene.target].pose.position
    assert (x, y) == pytest.approx((target.x, target.y))
    assert z == pytest.approx(target.size[2] / 2)
    supporters = {c.body_b: c.body_a for c in backend.contacts()}
    assert supporters[scene.target] == "table"


def test_displaced_object_is_seen_at_its_new_place(backend, scene):
    backend.displace_object(scene.target, Pose.from_yaw((0.45, 0.2, 0.5), 1.0))
    detection = next(d for d in backend.detect() if d.name == scene.target)
    assert detection.pose.position[:2] == pytest.approx((0.45, 0.2))
    assert detection.pose.position[2] == pytest.approx(scene.object(scene.target).size[2] / 2)
    assert detection.pose.yaw == pytest.approx(1.0)


def test_displacing_a_held_object_releases_it(backend, scene):
    target = scene.object(scene.target)
    backend.move_ee(above(target.x, target.y, target.size[2] / 2))
    backend.close_gripper()
    backend.displace_object(scene.target, Pose.from_yaw((0.4, 0.0, 0.0), 0.0))
    backend.move_ee(above(0.5, 0.0, 0.3))
    assert backend.object_states()[scene.target].pose.position[:2] == pytest.approx((0.4, 0.0))


def test_reset_restores_everything(backend, scene):
    initial = backend.object_states()
    pick_and_place(backend, scene)
    backend.set_grip_strength(0.0)
    state = backend.reset()
    assert state.time == 0.0
    assert backend.object_states() == initial
    assert pick_and_place(backend, scene).holding
    assert target_error(backend, scene) < scene.zone.tolerance


def test_programming_errors_raise(backend):
    with pytest.raises(KeyError):
        backend.displace_object("no_such_object", Pose((0, 0, 0)))
    with pytest.raises(ValueError):
        backend.move_ee(above(0.4, 0, 0.2), speed=0)
    with pytest.raises(ValueError):
        backend.wait(-1)
    with pytest.raises(ValueError):
        backend.set_grip_strength(1.5)


def test_two_backends_on_one_scene_agree(scene):
    a, b = FakeBackend(scene), FakeBackend(scene)
    pick_and_place(a, scene)
    pick_and_place(b, scene)
    assert a.object_states() == b.object_states()
    assert a.get_state() == b.get_state()
