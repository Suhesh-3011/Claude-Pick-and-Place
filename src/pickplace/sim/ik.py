"""Inverse kinematics for the arm: damped least squares on the grasp site.

Works on a private copy of the simulation state, so solving never disturbs the
running simulation. Only the seven arm joints are moved; the task is the full
six-dimensional pose (position and orientation) of the grasp site, which
leaves one redundant degree of freedom. That spare freedom is used to stay
close to the home posture, which keeps the elbow from drifting over a trial.
"""

from __future__ import annotations

from collections.abc import Sequence

import mujoco
import numpy as np

DAMPING = 0.05  # larger is more stable near singularities and less exact per step
POSTURE_GAIN = 0.05  # pull toward the home posture in the null space
MAX_JOINT_STEP = 0.15  # radians per iteration
SOLVE_ITERATIONS = 200
SOLVE_POSITION_TOLERANCE = 1e-4  # metres
SOLVE_ROTATION_TOLERANCE = 1e-3  # radians


def slerp(a: np.ndarray, b: np.ndarray, fraction: float) -> np.ndarray:
    """Spherical interpolation between unit quaternions, along the shorter arc."""
    dot = float(np.dot(a, b))
    if dot < 0.0:
        b, dot = -b, -dot
    if dot > 0.9995:
        out = a + fraction * (b - a)
    else:
        theta = np.arccos(dot)
        out = (np.sin((1 - fraction) * theta) * a + np.sin(fraction * theta) * b) / np.sin(theta)
    return out / np.linalg.norm(out)


class ArmKinematics:
    def __init__(
        self,
        model: mujoco.MjModel,
        site: str,
        joints: Sequence[str],
        posture: Sequence[float],
    ) -> None:
        self._model = model
        self._data = mujoco.MjData(model)
        self._site = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_SITE, site)
        joint_ids = [mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, name) for name in joints]
        self._qpos = np.array([model.jnt_qposadr[j] for j in joint_ids])
        self._dofs = np.array([model.jnt_dofadr[j] for j in joint_ids])
        self.lower = np.array([model.jnt_range[j, 0] for j in joint_ids])
        self.upper = np.array([model.jnt_range[j, 1] for j in joint_ids])
        self._posture = np.asarray(posture, dtype=float)
        self._jac_pos = np.zeros((3, model.nv))
        self._jac_rot = np.zeros((3, model.nv))

    def _update(self, q: np.ndarray) -> None:
        self._data.qpos[self._qpos] = q
        mujoco.mj_kinematics(self._model, self._data)
        mujoco.mj_comPos(self._model, self._data)

    def _site_pose(self) -> tuple[np.ndarray, np.ndarray]:
        quat = np.zeros(4)
        mujoco.mju_mat2Quat(quat, self._data.site_xmat[self._site])
        return self._data.site_xpos[self._site].copy(), quat

    def pose(self, q: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Position and quaternion of the grasp site at joint angles ``q``."""
        self._update(q)
        return self._site_pose()

    def step(
        self, q: np.ndarray, position: np.ndarray, quaternion: np.ndarray
    ) -> tuple[np.ndarray, float, float]:
        """One damped-least-squares step toward the target pose.

        Returns the new joint angles and the position and rotation error
        (metres, radians) measured before the step.
        """
        self._update(q)
        site_pos, site_quat = self._site_pose()

        error = np.zeros(6)
        error[:3] = position - site_pos
        inverse, difference = np.zeros(4), np.zeros(4)
        mujoco.mju_negQuat(inverse, site_quat)
        mujoco.mju_mulQuat(difference, quaternion, inverse)
        mujoco.mju_quat2Vel(error[3:], difference, 1.0)

        mujoco.mj_jacSite(self._model, self._data, self._jac_pos, self._jac_rot, self._site)
        jac = np.vstack([self._jac_pos[:, self._dofs], self._jac_rot[:, self._dofs]])
        gram_inverse = np.linalg.inv(jac @ jac.T + DAMPING**2 * np.eye(6))
        pseudo_inverse = jac.T @ gram_inverse

        dq = pseudo_inverse @ error
        # The posture term must not disturb the task, so project it with the exact
        # pseudo-inverse. The damped one leaks and leaves a steady error of ~0.5 mm.
        null_space = np.eye(len(q)) - np.linalg.pinv(jac) @ jac
        dq += null_space @ (POSTURE_GAIN * (self._posture - q))

        largest = np.abs(dq).max()
        if largest > MAX_JOINT_STEP:
            dq *= MAX_JOINT_STEP / largest
        new_q = np.clip(q + dq, self.lower, self.upper)
        return new_q, float(np.linalg.norm(error[:3])), float(np.linalg.norm(error[3:]))

    def solve(
        self, q_start: np.ndarray, position: np.ndarray, quaternion: np.ndarray
    ) -> tuple[np.ndarray, bool]:
        """Iterate from ``q_start`` to the target. Returns (joint angles, reached)."""
        q = np.array(q_start, dtype=float)
        for _ in range(SOLVE_ITERATIONS):
            q, pos_error, rot_error = self.step(q, position, quaternion)
            if pos_error < SOLVE_POSITION_TOLERANCE and rot_error < SOLVE_ROTATION_TOLERANCE:
                return q, True
        return q, False
