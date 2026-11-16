"""Build the MuJoCo model for one scene.

Takes a ``SceneSpec`` (plain data) and returns a compiled model containing the
Franka Panda, a table, the scene's objects, a marker for the target zone,
lights and a camera. The Panda description is loaded unmodified from the
Menagerie folder under ``assets``; everything else is added here in code.

World frame: origin at the robot base, z up. The table top is at
``scene.table.height`` and the floor ``FLOOR_DROP`` below it.
"""

from __future__ import annotations

import math
from pathlib import Path

import mujoco
import numpy as np

from pickplace.scene.spec import ObjectSpec, SceneSpec

PANDA_XML = Path(__file__).parent / "assets" / "franka_emika_panda" / "panda.xml"

ARM_JOINTS = tuple(f"joint{i}" for i in range(1, 8))
FINGER_JOINTS = ("finger_joint1", "finger_joint2")
HOME_ARM_QPOS = (0.0, 0.0, 0.0, -1.57079, 0.0, 1.57079, -0.7853)
ARM_ACTUATORS = tuple(f"actuator{i}" for i in range(1, 8))
GRIPPER_ACTUATOR = "actuator8"
ROBOT_BODIES = (*(f"link{i}" for i in range(1, 8)), "hand", "left_finger", "right_finger")
FINGER_OPEN = 0.04  # metres of travel per finger
GRIPPER_CTRL_OPEN = 255.0
GRIPPER_CTRL_CLOSED = 0.0

HOME_KEY = "home"
GRASP_SITE = "grasp"  # midway between the fingertip pads
ZONE_SITE = "zone"
TABLE_GEOM = "table"
FLOOR_GEOM = "floor"
OVERVIEW_CAMERA = "overview"

CAMERA_EYE = (1.55, -1.05, 1.05)
CAMERA_TARGET = (0.38, 0.0, 0.28)

GRASP_SITE_OFFSET = 0.103  # hand frame to fingertip pad centre, metres
TABLE_THICKNESS = 0.05
FLOOR_DROP = 0.75

# Contact settings for grasping. Tunable until the Nov 24 checkpoint.
OBJECT_FRICTION = (1.0, 0.005, 0.0001)
OBJECT_CONDIM = 4
IMPRATIO = 10.0
# The Menagerie gripper squeezes a 4 cm object with about 1 N per finger, which
# drops it in a fast move. A real Franka hand grips with tens of newtons, so the
# gripper actuator's gains are multiplied by this factor (about 10 N per finger).
GRIP_GAIN_SCALE = 10.0

COLOR_RGBA = {
    "red": (0.84, 0.15, 0.16, 1.0),
    "green": (0.17, 0.63, 0.17, 1.0),
    "blue": (0.12, 0.47, 0.71, 1.0),
    "yellow": (0.95, 0.85, 0.10, 1.0),
    "orange": (1.00, 0.50, 0.05, 1.0),
    "purple": (0.58, 0.40, 0.74, 1.0),
}


def geom_name(object_name: str) -> str:
    return f"{object_name}_geom"


def joint_name(object_name: str) -> str:
    return f"{object_name}_joint"


def _yaw_quat(yaw: float) -> list[float]:
    return [math.cos(yaw / 2), 0.0, 0.0, math.sin(yaw / 2)]


def _look_at_quat(eye: tuple[float, float, float], target: tuple[float, float, float]) -> list:
    """Orientation of a camera at ``eye`` looking at ``target`` with world z up."""
    forward = np.asarray(target, dtype=float) - np.asarray(eye, dtype=float)
    forward /= np.linalg.norm(forward)
    right = np.cross(forward, [0.0, 0.0, 1.0])
    right /= np.linalg.norm(right)
    up = np.cross(right, forward)
    rotation = np.column_stack([right, up, -forward])  # a MuJoCo camera looks along -z
    quat = np.zeros(4)
    mujoco.mju_mat2Quat(quat, rotation.flatten())
    return quat.tolist()


def _object_position(scene: SceneSpec, obj: ObjectSpec) -> list[float]:
    return [obj.x, obj.y, scene.table.height + obj.size[2] / 2]


def _add_object(spec: mujoco.MjSpec, scene: SceneSpec, obj: ObjectSpec) -> None:
    if obj.color not in COLOR_RGBA:
        raise ValueError(f"unknown colour {obj.color!r} for {obj.name}")
    body = spec.worldbody.add_body(
        name=obj.name, pos=_object_position(scene, obj), quat=_yaw_quat(obj.yaw)
    )
    body.add_freejoint(name=joint_name(obj.name))
    if obj.shape == "box":
        geom_type = mujoco.mjtGeom.mjGEOM_BOX
        size = [obj.size[0] / 2, obj.size[1] / 2, obj.size[2] / 2]
    elif obj.shape == "cylinder":
        geom_type = mujoco.mjtGeom.mjGEOM_CYLINDER
        size = [obj.size[0] / 2, obj.size[2] / 2, 0.0]
    else:
        raise ValueError(f"unknown shape {obj.shape!r} for {obj.name}")
    body.add_geom(
        name=geom_name(obj.name),
        type=geom_type,
        size=size,
        mass=obj.mass,
        rgba=list(COLOR_RGBA[obj.color]),
        friction=list(OBJECT_FRICTION),
        condim=OBJECT_CONDIM,
    )


