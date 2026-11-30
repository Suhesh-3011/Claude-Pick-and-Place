"""Clients that answer Messages API requests: the real API, and a free mock.

Both have one method, ``create(**request)``, and return an object shaped like
the SDK's ``Message``: ``content`` (blocks with ``type``, and ``text`` or
``id``/``name``/``input``), ``stop_reason`` and ``usage``.

``MockClient`` never touches the network. It is used in CI and for all
development work that does not need a real model. Its token counts are rough
estimates (4 characters per token) so the ledger and cost reports can be
exercised; they are not measurements and never appear in results.
"""

from __future__ import annotations

import json
import math
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pickplace.task import Task

# ----- the real API -----


def load_dotenv(path: str | os.PathLike[str] = ".env") -> None:
    """Read KEY=value lines from a .env file into the environment, without overriding."""
    path = Path(path)
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


class AnthropicClient:
    """The Messages API. Needs ``pip install -e .[claude]`` and ANTHROPIC_API_KEY."""

    def __init__(self, *, max_retries: int = 4, timeout: float = 60.0) -> None:
        load_dotenv()
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise RuntimeError("ANTHROPIC_API_KEY is not set; copy .env.example to .env")
        import anthropic  # optional dependency, imported only when the real API is used

        self._client = anthropic.Anthropic(max_retries=max_retries, timeout=timeout)

    def create(self, **request: Any):
        return self._client.messages.create(**request)


# ----- the mock -----


@dataclass
class Block:
    type: str
    text: str = ""
    id: str = ""
    name: str = ""
    input: dict[str, Any] = field(default_factory=dict)


@dataclass
class MockUsage:
    input_tokens: int
    output_tokens: int
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0


@dataclass
class MockMessage:
    content: list[Block]
    stop_reason: str
    usage: MockUsage


Policy = Callable[[list[dict[str, Any]]], list[Block]]


def _estimate_tokens(obj: Any) -> int:
    return max(1, len(json.dumps(obj, default=str)) // 4)


class MockClient:
    """Answers with whatever ``policy(messages)`` returns. Free and deterministic."""

    def __init__(self, policy: Policy) -> None:
        self._policy = policy
        self.requests: list[dict[str, Any]] = []

    def create(self, **request: Any) -> MockMessage:
        self.requests.append(request)
        blocks = self._policy(request["messages"])
        as_dicts = [b if isinstance(b, dict) else b.__dict__ for b in blocks]
        stop = "tool_use" if any(b["type"] == "tool_use" for b in as_dicts) else "end_turn"
        prompt = {k: request.get(k) for k in ("system", "tools", "messages")}
        usage = MockUsage(_estimate_tokens(prompt), _estimate_tokens(as_dicts))
        return MockMessage(blocks, stop, usage)


class ScriptedPolicy:
    """A mock "model" that does pick-and-place correctly through the tools.

    It reads the task from the first user message and its own past tool results,
    and follows the same sequence as baseline B2 (without retries). It exists to
    test the planner loop end to end on both backends without spending money.
    """

    def __init__(self, task: Task, hover: float = 0.15, low_level: bool = False) -> None:
        self.task = task
        self.low_level = low_level  # no plan_grasp tool: work the grasp out from detect
        self.hover = task.table_height + hover
        self._counter = 0

    def _call(self, tool: str, **arguments: Any) -> list[Block]:
        self._counter += 1
        return [Block("tool_use", id=f"toolu_mock_{self._counter:03d}", name=tool, input=arguments)]

    def __call__(self, messages: list[dict[str, Any]]) -> list[Block]:
        results = [
            json.loads(block["content"])
            for message in messages
            if message["role"] == "user" and isinstance(message["content"], list)
            for block in message["content"]
            if block.get("type") == "tool_result"
        ]
        if self.low_level and results:
            # Stand in a computed grasp for the missing plan_grasp result.
            results.insert(1, self._own_grasp(results[0]))
        n = len(results)
        if n == 0:
            return self._call("detect")
        if n == 1:
            return self._call("plan_grasp", name=self.task.target)
        plan = results[1]
        if "error" in plan:
            return self._call("finish", success=False, note=plan["error"])
        x, y, z, yaw = plan["x"], plan["y"], plan["z"], plan["yaw"]
        zx, zy = self.task.zone_x, self.task.zone_y
        sequence = [
            ("move_to", dict(x=x, y=y, z=self.hover, yaw=yaw)),
            ("move_to", dict(x=x, y=y, z=z, yaw=yaw, speed=0.1)),
            ("grasp", {}),
            ("move_to", dict(x=x, y=y, z=self.hover, yaw=yaw, speed=0.1)),
            ("move_to", dict(x=zx, y=zy, z=self.hover, yaw=yaw)),
            ("move_to", dict(x=zx, y=zy, z=z + 0.002, yaw=yaw, speed=0.1)),
            ("release", {}),
            ("move_to", dict(x=zx, y=zy, z=self.hover, yaw=yaw, speed=0.1)),
            ("verify", {}),
        ]
        index = n - 2
        if index < len(sequence):
            tool, arguments = sequence[index]
            return [Block("text", text=f"Step {n + 1}: {tool}.")] + self._call(tool, **arguments)
        last = results[-1]
        placed = last.get("within_tolerance") or self.task.target in last.get("objects_in_zone", [])
        return self._call("finish", success=bool(placed), note="scripted mock policy")

    def _own_grasp(self, detection_result: dict[str, Any]) -> dict[str, Any]:
        target = next(o for o in detection_result["objects"] if o["name"] == self.task.target)
        yaw = target["yaw"] % (math.pi / 2) if target["shape"] == "box" else math.pi / 2
        z = max(target["z"], self.task.table_height + 0.015)
        return {"x": target["x"], "y": target["y"], "z": z, "yaw": yaw}
