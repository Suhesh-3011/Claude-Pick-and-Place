"""Seeded scene generation.

``generate_scene(seed, clutter)`` is a pure function of its arguments. Three
properties matter for the experiments and are covered by tests:

* Same inputs give a byte-identical scene.
* For one seed, the target and the zone are the same at every clutter level.
* Scenes are nested: the distractors at clutter 3 are the first three
  distractors at clutter 6, in the same places.

So moving from clutter 0 to 6 on a seed only ever adds objects, which makes
the clutter comparison a paired one.

Only ``random.Random.random()`` is used, because its output for a given
integer seed is guaranteed stable across Python versions. Experiment scenes
are also frozen to JSON at pre-registration, so results do not depend on this
code staying unchanged.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from pickplace.scene.spec import ObjectSpec, SceneSpec, Shape, TableSpec, ZoneSpec

COLORS = ("red", "green", "blue", "yellow", "orange", "purple")

# kind -> (shape, full extents in metres, mass in kg). Sized for a Panda gripper (80 mm opening).
KINDS: dict[str, tuple[Shape, tuple[float, float, float], float]] = {
    "cube": ("box", (0.04, 0.04, 0.04), 0.05),
    "cylinder": ("cylinder", (0.04, 0.04, 0.05), 0.05),
}

CATALOGUE = tuple((color, kind) for color in COLORS for kind in KINDS)
MAX_CLUTTER = len(CATALOGUE) - 1

_STREAMS = 16  # independent random streams reserved per seed
_TARGET_STREAM = 0
_DISTRACTOR_STREAM = 1
_ROUND = 4  # decimals: 0.1 mm and 0.0001 rad


@dataclass(frozen=True)
class SceneConfig:
    """Scene layout parameters. Tunable until the Nov 24 checkpoint, then frozen."""

    # The robot base (world origin) stands on the same table top as the objects.
    table: TableSpec = TableSpec(center_x=0.35, center_y=0.0, size_x=1.1, size_y=1.0, height=0.0)
    region_x: tuple[float, float] = (0.35, 0.65)  # where object and zone centres may fall
    region_y: tuple[float, float] = (-0.25, 0.25)
    clearance: float = 0.03  # minimum gap between object footprints, room for a finger
    zone_tolerance: float = 0.02  # success radius around the zone centre
    zone_keepout: float = 0.08  # distractor centres stay at least this far from the zone centre
    min_carry: float = 0.15  # the target starts at least this far from the zone centre
    max_attempts: int = 10_000


DEFAULT_CONFIG = SceneConfig()


def _uniform(rng: random.Random, low: float, high: float) -> float:
    return round(low + (high - low) * rng.random(), _ROUND)


def _index(rng: random.Random, n: int) -> int:
    return min(int(rng.random() * n), n - 1)


def _shuffled(rng: random.Random, items: list) -> list:
    out = list(items)
    for i in range(len(out) - 1, 0, -1):
        j = _index(rng, i + 1)
        out[i], out[j] = out[j], out[i]
    return out


def _make_object(color: str, kind: str, x: float, y: float, yaw: float) -> ObjectSpec:
    shape, size, mass = KINDS[kind]
    return ObjectSpec(
        name=f"{color}_{kind}", shape=shape, size=size, color=color, mass=mass, x=x, y=y, yaw=yaw
    )


def _sample_object(rng: random.Random, color: str, kind: str, config: SceneConfig) -> ObjectSpec:
    x = _uniform(rng, *config.region_x)
    y = _uniform(rng, *config.region_y)
    yaw = _uniform(rng, -math.pi, math.pi)
    return _make_object(color, kind, x, y, yaw)


def _clear_of(candidate: ObjectSpec, placed: list[ObjectSpec], clearance: float) -> bool:
    return all(
        math.hypot(candidate.x - other.x, candidate.y - other.y)
        >= candidate.footprint_radius + other.footprint_radius + clearance
        for other in placed
    )


def generate_scene(seed: int, clutter: int, config: SceneConfig = DEFAULT_CONFIG) -> SceneSpec:
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError(f"seed must be a non-negative integer, got {seed!r}")
    if isinstance(clutter, bool) or not isinstance(clutter, int):
        raise ValueError(f"clutter must be an integer, got {clutter!r}")
    if not 0 <= clutter <= MAX_CLUTTER:
        raise ValueError(f"clutter must be between 0 and {MAX_CLUTTER}, got {clutter}")

    target_rng = random.Random(seed * _STREAMS + _TARGET_STREAM)
    distractor_rng = random.Random(seed * _STREAMS + _DISTRACTOR_STREAM)

    target_kind = CATALOGUE[_index(target_rng, len(CATALOGUE))]
    target = _sample_object(target_rng, *target_kind, config)

    for _ in range(config.max_attempts):
        zone_x = _uniform(target_rng, *config.region_x)
        zone_y = _uniform(target_rng, *config.region_y)
        if math.hypot(zone_x - target.x, zone_y - target.y) >= config.min_carry:
            break
    else:
        raise RuntimeError(f"could not place the zone for seed {seed}")
    zone = ZoneSpec(x=zone_x, y=zone_y, tolerance=config.zone_tolerance)

    # The order of distractor kinds is fixed by the seed alone, then each one is
    # placed in turn. Neither step looks at `clutter`, which is what makes scenes nested.
    remaining = _shuffled(distractor_rng, [k for k in CATALOGUE if k != target_kind])
    objects = [target]
    for color, kind in remaining[:clutter]:
        for _ in range(config.max_attempts):
            candidate = _sample_object(distractor_rng, color, kind, config)
            off_zone = math.hypot(candidate.x - zone.x, candidate.y - zone.y) >= config.zone_keepout
            if off_zone and _clear_of(candidate, objects, config.clearance):
                objects.append(candidate)
                break
        else:
            raise RuntimeError(f"could not place {color}_{kind} for seed {seed}")

    return SceneSpec(
        seed=seed,
        clutter=clutter,
        table=config.table,
        target=target.name,
        zone=zone,
        objects=tuple(objects),
    )
