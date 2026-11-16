"""The MuJoCo backend behind the four HAL ports. Needs mujoco (pip install -e .[sim]).

The scripted pick-and-place here is a smoke test of the backend. It is not one
of the baselines and its numbers are not experimental results.
"""

import math

import pytest

pytest.importorskip("mujoco")

from pickplace.hal import FaultPort, GroundTruth, Perception, Pose, RobotHAL  # noqa: E402
from pickplace.scene import generate_scene  # noqa: E402
from pickplace.sim.backend import POSITION_TOLERANCE, MuJoCoBackend  # noqa: E402

pytestmark = pytest.mark.sim

HOVER = 0.15  # metres above the table
REST_SPEED = 2e-3  # m/s, above the jitter of a cylinder resting on its face


def grasp_yaw(obj):
    """Gripper yaw that closes the fingers on two parallel faces, staying near home."""
    if obj.shape == "cylinder":
        return math.pi / 2
    yaw = obj.yaw
    while yaw - math.pi / 2 > math.pi / 4:
        yaw -= math.pi / 2
    while yaw - math.pi / 2 < -math.pi / 4:
        yaw += math.pi / 2
    return yaw


def grasp_target(backend, scene, lift=True):
    """Move over the target, descend, close. Returns the gripper result."""
    target = scene.object(scene.target)
    yaw = grasp_yaw(target)
    centre = scene.table.height + target.size[2] / 2
    assert backend.move_ee(Pose.top_down((target.x, target.y, HOVER), yaw)).reached
    assert backend.move_ee(Pose.top_down((target.x, target.y, centre), yaw), speed=0.1).reached
    grip = backend.close_gripper()
    if lift:
        backend.move_ee(Pose.top_down((target.x, target.y, HOVER), yaw), speed=0.1)
    return grip


def pick_and_place(backend, scene):
    target = scene.object(scene.target)
    yaw = grasp_yaw(target)
    release = scene.table.height + target.size[2] / 2 + 0.002
    grip = grasp_target(backend, scene)
    zone = scene.zone
    assert backend.move_ee(Pose.top_down((zone.x, zone.y, HOVER), yaw)).reached
    assert backend.move_ee(Pose.top_down((zone.x, zone.y, release), yaw), speed=0.1).reached
    backend.open_gripper()
    assert backend.move_ee(Pose.top_down((zone.x, zone.y, HOVER), yaw)).reached
    backend.wait(1.0)
    return grip


def placement_error(backend, scene):
    x, y, _ = backend.object_states()[scene.target].pose.position
    return math.hypot(x - scene.zone.x, y - scene.zone.y)


@pytest.fixture
def scene():
    return generate_scene(0, 3)


@pytest.fixture
def backend(scene):
    return MuJoCoBackend(scene)


def test_implements_all_four_ports(backend):
    for port in (RobotHAL, Perception, GroundTruth, FaultPort):
        assert isinstance(backend, port)


def test_initial_state(backend, scene):
    state = backend.get_state()
    assert state.time == 0.0
    assert state.gripper_width == pytest.approx(0.08, abs=1e-4)
    assert len(state.joint_positions) == 7
    assert state.ee_pose.angle_to(Pose.top_down((0, 0, 0), math.pi / 2)) < 1e-3
    assert state.ee_pose.position[2] > 0.3


def test_arm_does_not_sag_while_waiting(backend):
    before = backend.get_state().ee_pose
    after = backend.wait(2.0).ee_pose
    assert before.distance_to(after) < 1e-4


def test_detection_is_sorted_and_matches_the_scene(backend, scene):
    backend.wait(0.5)
    detections = backend.detect()
    assert [d.name for d in detections] == sorted(obj.name for obj in scene.objects)
    for d in detections:
        spec = scene.object(d.name)
        assert d.size == spec.size
        assert d.pose.position[:2] == pytest.approx((spec.x, spec.y), abs=5e-4)
        assert d.pose.position[2] == pytest.approx(spec.size[2] / 2, abs=5e-4)


def test_move_reaches_the_target_pose(backend):
    target = Pose.top_down((0.45, 0.2, 0.25), 0.3)
    result = backend.move_ee(target)
    assert result.status == "reached"
    assert result.position_error < POSITION_TOLERANCE
    assert result.rotation_error < 0.02
    assert result.state.ee_pose.distance_to(target) == pytest.approx(result.position_error)
    assert result.state.time == pytest.approx(result.duration)
    assert 0.5 < result.duration < 5.0


def test_slower_moves_take_longer(scene):
    target = Pose.top_down((0.45, 0.2, 0.25), math.pi / 2)
    fast = MuJoCoBackend(scene).move_ee(target, speed=0.4)
    slow = MuJoCoBackend(scene).move_ee(target, speed=0.1)
    assert fast.reached and slow.reached
    assert slow.duration > 2 * fast.duration


def test_out_of_workspace_and_unreachable_do_not_move(backend, scene):
    start = backend.get_state()
    below = backend.move_ee(Pose.top_down((0.5, 0.0, scene.table.height - 0.05)))
    assert below.status == "out_of_workspace"
    far = backend.move_ee(Pose.top_down((0.75, 0.45, 0.75)))
    assert far.status == "unreachable"
    assert backend.get_state() == start


