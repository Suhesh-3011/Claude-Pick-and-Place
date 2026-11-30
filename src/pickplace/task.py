"""What a planner is told about a trial.

A ``Task`` is deliberately smaller than a ``SceneSpec``: it names the target
and the zone but contains no object poses. A planner has to find the objects
through ``Perception`` like everything else it knows about the world.
"""

from __future__ import annotations

from dataclasses import dataclass

from pickplace.scene.spec import SceneSpec

DEFAULT_STEP_BUDGET = 25


@dataclass(frozen=True)
class Task:
    target: str  # name of the object to move
    zone_x: float
    zone_y: float
    tolerance: float  # metres from the zone centre that still counts
    table_height: float
    step_budget: int = DEFAULT_STEP_BUDGET
    # Exploratory E6: the target described in words. When set, the planner is
    # told this description instead of the target's name.
    description: str = ""

    @classmethod
    def from_scene(
        cls, scene: SceneSpec, step_budget: int = DEFAULT_STEP_BUDGET, description: str = ""
    ) -> Task:
        return cls(
            target=scene.target,
            zone_x=scene.zone.x,
            zone_y=scene.zone.y,
            tolerance=scene.zone.tolerance,
            table_height=scene.table.height,
            step_budget=step_budget,
            description=description,
        )
