"""Claude as a planner: the tool-use loop behind methods C-high (and later C-low).

One trial is one conversation. Claude gets a fixed system prompt, the tools,
and a first message describing the task. Each tool call is carried out on the
shared ``Actions`` object, so steps and the step budget mean the same as for
the baselines. The conversation ends when Claude calls ``finish``, when the
step budget runs out (``BudgetExhausted`` propagates to the trial runner),
when the turn limit is hit, or when the trial's cost cap is reached.

Cost controls, all in this module:
- the ledger must have room for a whole trial before the first call;
- every response's usage is charged to the ledger immediately;
- the trial stops once its own cost reaches ``trial_cap``;
- ``max_turns`` and ``max_tokens`` bound the length of the conversation;
- prompt caching: the system prompt and tools are identical across trials and
  are marked for caching, and so is the conversation so far on every turn.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from pickplace.llm.ledger import Ledger
from pickplace.llm.prices import Usage, cost, price_for
from pickplace.llm.tools import HIGH_LEVEL_TOOLS, LOW_LEVEL_PROMPT, LOW_LEVEL_TOOLS, execute
from pickplace.planner import PlannerReport
from pickplace.skills.actions import Actions, BudgetExhausted
from pickplace.task import Task

SYSTEM_PROMPT = """You control a simulated Franka Panda robot arm standing on a table.
Your job is to pick up one named object and put it down inside a target zone on the table.

World frame: metres and radians, origin at the robot base, z up. The table top is the plane
the objects rest on; its height is given in the task. The gripper always points straight down.
Its yaw turns it about the vertical axis; the fingers close across the gripper, and yaw and
yaw + pi give the same grasp.

Every tool except finish uses one step from a fixed budget. When the budget is gone the trial
ends. Work efficiently, but check results: tools report failures (a blocked move, an empty
grasp) instead of raising them, and objects can move. When you are done, call finish once,
with success set to whether you believe the target is in the zone."""

TASK_TEMPLATE = """Task: move the object named "{target}" into the target zone.
Zone centre: x = {zone_x:.3f}, y = {zone_y:.3f}. It counts if the object's centre ends up
within {tolerance:.3f} m of the zone centre, resting on the table.
Table height: z = {table_height:.3f}.
Step budget: {step_budget} steps."""

LANGUAGE_TEMPLATE = """Task: move {description} into the target zone.
You are not told its name: work out which object is meant from what detect reports.
Distances are measured on the table plane (x, y). Left and right are as seen from the
robot base looking along +x: left is +y, right is -y. In this task, verify reports
which objects are in the zone instead of reporting on the target.
Zone centre: x = {zone_x:.3f}, y = {zone_y:.3f}. It counts if the object's centre ends up
within {tolerance:.3f} m of the zone centre, resting on the table.
Table height: z = {table_height:.3f}.
Step budget: {step_budget} steps."""

# Exploratory E7: one added rule, aimed at the failure seen in the pilot (moving
# sideways straight after a grasp and dragging the object through clutter).
LIFT_RULE = """Motion rule: after grasping, first lift straight up (same x and y) to a safe
height before moving sideways, and before releasing, lower straight down from above
the release point."""

# Exploratory E7F (amendment 3, revised): rules aimed at the failure found in E2.
# In 23 of 25 failed Haiku fault trials, Claude grasped again without reopening
# the gripper after an empty grasp, so the closed fingers came down on the target.
REGRASP_RULE = (
    """Gripper rule: if a grasp comes back empty, open the gripper (release) and