def build_spec(scene: SceneSpec) -> mujoco.MjSpec:
    """The editable model description for ``scene``, before compilation."""
    spec = mujoco.MjSpec.from_file(str(PANDA_XML))
    spec.modelname = f"pickplace_seed{scene.seed}_clutter{scene.clutter}"
    spec.option.cone = mujoco.mjtCone.mjCONE_ELLIPTIC
    spec.option.impratio = IMPRATIO

    # The Panda file's keyframe only covers the robot's own joints. Replace it
    # below with one that also places every object.
    for key in list(spec.keys):
        spec.delete(key)

    # Rendering only: off-screen buffer size, sky and lights. No effect on physics.
    spec.visual.global_.offwidth = 1280
    spec.visual.global_.offheight = 720
    spec.visual.headlight.ambient = [0.35, 0.35, 0.35]
    spec.visual.headlight.diffuse = [0.5, 0.5, 0.5]
    spec.add_texture(
        name="sky",
        type=mujoco.mjtTexture.mjTEXTURE_SKYBOX,
        builtin=mujoco.mjtBuiltin.mjBUILTIN_GRADIENT,
        rgb1=[0.85, 0.89, 0.93],
        rgb2=[0.55, 0.62, 0.70],
        width=256,
        height=1536,
    )

    world = spec.worldbody
    table = scene.table
    world.add_light(pos=[0.5, 0.0, 2.0], dir=[0.0, 0.0, -1.0])
    world.add_light(pos=[-0.5, -1.0, 2.0], dir=[0.4, 0.5, -0.8])
    world.add_geom(
        name=FLOOR_GEOM,
        type=mujoco.mjtGeom.mjGEOM_PLANE,
        size=[0.0, 0.0, 0.05],
        pos=[0.0, 0.0, table.height - FLOOR_DROP],
        rgba=[0.25, 0.27, 0.30, 1.0],
    )
    world.add_geom(
        name=TABLE_GEOM,
        type=mujoco.mjtGeom.mjGEOM_BOX,
        size=[table.size_x / 2, table.size_y / 2, TABLE_THICKNESS / 2],
        pos=[table.center_x, table.center_y, table.height - TABLE_THICKNESS / 2],
        rgba=[0.78, 0.72, 0.62, 1.0],
        friction=list(OBJECT_FRICTION),
    )
    world.add_site(
        name=ZONE_SITE,
        type=mujoco.mjtGeom.mjGEOM_CYLINDER,
        size=[scene.zone.tolerance, 0.0005, 0.0],
        pos=[scene.zone.x, scene.zone.y, table.height + 0.0005],
        rgba=[0.1, 0.8, 0.3, 0.6],
    )
    world.add_camera(
        name=OVERVIEW_CAMERA,
        pos=list(CAMERA_EYE),
        quat=_look_at_quat(CAMERA_EYE, CAMERA_TARGET),
    )
    # A real Franka's controller cancels the arm's own weight. Do the same here,
    # otherwise the position-controlled joints sag by a few millimetres.
    for name in ROBOT_BODIES:
        spec.body(name).gravcomp = 1.0
    gripper = spec.actuator(GRIPPER_ACTUATOR)
    gainprm, biasprm = gripper.gainprm.copy(), gripper.biasprm.copy()
    gainprm[0] *= GRIP_GAIN_SCALE
    biasprm[1:3] *= GRIP_GAIN_SCALE
    gripper.gainprm, gripper.biasprm = gainprm, biasprm
    spec.body("hand").add_site(
        name=GRASP_SITE, pos=[0.0, 0.0, GRASP_SITE_OFFSET], size=[0.004, 0.0, 0.0], group=4
    )

    for obj in scene.objects:
        _add_object(spec, scene, obj)

    qpos = [*HOME_ARM_QPOS, FINGER_OPEN, FINGER_OPEN]
    for obj in scene.objects:
        qpos += [*_object_position(scene, obj), *_yaw_quat(obj.yaw)]
    spec.add_key(name=HOME_KEY, qpos=qpos, ctrl=[*HOME_ARM_QPOS, GRIPPER_CTRL_OPEN])
    return spec


def build_model(scene: SceneSpec) -> mujoco.MjModel:
    """Compiled MuJoCo model for ``scene``. Reset to the ``home`` keyframe to start a trial."""
    return build_spec(scene).compile()


def new_data(model: mujoco.MjModel) -> mujoco.MjData:
    """Simulation state at the start of a trial: robot at home, objects where the scene put them."""
    data = mujoco.MjData(model)
    key_id = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_KEY, HOME_KEY)
    mujoco.mj_resetDataKeyframe(model, data, key_id)
    mujoco.mj_forward(model, data)
    return data
