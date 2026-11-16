"""MuJoCo implementation of the four HAL ports.

One object implements ``RobotHAL``, ``Perception``, ``GroundTruth`` and
``FaultPort``. Code that runs a trial hands planners only the first two.

How the arm moves: ``move_ee`` draws a straight line from the current commanded
pose to the target, walks a waypoint along it with a smooth speed profile, and
at 100 Hz solves one inverse-kinematics step toward the waypoint. The result is
sent to the Panda's joint position actuators and physics does the rest. The
arm is gravity-compensated in the model, as a real Franka is by its controller.

All timing is in simulation seconds and no randomness is involved, so the same
commands on the same scene always give the same result.
"""

from __future__ import annotations

import mujoco
import numpy as np

from pickplace.hal.interface import DEFAULT_SPEED, DEFAULT_TIMEOUT
from pickplace.hal.types import (
    Contact,
    Detection,
    GripperResult,
    MotionResult,
    MotionStatus,
    ObjectState,
    Pose,
    RobotState,
    Workspace,
)
from pickplace.scene.spec import SceneSpec
from pickplace.sim import model as mdl
from pickplace.sim.ik import ArmKinematics, slerp

CONTROL_SUBSTEPS = 5  # physics steps per control update: 100 Hz at a 2 ms timestep
POSITION_TOLERANCE = 0.001  # metres, for a move to count as reached
ROTATION_TOLERANCE = 0.02  # radians
SETTLED_JOINT_SPEED = 0.02  # rad/s, the arm must also have stopped
ANGULAR_SPEED = 1.5  # rad/s average, paces moves that are mostly a rotation
MIN_MOVE_TIME = 0.2  # seconds, so tiny moves are still smooth

GRIPPER_TIMEOUT = 2.0  # seconds
GRIPPER_MIN_TIME = 0.3
GRIPPER_SETTLED_SPEED = 2e-4  # m/s finger speed
HOLDING_MIN_WIDTH = 0.005  # fingers that stop wider apart than this are holding something
MAX_REACH_MARGIN = 0.75  # workspace height above the table


def _smooth(fraction: float) -> float:
    """Minimum-jerk profile: starts and ends with zero speed and acceleration."""
    f = min(max(fraction, 0.0), 1.0)
    return f * f * f * (10 - 15 * f + 6 * f * f)