lift straight up before doing anything else, and always make sure the gripper is open
before descending to grasp.
"""
    + LIFT_RULE
)

CLAUDE_METHODS = ("C-high", "C-low", "C-high-lift", "C-high-regrasp")

DEFAULT_MAX_TURNS = 30
DEFAULT_MAX_TOKENS = 1024
# Upper limit on what one trial may cost, per model. Set well above the
# estimated per-trial cost so it only stops runaway trials; replaced by
# measured numbers after the pilot.
# Amendment 2: Sonnet lowered from $0.50 to $0.10 after the pre-registered run
# measured at most $0.040 per Sonnet trial.
DEFAULT_TRIAL_CAP = {"claude-haiku-5-5": 0.05, "claude-sonnet-5-5": 0.10}


def prompt_version(system: str, tools: list[dict[str, Any]]) -> str:
    """Short hash of the system prompt and tool definitions, recorded with every trial."""
    blob = json.dumps({"system": system, "tools": tools}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


# No extended thinking for any model (pre-registration, section 3). Haiku 5.5 does
# not think unless asked, so it gets no setting (as in the pilot). Sonnet 5.5
# cannot turn thinking fully off: "between_tools" is the API's off setting for it.
# It then does not think before responding, but the short updates it writes
# between tool calls come back as thinking blocks, which are kept and sent back.
THINKING: dict[str, dict[str, Any]] = {
    "claude-sonnet-5-5": {"thinking": {"type": "between_tools"}},
}


class MessagesClient(Protocol):
    def create(self, **request: Any) -> Any: ...


@dataclass
class TrialRecord:
    """Everything that happened in one Claude trial, for the transcript."""

    model: str
    prompt_version: str = ""
    events: list[dict[str, Any]] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    cost: float = 0.0
    calls: int = 0
    tool_errors: int = 0
    end_reason: str = ""  # finished, step budget exhausted, turn limit reached, ...
    finish_note: str = ""  # Claude's own one-sentence note when it calls finish
    wall_time: float = 0.0


class ClaudePlanner:
    def __init__(
        self,
        client: MessagesClient,
        *,
        model: str,
        ledger: Ledger,
        bucket: str,
        name: str = "C-high",
        max_turns: int = DEFAULT_MAX_TURNS,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        trial_cap: float | None = None,
    ) -> None:
        price_for(model)  # refuse unknown models before anything else
        self.client = client
        self.model = model
        self.ledger = ledger
        self.bucket = bucket
        if name not in CLAUDE_METHODS:
            raise ValueError(f"unknown Claude method {name!r}")
        self.name = name
        self.tools = LOW_LEVEL_TOOLS if name == "C-low" else HIGH_LEVEL_TOOLS
        self.allowed = frozenset(t["name"] for t in self.tools)
        extra = {
            "C-high": "",
            "C-low": LOW_LEVEL_PROMPT,
            "C-high-lift": LIFT_RULE,
            "C-high-regrasp": REGRASP_RULE,
        }[name]
        self.system = SYSTEM_PROMPT + ("\n\n" + extra if extra else "")
        self.max_turns = max_turns
        self.max_tokens = max_tokens
        self.trial_cap = trial_cap if trial_cap is not None else DEFAULT_TRIAL_CAP[model]
        self.record: TrialRecord | None = None

    # ----- the request -----

    def _request(self, messages: list[dict[str, Any]]) -> dict[str, Any]:
        tools = [dict(t) for t in self.tools]
        tools[-1] = {**tools[-1], "cache_control": {"type": "ephemeral"}}
        return {
            "model": self.model,
            "max_tokens": self.max_tokens,
            **THINKING.get(self.model, {}),
            "system": [
                {"type": "text", "text": self.system, "cache_control": {"type": "ephemeral"}}
            ],
            "tools": tools,
            "messages": _with_rolling_cache(messages),
        }

    # ----- the loop -----

    def run(self, actions: Actions, task: Task) -> PlannerReport:
        self.ledger.reserve(self.bucket, self.trial_cap)
        record = self.record = TrialRecord(self.model, prompt_version(self.system, self.tools))
        started = time.perf_counter()
        template = LANGUAGE_TEMPLATE if task.description else TASK_TEMPLATE
        first = template.format(**task.__dict__)
        messages: list[dict[str, Any]] = [{"role": "user", "content": first}]
        record.events.append({"type": "task", "text": first})
        nudged = False
        try:
            for _ in range(self.max_turns):
                if record.cost >= self.trial_cap:
                    return self._end(record, False, "trial cost cap reached")
                response = self.client.create(**self._request(messages))
                usage = Usage.from_response(response.usage)
                dollars = self.ledger.charge(self.bucket, self.model, usage)
                record.calls += 1
                record.usage = record.usage + usage
                record.cost += dollars
                content = [_block_to_dict(b) for b in response.content]
                record.events.append(
                    {
                        "type": "response",
                        "stop_reason": response.stop_reason,
                        "content": content,
                        "usage": usage.__dict__,
                        "cost": cost(self.model, usage),
                    }
                )
                messages.append({"role": "assistant", "content": content})

                calls = [b for b in content if b["type"] == "tool_use"]
                if not calls:
                    if nudged:
                        return self._end(record, False, "stopped without calling finish")
                    nudged = True
                    reminder = "Continue with a tool call, or call finish if you are done."
                    messages.append({"role": "user", "content": reminder})
                    record.events.append({"type": "reminder", "text": reminder})
                    continue

                results = []
                for call in calls:
                    outcome = execute(actions, call["name"], call["input"], self.allowed)
                    record.tool_errors += outcome.is_error
                    record.events.append(
                        {
                            "type": "tool_result",
                            "tool": call["name"],
                            "input": call["input"],
                            "content": outcome.content,
                            "is_error": outcome.is_error,
                        }
                    )
                    if outcome.finished:
                        return self._end(record, outcome.claims_success, "finished", outcome.note)
                    results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": call["id"],
                            "content": outcome.content,
                            **({"is_error": True} if outcome.is_error else {}),
                        }
                    )
                messages.append({"role": "user", "content": results})
            return self._end(record, False, "turn limit reached")
        except BudgetExhausted:
            self._end(record, False, "step budget exhausted")
            raise
        finally:
            record.wall_time = time.perf_counter() - started

    def _end(self, record: TrialRecord, claims: bool, reason: str, note: str = "") -> PlannerReport:
        record.end_reason = reason
        record.finish_note = note
        record.events.append(
            {"type": "end", "claims_success": claims, "reason": reason, "note": note}
        )
        return PlannerReport(claims, attempts=1, note=note or reason)


def _block_to_dict(block: Any) -> dict[str, Any]:
    """A response block as the dict that is sent back in the next request.

    Every field the API returned is kept: thinking blocks, for example, must be
    sent back with their text and signature unchanged or the API rejects them.
    """
    if isinstance(block, dict):
        return block
    if block.type == "text":
        return {"type": "text", "text": block.text}
    if block.type == "tool_use":
        return {"type": "tool_use", "id": block.id, "name": block.name, "input": dict(block.input)}
    if hasattr(block, "model_dump"):  # SDK objects of any other type
        return block.model_dump(exclude_none=True)
    return {k: v for k, v in vars(block).items() if v is not None}


def _with_rolling_cache(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Copy of the conversation with a cache marker on the last block only.

    Each turn re-sends the whole conversation; marking its end lets the next
    turn read everything before it from the cache at a tenth of the price.
    """
    out = [dict(m) for m in messages]
    last = out[-1]
    content = last["content"]
    if isinstance(content, str):
        content = [{"type": "text", "text": content}]
    content = [dict(b) for b in content]
    content[-1] = {**content[-1], "cache_control": {"type": "ephemeral"}}
    out[-1] = {**last, "content": content}
    return out


def transcript_lines(record: TrialRecord, header: dict[str, Any]) -> list[str]:
    """JSONL lines for one trial: a header, every event, and a summary."""
    summary = {
        "type": "summary",
        "model": record.model,
        "prompt_version": record.prompt_version,
        "calls": record.calls,
        "usage": record.usage.__dict__,
        "cost": record.cost,
        "tool_errors": record.tool_errors,
        "end_reason": record.end_reason,
        "finish_note": record.finish_note,
        "wall_time": record.wall_time,
    }
    lines = [{"type": "header", **header}, *record.events, summary]
    return [json.dumps(line, separators=(",", ":"), default=str) for line in lines]
