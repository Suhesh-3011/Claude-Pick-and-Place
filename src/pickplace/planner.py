"""What every planner looks like from the outside.

Scripted baselines and Claude planners implement the same ``run`` method and
are handed the same ``Actions`` object, so the trial runner treats them alike.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from pickplace.skills.actions import Actions
from pickplace.task import Task


@dataclass(frozen=True)
class PlannerReport:
    claims_success: bool  # what the planner believes; the referee decides what is true
    attempts: int = 1
    note: str = ""


class Planner(Protocol):
    name: str

    def run(self, actions: Actions, task: Task) -> PlannerReport: ...
