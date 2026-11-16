"""MuJoCo backend. This is the only package allowed to import mujoco."""

from pickplace.sim.model import build_model, build_spec, new_data

__all__ = ["build_model", "build_spec", "new_data"]