class MuJoCoBackend:
    def __init__(self, scene: SceneSpec, workspace: Workspace | None = None) -> None:
        self._scene = scene
        self.model = mdl.build_model(scene)
        self.data = mujoco.MjData(self.model)
        m = self.model
        floor = scene.table.height
        self.workspace = workspace or Workspace(
            x=(0.2, 0.75), y=(-0.45, 0.45), z=(floor + 0.005, floor + MAX_REACH_MARGIN)
        )

        def ident(kind: mujoco.mjtObj, name: str) -> int:
            found = mujoco.mj_name2id(m, kind, name)
            if found < 0:
                raise KeyError(name)
            return found

        self._key = ident(mujoco.mjtObj.mjOBJ_KEY, mdl.HOME_KEY)
        self._site = ident(mujoco.mjtObj.mjOBJ_SITE, mdl.GRASP_SITE)
        arm_joints = [ident(mujoco.mjtObj.mjOBJ_JOINT, name) for name in mdl.ARM_JOINTS]
        finger_joints = [ident(mujoco.mjtObj.mjOBJ_JOINT, name) for name in mdl.FINGER_JOINTS]
        self._arm_qpos = np.array([m.jnt_qposadr[j] for j in arm_joints])
        self._arm_dofs = np.array([m.jnt_dofadr[j] for j in arm_joints])
        self._finger_qpos = np.array([m.jnt_qposadr[j] for j in finger_joints])
        self._finger_dofs = np.array([m.jnt_dofadr[j] for j in finger_joints])
        self._arm_ctrl = np.array(
            [ident(mujoco.mjtObj.mjOBJ_ACTUATOR, name) for name in mdl.ARM_ACTUATORS]
        )
        self._grip_ctrl_id = ident(mujoco.mjtObj.mjOBJ_ACTUATOR, mdl.GRIPPER_ACTUATOR)
        self._nominal_gain = m.actuator_gainprm[self._grip_ctrl_id].copy()
        self._nominal_bias = m.actuator_biasprm[self._grip_ctrl_id].copy()

        self._bodies = {
            obj.name: ident(mujoco.mjtObj.mjOBJ_BODY, obj.name) for obj in scene.objects
        }
        self._object_qpos = {
            obj.name: m.jnt_qposadr[ident(mujoco.mjtObj.mjOBJ_JOINT, mdl.joint_name(obj.name))]
            for obj in scene.objects
        }
        self._object_dofs = {
            obj.name: m.jnt_dofadr[ident(mujoco.mjtObj.mjOBJ_JOINT, mdl.joint_name(obj.name))]
            for obj in scene.objects
        }
        self._geom_label = [self._label_for_geom(g) for g in range(m.ngeom)]

        self._kin = ArmKinematics(m, mdl.GRASP_SITE, mdl.ARM_JOINTS, mdl.HOME_ARM_QPOS)
        self.reset()

    # ----- RobotHAL -----

    def reset(self) -> RobotState:
        m, d = self.model, self.data
        m.actuator_gainprm[self._grip_ctrl_id] = self._nominal_gain
        m.actuator_biasprm[self._grip_ctrl_id] = self._nominal_bias
        mujoco.mj_resetDataKeyframe(m, d, self._key)
        self._q_cmd = np.array(mdl.HOME_ARM_QPOS, dtype=float)
        self._grip_cmd = mdl.GRIPPER_CTRL_OPEN
        mujoco.mj_forward(m, d)
        return self.get_state()

    def get_state(self) -> RobotState:
        d = self.data
        return RobotState(
            ee_pose=self._ee_pose(),
            gripper_width=self._gripper_width(),
            joint_positions=tuple(float(v) for v in d.qpos[self._arm_qpos]),
            time=float(d.time),
        )

    def move_ee(
        self, target: Pose, *, speed: float = DEFAULT_SPEED, timeout: float = DEFAULT_TIMEOUT
    ) -> MotionResult:
        if speed <= 0 or timeout <= 0:
            raise ValueError("speed and timeout must be positive")
        goal_pos = np.array(target.position)
        goal_quat = np.array(target.quaternion)

        if not self.workspace.contains(target.position):
            return self._motion_result("out_of_workspace", target, 0.0)
        _, solvable = self._kin.solve(self._q_cmd, goal_pos, goal_quat)
        if not solvable:
            return self._motion_result("unreachable", target, 0.0)

        start_pos, start_quat = self._kin.pose(self._q_cmd)
        distance = float(np.linalg.norm(goal_pos - start_pos))
        angle = 2.0 * float(np.arccos(min(1.0, abs(float(np.dot(start_quat, goal_quat))))))
        move_time = max(distance / speed, angle / ANGULAR_SPEED, MIN_MOVE_TIME)

        d = self.data
        start_time = d.time
        control_dt = self.model.opt.timestep * CONTROL_SUBSTEPS
        status: MotionStatus = "timeout"
        while d.time - start_time < timeout - 1e-9:
            fraction = (d.time - start_time + control_dt) / move_time
            blend = _smooth(fraction)
            waypoint_pos = start_pos + blend * (goal_pos - start_pos)
            waypoint_quat = slerp(start_quat, goal_quat, blend)
            self._q_cmd, _, _ = self._kin.step(self._q_cmd, waypoint_pos, waypoint_quat)
            self._advance()
            if fraction >= 1.0 and self._has_arrived(target):
                status = "reached"
                break

        if status == "timeout":
            # Stop pushing: hold wherever the arm actually is.
            self._q_cmd = np.clip(d.qpos[self._arm_qpos], self._kin.lower, self._kin.upper)
        return self._motion_result(status, target, float(d.time - start_time))

    def open_gripper(self) -> GripperResult:
        self._drive_gripper(mdl.GRIPPER_CTRL_OPEN)
        return GripperResult(width=self._gripper_width(), holding=False, state=self.get_state())

    def close_gripper(self) -> GripperResult:
        self._drive_gripper(mdl.GRIPPER_CTRL_CLOSED)
        width = self._gripper_width()
        return GripperResult(width=width, holding=width > HOLDING_MIN_WIDTH, state=self.get_state())

    def wait(self, seconds: float) -> RobotState:
        if seconds < 0:
            raise ValueError("seconds must not be negative")
        end = self.data.time + seconds
        while self.data.time < end - 1e-9:
            self._advance()
        return self.get_state()

    # ----- Perception -----

    def detect(self) -> list[Detection]:
        """Oracle perception: the simulator's true poses."""
        return [
            Detection(
                name=name,
                pose=self._body_pose(name),
                size=self._scene.object(name).size,
                shape=self._scene.object(name).shape,
            )
            for name in sorted(self._bodies)
        ]

    # ----- GroundTruth -----

    def object_states(self) -> dict[str, ObjectState]:
        states = {}
        velocity = np.zeros(6)
        for name in sorted(self._bodies):
            mujoco.mj_objectVelocity(
                self.model, self.data, mujoco.mjtObj.mjOBJ_BODY, self._bodies[name], velocity, 0
            )
            states[name] = ObjectState(
                pose=self._body_pose(name),
                linear_speed=float(np.linalg.norm(velocity[3:])),
                angular_speed=float(np.linalg.norm(velocity[:3])),
            )
        return states

    def contacts(self) -> list[Contact]:
        """Total normal force between each pair of touching bodies."""
        m, d = self.model, self.data
        totals: dict[tuple[str, str], float] = {}
        wrench = np.zeros(6)
        for index in range(d.ncon):
            contact = d.contact[index]
            a, b = sorted((self._geom_label[contact.geom1], self._geom_label[contact.geom2]))
            if a == b:
                continue
            mujoco.mj_contactForce(m, d, index, wrench)
            totals[(a, b)] = totals.get((a, b), 0.0) + abs(float(wrench[0]))
        return [Contact(a, b, force) for (a, b), force in sorted(totals.items())]

    # ----- FaultPort -----

    def displace_object(self, name: str, pose: Pose) -> None:
        qpos = self._object_qpos[name]  # KeyError for an unknown name is intended
        dofs = self._object_dofs[name]
        self.data.qpos[qpos : qpos + 3] = pose.position
        self.data.qpos[qpos + 3 : qpos + 7] = pose.quaternion
        self.data.qvel[dofs : dofs + 6] = 0.0
        mujoco.mj_forward(self.model, self.data)

    def set_grip_strength(self, scale: float) -> None:
        if not 0.0 <= scale <= 1.0:
            raise ValueError("grip strength scale must be between 0 and 1")
        self.model.actuator_gainprm[self._grip_ctrl_id] = self._nominal_gain * scale
        self.model.actuator_biasprm[self._grip_ctrl_id] = self._nominal_bias * scale

    # ----- internals -----

    def _advance(self) -> None:
        """Apply the current commands and run one control period of physics."""
        d = self.data
        d.ctrl[self._arm_ctrl] = self._q_cmd
        d.ctrl[self._grip_ctrl_id] = self._grip_cmd
        for _ in range(CONTROL_SUBSTEPS):
            mujoco.mj_step(self.model, d)

    def _drive_gripper(self, command: float) -> None:
        d = self.data
        self._grip_cmd = command
        start = d.time
        while d.time - start < GRIPPER_TIMEOUT - 1e-9:
            self._advance()
            stopped = np.abs(d.qvel[self._finger_dofs]).max() < GRIPPER_SETTLED_SPEED
            if stopped and d.time - start >= GRIPPER_MIN_TIME:
                break

    def _has_arrived(self, target: Pose) -> bool:
        pose = self._ee_pose()
        return (
            pose.distance_to(target) < POSITION_TOLERANCE
            and pose.angle_to(target) < ROTATION_TOLERANCE
            and np.abs(self.data.qvel[self._arm_dofs]).max() < SETTLED_JOINT_SPEED
        )

    def _ee_pose(self) -> Pose:
        quat = np.zeros(4)
        mujoco.mju_mat2Quat(quat, self.data.site_xmat[self._site])
        return Pose(self.data.site_xpos[self._site], quat / np.linalg.norm(quat))

    def _body_pose(self, name: str) -> Pose:
        body = self._bodies[name]
        quat = self.data.xquat[body]
        return Pose(self.data.xpos[body], quat / np.linalg.norm(quat))

    def _gripper_width(self) -> float:
        return float(self.data.qpos[self._finger_qpos].sum())

    def _label_for_geom(self, geom: int) -> str:
        """Name contacts by body, except world geoms, which use their own name."""
        body = self.model.geom_bodyid[geom]
        if body == 0:
            return self.model.geom(geom).name or "world"
        return self.model.body(body).name

    def _motion_result(self, status: MotionStatus, target: Pose, duration: float) -> MotionResult:
        pose = self._ee_pose()
        return MotionResult(
            status=status,
            state=self.get_state(),
            position_error=pose.distance_to(target),
            rotation_error=pose.angle_to(target),
            duration=duration,
        )
