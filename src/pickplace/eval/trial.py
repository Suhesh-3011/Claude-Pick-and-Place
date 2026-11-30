"""Run one trial: one planner, one scene, one verdict.

This is the only place that holds the whole backend. The planner is handed an
``Actions`` object built from the robot and perception ports; the referee reads
ground truth afterwards. ``hal`` and ``perception`` can be replaced by wrappers
(pose noise, fault injection) without the planner or the referee changing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from pickplace.eval.success import SETTLE_SECONDS, Outcome, evaluate
from pickplace.hal.interface import Backend, Perception, RobotHAL
from pickplace.planner import Planner, PlannerReport
from pickplace.scene.spec import SceneSpec
from pickplace.skills.actions import Actions, BudgetExhausted, Step
from pickplace.task import DEFAULT_STEP_BUDGET, Task


@dataclass(frozen=True)
class TrialResult:
    method: str
    seed: int
    clutter: int
    outcome: Outcome
    claims_success: bool
    false_success: bool  # the planner said it worked and the referee says it did not
    budget_exhausted: bool
    steps: int
    attempts: int
    sim_time: float  # backend seconds used by the planner, before the settle wait
    max_distractor_shift: float  # metres; how far the most-disturbed distractor ended up moved
    note: str
    step_log: tuple[Step, ...]


def run_trial(
    backend: Backend,
    scene: SceneSpec,
    planner: Planner,
    *,
    step_budget: int = DEFAULT_STEP_BUDGET,
    hal: RobotHAL | None = None,
    perception: Perception | None = None,
    description: str = "",
) -> TrialResult:
    backend.reset()
    start = {name: state.pose for name, state in backend.object_states().items()}
    task = Task.from_scene(scene, step_budget, description)
    actions = Actions(hal or backend, perception or backend, task)

    budget_exhausted = False
    try:
        report = planner.run(actions, task)
    except BudgetExhausted:
        budget_exhausted = True
        report = PlannerReport(False, attempts=0, note="step budget exhausted")

    sim_time = backend.get_state().time
    backend.wait(SETTLE_SECONDS)
    outcome = evaluate(backend, scene)

    shifts = [
        math.dist(state.pose.position, start[name].position)
        for name, state in backend.object_states().items()
        if name != scene.target
    ]
    return TrialResult(
        method=planner.name,
        seed=scene.seed,
        clutter=scene.clutter,
        outcome=outcome,
        claims_success=report.claims_success,
        false_success=report.claims_success and not outcome.success,
        budget_exhausted=budget_exhausted,
        steps=actions.steps_used,
        attempts=report.attempts,
        sim_time=sim_time,
        max_distractor_shift=max(shifts, default=0.0),
        note=report.note,
        step_log=actions.steps,
    )
