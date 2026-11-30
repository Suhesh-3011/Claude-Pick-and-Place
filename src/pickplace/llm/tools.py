"""The high-level tools Claude is given (method C-high), and how calls are carried out.

Status: PROPOSED (Nov 26), awaiting approval at the checkpoint.

The six action tools map one to one onto ``Actions``, so a Claude step and a
baseline step are the same thing and share one budget. A seventh tool,
``finish``, ends the trial and costs no step.

Units and rounding in tool results (proposed):
- lengths in metres, rounded to 3 decimals (1 mm), matching what ``move_to``
  takes as input, so numbers can be copied straight across;
- angles in radians, rounded to 3 decimals (about 0.06 degrees);
- every result carries ``steps_left``.

Results are compact JSON text. No images are ever sent, which keeps tool
results small and cheap.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any

from pickplace.skills.actions import ActionError, Actions
from pickplace.skills.grasp import GraspError

DECIMALS = 3


def _r(value: float) -> float:
    return round(float(value), DECIMALS)


_NO_INPUT = {"type": "object", "properties": {}, "additionalProperties": False}

HIGH_LEVEL_TOOLS: list[dict[str, Any]] = [
    {
        "name": "detect",
        "description": (
            "Look at the table. Returns every visible object with its name, shape, size "
            "(x, y, z extents in metres) and pose (centre x, y, z in metres, yaw in radians). "
            "Uses one step."
        ),
        "input_schema": _NO_INPUT,
    },
    {
        "name": "plan_grasp",
        "description": (
            "Plan a top-down grasp for a named object from the most recent detect or verify. "
            "Returns the gripper position (x, y, z) and yaw to use with move_to, the object's "
            "width between the fingers, and the clearance in metres between the open fingers "
            "and the nearest other object (negative means they would touch). Uses one step."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"name": {"type": "string", "description": "Object name from detect."}},
            "required": ["name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "move_to",
        "description": (
            "Move the gripper in a straight line, pointing straight down, to (x, y, z) in metres, "
            "turned by yaw radians about the vertical axis. z is the height of the point between "
            "the fingertips. Returns a status: reached, timeout (blocked, for example by a "
            "collision; the arm stops where it is), unreachable, or out_of_workspace (nothing "
            "moved). Optional speed in m/s, default 0.25; use about 0.1 near objects. "
            "Uses one step."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "x": {"type": "number"},
                "y": {"type": "number"},
                "z": {"type": "number"},
                "yaw": {"type": "number"},
                "speed": {"type": "number", "exclusiveMinimum": 0},
            },
            "required": ["x", "y", "z", "yaw"],
            "additionalProperties": False,
        },
    },
    {
        "name": "grasp",
        "description": (
            "Close the gripper. Returns whether it is holding something and the finger gap in "
            "metres. Uses one step."
        ),
        "input_schema": _NO_INPUT,
    },
    {
        "name": "release",
        "description": "Open the gripper. Uses one step.",
        "input_schema": _NO_INPUT,
    },
    {
        "name": "verify",
        "description": (
            "Look again and report whether the target is visible and how far its centre is "
            "from the zone centre, in metres, and whether that is within tolerance. Also "
            "refreshes the detections that plan_grasp uses. Uses one step."
        ),
        "input_schema": _NO_INPUT,
    },
    {
        "name": "finish",
        "description": (
            "End the task. Set success to true only if you believe the target is now in the "
            "zone. Costs no step. Call it exactly once, as your last action."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "success": {"type": "boolean"},
                "note": {"type": "string", "description": "One sentence on what happened."},
            },
            "required": ["success"],
            "additionalProperties": False,
        },
    },
]


# Method C-low: the same tools without plan_grasp, so Claude must work out the
# grasp itself from the detections and the gripper facts in LOW_LEVEL_PROMPT.
LOW_LEVEL_TOOLS: list[dict[str, Any]] = [t for t in HIGH_LEVEL_TOOLS if t["name"] != "plan_grasp"]

LOW_LEVEL_PROMPT = """There is no grasp planner: you choose where and how to grip.
Gripper facts: the fingers close along the horizontal direction (sin(yaw), -cos(yaw)).
Open, the finger centres are 0.045 m either side of the gripper centre; each finger is
about 0.024 m across, and fully open the gap between them is 0.08 m. A box is gripped
squarely when the gripper yaw equals the box's yaw plus a multiple of pi/2; a cylinder
can be gripped at any yaw. Grip an object at the height of its centre, but never lower
than 0.015 m above the table. Choose a yaw that keeps the open fingers clear of other
objects."""


@dataclass(frozen=True)
class ToolOutcome:
    content: str  # JSON text sent back to the model
    is_error: bool = False
    finished: bool = False
    claims_success: bool = False
    note: str = ""


def _dump(payload: dict[str, Any]) -> str:
    return json.dumps(payload, separators=(",", ":"))


def execute(
    actions: Actions,
    name: str,
    arguments: dict[str, Any],
    allowed: frozenset[str] | None = None,
) -> ToolOutcome:
    """Carry out one tool call. ``BudgetExhausted`` is not caught: it ends the trial.

    A tool outside ``allowed`` is treated as unknown: an error, and no step used.
    """
    if allowed is not None and name not in allowed:
        return ToolOutcome(
            _dump({"error": f"unknown tool {name!r}", "steps_left": actions.steps_left}),
            is_error=True,
        )
    if name == "finish":
        return ToolOutcome(
            _dump({"ok": True}),
            finished=True,
            claims_success=bool(arguments.get("success", False)),
            note=str(arguments.get("note", ""))[:500],
        )
    try:
        payload = _run_action(actions, name, arguments)
    except (ActionError, GraspError, TypeError, ValueError) as error:
        return ToolOutcome(
            _dump({"error": str(error), "steps_left": actions.steps_left}), is_error=True
        )
    payload["steps_left"] = actions.steps_left
    return ToolOutcome(_dump(payload))


def _number(arguments: dict[str, Any], key: str, default: float | None = None) -> float:
    value = arguments.get(key, default)
    if value is None:
        raise ActionError(f"missing argument {key!r}")
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ActionError(f"argument {key!r} must be a number")
    return float(value)


def _run_action(actions: Actions, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "detect":
        return {"objects": [_detection(d) for d in actions.detect()]}
    if name == "plan_grasp":
        target = arguments.get("name")
        if not isinstance(target, str):
            raise ActionError("plan_grasp needs a string 'name'")
        plan = actions.plan_grasp(target)
        return {
            "x": _r(plan.x),
            "y": _r(plan.y),
            "z": _r(plan.z),
            "yaw": _r(plan.yaw),
            "width": _r(plan.width),
            "clearance": _r(plan.clearance),
        }
    if name == "move_to":
        x, y, z, yaw = (_number(arguments, k) for k in ("x", "y", "z", "yaw"))
        speed = _number(arguments, "speed", 0.25)
        result = actions.move_to(x, y, z, yaw, speed)
        px, py, pz = result.state.ee_pose.position
        return {
            "status": result.status,
            "position_error": _r(result.position_error),
            "gripper_at": [_r(px), _r(py), _r(pz)],
        }
    if name == "grasp":
        result = actions.grasp()
        return {"holding": result.holding, "gripper_width": _r(result.width)}
    if name == "release":
        result = actions.release()
        return {"gripper_width": _r(result.width)}
    if name == "verify":
        result = actions.verify()
        if actions.task.description:
            # The target is described, not named: report the zone, not the target,
            # so verify does not reveal which object was meant.
            return _zone_report(actions)
        return {
            "target_found": result.found,
            "distance_to_zone": _r(result.distance) if math.isfinite(result.distance) else None,
            "within_tolerance": result.within_tolerance,
        }
    # An unknown tool costs no step: the model only learns it does not exist.
    raise ActionError(f"unknown tool {name!r}")


def _zone_report(actions: Actions) -> dict[str, Any]:
    task = actions.task
    distances = sorted(
        (math.hypot(d.pose.position[0] - task.zone_x, d.pose.position[1] - task.zone_y), d.name)
        for d in actions.detections
    )
    return {
        "objects_in_zone": [name for dist, name in distances if dist <= task.tolerance],
        "closest_to_zone": distances[0][1] if distances else None,
        "closest_distance": _r(distances[0][0]) if distances else None,
    }


def _detection(d) -> dict[str, Any]:
    x, y, z = d.pose.position
    return {
        "name": d.name,
        "shape": d.shape,
        "size": [_r(s) for s in d.size],
        "x": _r(x),
        "y": _r(y),
        "z": _r(z),
        "yaw": _r(d.pose.yaw),
    }
