"""Scenes as data, and the seeded generator that produces them. No mujoco here."""

from pickplace.scene.generator import (
    DEFAULT_CONFIG,
    MAX_CLUTTER,
    SceneConfig,
    generate_scene,
)
from pickplace.scene.spec import ObjectSpec, SceneSpec, TableSpec, ZoneSpec

__all__ = [
    "DEFAULT_CONFIG",
    "MAX_CLUTTER",
    "ObjectSpec",
    "SceneConfig",
    "SceneSpec",
    "TableSpec",
    "ZoneSpec",
    "generate_scene",
]
