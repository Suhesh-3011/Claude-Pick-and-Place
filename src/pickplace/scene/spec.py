"""A scene described as plain data.

A ``SceneSpec`` is everything needed to build one trial: the table, the
objects, which object is the target and where it has to go. It contains no
simulator types, so it can be generated, saved to JSON and compared without
MuJoCo. Backends build their world from it.

Objects rest upright on the table, so a pose is (x, y, yaw); a backend derives
z from the table height and the object's height.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from typing import Any, Literal

SCHEMA_VERSION = 1

Shape = Literal["box", "cylinder"]


@dataclass(frozen=True)
class TableSpec:
    center_x: float
    center_y: float
    size_x: float
    size_y: float
    height: float  # z of the top surface


@dataclass(frozen=True)
class ObjectSpec:
    name: str  # unique within a scene, e.g. "red_cube"
    shape: Shape
    size: tuple[float, float, float]  # full extents; a cylinder is (diameter, diameter, height)
    color: str
    mass: float  # kg
    x: float
    y: float
    yaw: float

    @property
    def footprint_radius(self) -> float:
        """Radius of the smallest circle on the table that contains the object."""
        if self.shape == "cylinder":
            return self.size[0] / 2
        return math.hypot(self.size[0], self.size[1]) / 2


@dataclass(frozen=True)
class ZoneSpec:
    x: float
    y: float
    tolerance: float  # success means the target rests within this distance of (x, y)


@dataclass(frozen=True)
class SceneSpec:
    seed: int
    clutter: int  # number of distractor objects
    table: TableSpec
    target: str  # name of the object to move
    zone: ZoneSpec
    objects: tuple[ObjectSpec, ...]  # target first, then distractors
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        names = [obj.name for obj in self.objects]
        if len(set(names)) != len(names):
            raise ValueError(f"object names must be unique, got {names}")
        if self.target not in names:
            raise ValueError(f"target {self.target!r} is not one of the objects {names}")
        if self.clutter != len(names) - 1:
            raise ValueError(f"clutter={self.clutter} but there are {len(names) - 1} distractors")

    def object(self, name: str) -> ObjectSpec:
        for obj in self.objects:
            if obj.name == name:
                return obj
        raise KeyError(name)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json(self) -> str:
        """Canonical text form: same scene, same bytes."""
        return json.dumps(self.to_dict(), sort_keys=True, indent=2) + "\n"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SceneSpec:
        version = data.get("schema_version")
        if version != SCHEMA_VERSION:
            raise ValueError(f"unsupported scene schema version {version!r}")
        objects = tuple(
            ObjectSpec(**{**obj, "size": tuple(obj["size"])}) for obj in data["objects"]
        )
        return cls(
            seed=data["seed"],
            clutter=data["clutter"],
            table=TableSpec(**data["table"]),
            target=data["target"],
            zone=ZoneSpec(**data["zone"]),
            objects=objects,
            schema_version=version,
        )

    @classmethod
    def from_json(cls, text: str) -> SceneSpec:
        return cls.from_dict(json.loads(text))