def test_timeout_when_the_move_is_too_slow(backend):
    target = Pose.top_down((0.45, 0.2, 0.25), math.pi / 2)
    result = backend.move_ee(target, speed=0.05, timeout=1.0)
    assert result.status == "timeout"
    assert result.duration == pytest.approx(1.0, abs=0.011)
    assert result.position_error > 0.05


def test_pushing_into_the_table_times_out(backend, scene):
    blocked = Pose.top_down((0.5, 0.0, scene.table.height + 0.006), math.pi / 2)
    result = backend.move_ee(blocked, speed=0.1, timeout=6.0)
    assert result.status == "timeout"
    assert result.position_error > POSITION_TOLERANCE
    table_contacts = [c for c in backend.contacts() if "finger" in c.body_a + c.body_b]
    assert table_contacts, "the referee should see the fingers touching the table"
    # The arm relaxes afterwards and can move away again.
    assert backend.move_ee(Pose.top_down((0.5, 0.0, 0.2), math.pi / 2)).reached


def test_closing_on_nothing_holds_nothing(backend):
    closed = backend.close_gripper()
    assert not closed.holding
    assert closed.width < 0.002
    opened = backend.open_gripper()
    assert opened.width == pytest.approx(0.08, abs=1e-3)


def test_grasp_reports_holding_and_the_object_width(backend, scene):
    grip = grasp_target(backend, scene)
    target = scene.object(scene.target)
    assert grip.holding
    assert grip.width == pytest.approx(min(target.size[0], target.size[1]), abs=0.003)
    lifted = backend.object_states()[scene.target].pose.position[2]
    assert lifted > scene.table.height + 0.1
    contacts = backend.contacts()
    pairs = {(c.body_a, c.body_b) for c in contacts}
    assert not any("table" in (a, b) and scene.target in (a, b) for a, b in pairs)
    squeeze = [
        c.force
        for c in contacts
        if scene.target in (c.body_a, c.body_b) and "finger" in c.body_a + c.body_b
    ]
    assert len(squeeze) == 2, "both fingers should be touching the target"
    assert all(5.0 < force < 30.0 for force in squeeze)  # about 10 N per finger


@pytest.mark.parametrize("clutter", [0, 6])
@pytest.mark.parametrize("seed", [0, 1, 2, 3])
def test_scripted_pick_and_place(seed, clutter):
    scene = generate_scene(seed, clutter)
    backend = MuJoCoBackend(scene)
    assert pick_and_place(backend, scene).holding
    assert placement_error(backend, scene) < scene.zone.tolerance
    state = backend.object_states()[scene.target]
    assert state.linear_speed < REST_SPEED
    assert state.pose.position[2] == pytest.approx(
        scene.table.height + scene.object(scene.target).size[2] / 2, abs=1e-3
    )


def test_no_grip_strength_means_the_object_stays_behind(backend, scene):
    grip = grasp_target(backend, scene, lift=False)
    assert grip.holding
    backend.set_grip_strength(0.0)
    target = scene.object(scene.target)
    backend.move_ee(Pose.top_down((target.x, target.y, HOVER), grasp_yaw(target)), speed=0.1)
    backend.wait(0.5)
    height = backend.object_states()[scene.target].pose.position[2]
    assert height < scene.table.height + target.size[2]


def test_displaced_object_is_detected_at_its_new_place(backend, scene):
    target = scene.object(scene.target)
    new_pose = Pose.from_yaw((0.4, 0.3, scene.table.height + target.size[2] / 2), 0.5)
    backend.displace_object(scene.target, new_pose)
    backend.wait(0.5)
    detection = next(d for d in backend.detect() if d.name == scene.target)
    assert detection.pose.distance_to(new_pose) < 1e-3
    assert detection.pose.yaw == pytest.approx(0.5, abs=0.01)
    assert backend.object_states()[scene.target].linear_speed < REST_SPEED


def test_reset_restores_the_trial(backend, scene):
    backend.wait(0.2)
    pick_and_place(backend, scene)
    backend.set_grip_strength(0.0)
    state = backend.reset()
    assert state.time == 0.0
    assert state.gripper_width == pytest.approx(0.08, abs=1e-4)
    for name, obj_state in backend.object_states().items():
        spec = scene.object(name)
        assert obj_state.pose.position[:2] == pytest.approx((spec.x, spec.y), abs=1e-6)
    assert pick_and_place(backend, scene).holding
    assert placement_error(backend, scene) < scene.zone.tolerance


def test_same_commands_give_identical_results(scene):
    outcomes = []
    for _ in range(2):
        backend = MuJoCoBackend(scene)
        pick_and_place(backend, scene)
        outcomes.append((backend.get_state(), backend.object_states()))
    assert outcomes[0] == outcomes[1]


def test_reset_then_repeat_matches_a_fresh_backend(scene):
    fresh = MuJoCoBackend(scene)
    pick_and_place(fresh, scene)
    reused = MuJoCoBackend(scene)
    pick_and_place(reused, scene)
    reused.reset()
    pick_and_place(reused, scene)
    assert reused.object_states() == fresh.object_states()


def test_programming_errors_raise(backend):
    with pytest.raises(KeyError):
        backend.displace_object("no_such_object", Pose((0, 0, 0)))
    with pytest.raises(ValueError):
        backend.move_ee(Pose.top_down((0.5, 0, 0.2)), speed=0)
    with pytest.raises(ValueError):
        backend.wait(-1)
    with pytest.raises(ValueError):
        backend.set_grip_strength(1.5)
