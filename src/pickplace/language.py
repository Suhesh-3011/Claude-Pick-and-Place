"""Describe the target in words instead of naming it (exploratory experiment E6).

For a scene, list the spatial descriptions that pick out the scene's target
and no other object, and choose one with the seed. A description counts only
if the target wins it by at least ``MARGIN`` metres, so it is never a close
call that depends on millimetres. Descriptions never mention the target's
colour, because object names (which ``detect`` reports) contain colour and
shape: the planner has to work out the referent from positions.

Frame used in the words: "closer to the robot" is distance from the robot
base in the table plane; "left" is +y and "right" is -y, as seen from the
robot base looking along +x.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable

from pickplace.scene.spec import ObjectSpec, SceneSpec

MARGIN = 0.02

Feature = Callable[[ObjectSpec], float]

FEATURES: list[tuple[str, str, Feature]] = [
    # (words for the largest value, words for the smallest value, feature)
    ("farthest from the robot", "closest to the robot", lambda o: math.hypot(o.x, o.y)),
    ("furthest to the left", "furthest to the right", lambda o: o.y),
]
SHAPE_WORDS = {"box": "cube", "cylinder": "cylinder"}


def _extreme(target: ObjectSpec, group: list[ObjectSpec], feature: Feature, largest: bool):
    """True if the target is the unique extreme of ``group`` by at least MARGIN."""
    if len(group) < 2:
        return False
    others = [feature(o) for o in group if o.name != target.name]
    value = feature(target)
    if largest:
        return value - max(others) >= MARGIN
    return min(others) - value >= MARGIN


def descriptions(scene: SceneSpec) -> list[str]:
    """Every description that identifies the target uniquely, in a fixed order."""
    target = scene.object(scene.target)
    everything = list(scene.objects)
    same_shape = [o for o in everything if o.shape == target.shape]
    shape = SHAPE_WORDS[target.shape]
    found = []
    for most, least, feature in FEATURES:
        for largest, words in ((True, most), (False, least)):
            if _extreme(target, everything, feature, largest):
                found.append(f"the object {words}")
            # Within its shape: only if that is a different statement from the one above.
            if len(same_shape) < len(everything) and _extreme(target, same_shape, feature, largest):
                found.append(f"the {shape} {words}")
    return found


def describe_target(scene: SceneSpec) -> str | None:
    """One description for this scene, chosen by seed, or None if no description works."""
    options = descriptions(scene)
    if not options:
        return None
    return random.Random(f"{scene.seed}|language").choice(options)
