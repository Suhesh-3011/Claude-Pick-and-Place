"""The MuJoCo model built from a SceneSpec. Needs mujoco (pip install -e .[sim])."""

import math

import pytest

mujoco = pytest.importorskip("mujoco")
np = pytest.importorskip("numpy")

from pickplace.scene import generate_scene  # noqa: E402
from pickplace.sim import build_model, new_data  # noqa: E402
from pickplace.sim.model import (  # noqa: E402
    ARM_JOINTS,
    FINGER_OPEN,
    GRASP_SITE,
    HOME_ARM_QPOS,
    OVERVIEW_CAMERA,
    TABLE_GEOM,
    ZONE_SITE,
    geom_name,
)

pytestmark = pytest.mark.sim

SETTLE_SECONDS = 2.0
# Cylinders resting on their flat face jitter at a few tenths of a mm/s without
# going anywhere. Any "at rest" threshold has to sit above that.
REST_SPEED = 2e-3  # m/s


def body_id(model, name):
    return mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, name)


def settle(model, data, seconds=SETTLE_SECONDS):
    while data.time < seconds:
        mujoco.mj_step(model, data)


@pytest.fixture(scope="module")
def scene():
    return generate_scene(0, 6)


@pytest.fixture(scope="module")
def settled(scene):
    model = build_model(scene)
    data = new_data(model)
    settle(model, data)
    return model, data


@pytest.mark.parametrize("clutter", [0, 3, 6])
def test_model_has_the_robot_and_every_object(clutter):
    scene = generate_scene(1, clutter)
    model = build_model(scene)
    assert model.nu == 8  # seven arm joints and the gripper
    assert model.nq == 9 + 7 * (clutter + 1)  # each free object adds position and quaternion
    for obj in scene.objects:
        assert body_id(model, obj.name) >= 0
        assert model.body_mass[body_id(model, obj.name)] == pytest.approx(obj.mass)


def test_trial_starts_at_home_with_gripper_open(scene):
    model = build_model(scene)
    data = new_data(model)
    for joint, expected in zip(ARM_JOINTS, HOME_ARM_QPOS, strict=True):
        assert data.joint(joint).qpos[0] == pytest.approx(expected)
    assert data.joint("finger_joint1").qpos[0] == pytest.approx(FINGER_OPEN)
    assert data.joint("finger_joint2").qpos[0] == pytest.approx(FINGER_OPEN)


def test_grasp_site_points_straight_down_at_home(scene):
    model = build_model(scene)
    data = new_data(model)
    site = data.site(GRASP_SITE)
    approach_axis = site.xmat.reshape(3, 3)[:, 2]
    assert approach_axis == pytest.approx([0.0, 0.0, -1.0], abs=1e-3)
    assert site.xpos[2] > 0.3  # well clear of the table


def test_arm_holds_home_under_gravity(settled):
    _, data = settled
    for joint, expected in zip(ARM_JOINTS, HOME_ARM_QPOS, strict=True):
        assert data.joint(joint).qpos[0] == pytest.approx(expected, abs=0.02)


def test_objects_rest_where_the_scene_put_them(scene, settled):
    model, data = settled
    for obj in scene.objects:
        x, y, z = data.xpos[body_id(model, obj.name)]
        assert math.hypot(x - obj.x, y - obj.y) < 5e-4
        assert z == pytest.approx(scene.table.height + obj.size[2] / 2, abs=5e-4)
        velocity = np.zeros(6)
        mujoco.mj_objectVelocity(
            model, data, mujoco.mjtObj.mjOBJ_BODY, body_id(model, obj.name), velocity, 0
        )
        assert np.linalg.norm(velocity[3:]) < REST_SPEED


def test_objects_only_touch_the_table(scene, settled):
    model, data = settled
    object_geoms = {geom_name(obj.name) for obj in scene.objects}
    touching = set()
    for contact in data.contact[: data.ncon]:
        pair = {model.geom(contact.geom1).name, model.geom(contact.geom2).name}
        assert pair & object_geoms, f"unexpected contact {pair}"
        assert TABLE_GEOM in pair, f"object touching something other than the table: {pair}"
        touching |= pair & object_geoms
    assert touching == object_geoms


def test_zone_marker_and_camera_exist(scene):
    model = build_model(scene)
    data = new_data(model)
    zone = data.site(ZONE_SITE).xpos
    assert zone[:2] == pytest.approx([scene.zone.x, scene.zone.y])
    assert mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_CAMERA, OVERVIEW_CAMERA) >= 0


def test_simulation_is_deterministic(scene):
    runs = []
    for _ in range(2):
        model = build_model(scene)
        data = new_data(model)
        settle(model, data, 0.5)
        runs.append(data.qpos.copy())
    assert np.array_equal(runs[0], runs[1])


def test_unknown_colour_is_rejected(scene):
    from dataclasses import replace

    bad = replace(scene, objects=(replace(scene.objects[0], color="mauve"), *scene.objects[1:]))
    with pytest.raises(ValueError):
        build_model(bad)
