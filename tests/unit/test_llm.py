"""The Claude planner stack without the network: prices, ledger, tools and the loop."""

import json

import pytest

from pickplace.eval import run_trial
from pickplace.hal.fake import FakeBackend
from pickplace.llm import (
    HIGH_LEVEL_TOOLS,
    BudgetRefused,
    ClaudePlanner,
    Ledger,
    MockClient,
    ScriptedPolicy,
    UnknownModel,
    Usage,
    cost,
    execute,
    transcript_lines,
)
from pickplace.llm.client import Block
from pickplace.llm.ledger import DEFAULT_BUCKETS, TOTAL_CAP
from pickplace.scene import generate_scene
from pickplace.skills import Actions
from pickplace.task import Task

HAIKU = "claude-haiku-5-5"


@pytest.fixture
def scene():
    return generate_scene(4, 3)


@pytest.fixture
def ledger(tmp_path):
    return Ledger.open(tmp_path / "ledger.json")


def planner_for(scene, ledger, policy=None, **kwargs):
    task = Task.from_scene(scene)
    client = MockClient(policy or ScriptedPolicy(task))
    return ClaudePlanner(client, model=HAIKU, ledger=ledger, bucket="dev", **kwargs), client


# ----- prices -----


def test_cost_counts_every_kind_of_token():
    usage = Usage(10_000, 10_000, 10_000, 10_000)  # 30K prompt tokens: normal price tier
    assert cost(HAIKU, usage) == pytest.approx((0.10 + 0.50 + 0.125 + 0.01) / 100)
    assert cost("claude-sonnet-5-5", usage) == pytest.approx((2 + 10 + 2.5 + 0.1) / 100)


def test_haiku_long_prompts_cost_five_times_more():
    short = Usage(input_tokens=100_000, output_tokens=1000)
    long = Usage(input_tokens=100_001, output_tokens=1000)
    assert cost(HAIKU, long) / cost(HAIKU, short) == pytest.approx(5.0, rel=1e-4)


def test_unknown_models_have_no_price_and_cannot_be_planned_with(ledger):
    with pytest.raises(UnknownModel):
        cost("claude-opus-5-5", Usage(1, 1))
    with pytest.raises(UnknownModel):
        ClaudePlanner(
            MockClient(lambda m: []), model="claude-opus-5-5", ledger=ledger, bucket="dev"
        )


# ----- ledger -----


def test_bucket_caps_add_up_to_the_ten_dollar_cap():
    assert TOTAL_CAP == 10.0
    assert sum(DEFAULT_BUCKETS.values()) == pytest.approx(TOTAL_CAP)


def test_ledger_charges_persist_across_reopening(tmp_path):
    path = tmp_path / "ledger.json"
    first = Ledger.open(path)
    first.charge("dev", HAIKU, Usage(50_000, 0))
    second = Ledger.open(path)
    assert second.spent["dev"] == pytest.approx(0.005)
    assert second.calls == 1
    assert json.loads(path.read_text())["total_spent"] == pytest.approx(0.005)


def test_ledger_refuses_a_trial_that_might_not_fit(ledger):
    ledger.spent["dev"] = DEFAULT_BUCKETS["dev"] - 0.02
    with pytest.raises(BudgetRefused):
        ledger.reserve("dev", trial_cap=0.05)
    ledger.reserve("dev", trial_cap=0.02)


def test_total_cap_binds_even_when_the_bucket_has_room(ledger):
    ledger.spent = {**DEFAULT_BUCKETS}
    ledger.spent["dev"] -= 0.01
    assert ledger.remaining("dev") == pytest.approx(0.01)
    with pytest.raises(BudgetRefused):
        ledger.reserve("dev", 0.05)


def test_unknown_buckets_are_rejected(ledger):
    with pytest.raises(KeyError):
        ledger.charge("misc", HAIKU, Usage(1, 1))


def test_caps_over_the_total_are_rejected(tmp_path):
    with pytest.raises(ValueError):
        Ledger(tmp_path / "l.json", caps={"dev": 11.0})


# ----- tools -----


def test_tool_names_match_the_actions_plus_finish():
    names = [t["name"] for t in HIGH_LEVEL_TOOLS]
    assert names == ["detect", "plan_grasp", "move_to", "grasp", "release", "verify", "finish"]


def test_tool_results_are_rounded_json_with_steps_left(scene):
    backend = FakeBackend(scene)
    actions = Actions(backend, backend, Task.from_scene(scene))
    result = json.loads(execute(actions, "detect", {}).content)
    assert result["steps_left"] == 24
    for obj in result["objects"]:
        assert all(round(v, 3) == v for v in (obj["x"], obj["y"], obj["z"], obj["yaw"]))


def test_bad_tool_calls_come_back_as_errors(scene):
    backend = FakeBackend(scene)
    actions = Actions(backend, backend, Task.from_scene(scene))
    outcome = execute(actions, "plan_grasp", {"name": scene.target})
    assert outcome.is_error and "detection" in json.loads(outcome.content)["error"]
    assert execute(actions, "move_to", {"x": 0.5, "y": 0.0, "z": 0.2}).is_error
    assert execute(actions, "move_to", {"x": "a", "y": 0, "z": 0, "yaw": 0}).is_error
    unknown = execute(actions, "teleport", {})
    assert unknown.is_error
    assert actions.steps_used == 1  # only the failed plan_grasp used a step


def test_finish_costs_no_step(scene):
    backend = FakeBackend(scene)
    actions = Actions(backend, backend, Task.from_scene(scene))
    outcome = execute(actions, "finish", {"success": True, "note": "done"})
    assert outcome.finished and outcome.claims_success
    assert actions.steps_used == 0


# ----- the loop -----


def test_mock_claude_completes_the_task_on_the_fake_backend(scene, ledger):
    planner, client = planner_for(scene, ledger)
    result = run_trial(FakeBackend(scene), scene, planner)
    assert result.outcome.success
    assert result.claims_success and not result.false_success
    assert result.steps == 11
    record = planner.record
    assert record.end_reason == "finished"
    assert record.finish_note == "scripted mock policy"
    assert record.calls == 12  # 11 tool steps and finish
    assert ledger.spent["dev"] == pytest.approx(record.cost) and record.cost > 0
    assert record.tool_errors == 0


def test_requests_mark_system_tools_and_latest_turn_for_caching(scene, ledger):
    planner, client = planner_for(scene, ledger)
    run_trial(FakeBackend(scene), scene, planner)
    request = client.requests[3]
    assert request["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" in request["tools"][-1]
    assert all("cache_control" not in t for t in request["tools"][:-1])
    marked = [
        b
        for m in request["messages"]
        for b in (m["content"] if isinstance(m["content"], list) else [])
        if "cache_control" in b
    ]
    assert len(marked) == 1 and marked[0] is request["messages"][-1]["content"][-1]
    # Earlier turns carry no marker: the stored conversation itself is never modified.
    assert "cache_control" not in json.dumps(client.requests[3]["messages"][:-1])


def test_task_prompt_contains_no_object_poses(scene, ledger):
    planner, client = planner_for(scene, ledger)
    run_trial(FakeBackend(scene), scene, planner)
    first = client.requests[0]["messages"][0]["content"][0]["text"]
    assert scene.target in first
    for obj in scene.objects:
        assert f"{obj.x:.3f}" not in first


def test_running_out_of_steps_ends_the_trial(scene, ledger):
    planner, _ = planner_for(
        scene, ledger, policy=lambda m: [Block("tool_use", id="t", name="detect")]
    )
    result = run_trial(FakeBackend(scene), scene, planner, step_budget=3)
    assert result.budget_exhausted and not result.outcome.success
    assert planner.record.end_reason == "step budget exhausted"


def test_turn_limit_ends_the_trial(scene, ledger):
    policy = lambda m: [Block("tool_use", id="t", name="teleport")]  # noqa: E731
    planner, _ = planner_for(scene, ledger, policy=policy, max_turns=4)
    result = run_trial(FakeBackend(scene), scene, planner)
    assert planner.record.end_reason == "turn limit reached"
    assert planner.record.tool_errors == 4
    assert not result.claims_success and result.steps == 0


def test_a_model_that_stops_talking_is_nudged_once(scene, ledger):
    planner, client = planner_for(scene, ledger, policy=lambda m: [Block("text", text="Done.")])
    run_trial(FakeBackend(scene), scene, planner)
    assert len(client.requests) == 2
    assert planner.record.end_reason == "stopped without calling finish"


def test_trial_cost_cap_stops_a_runaway_trial(scene, ledger):
    planner, client = planner_for(scene, ledger, trial_cap=1e-9)
    ledger_before = ledger.total_spent
    run_trial(FakeBackend(scene), scene, planner)
    assert planner.record.end_reason == "trial cost cap reached"
    assert len(client.requests) == 1
    assert ledger.total_spent > ledger_before


def test_a_full_ledger_refuses_before_any_call(scene, ledger):
    ledger.spent["dev"] = 1.0
    planner, client = planner_for(scene, ledger)
    with pytest.raises(BudgetRefused):
        run_trial(FakeBackend(scene), scene, planner)
    assert client.requests == []


def test_transcript_is_valid_jsonl(scene, ledger):
    planner, _ = planner_for(scene, ledger)
    run_trial(FakeBackend(scene), scene, planner)
    lines = transcript_lines(planner.record, {"seed": scene.seed, "method": "C-high"})
    events = [json.loads(line) for line in lines]
    assert events[0]["type"] == "header" and events[-1]["type"] == "summary"
    assert sum(e["type"] == "tool_result" for e in events) == 12


def test_c_low_has_no_grasp_planner_and_its_own_prompt(scene, ledger):
    task = Task.from_scene(scene)
    low = ClaudePlanner(
        MockClient(ScriptedPolicy(task, low_level=True)),
        model=HAIKU,
        ledger=ledger,
        bucket="dev",
        name="C-low",
    )
    assert "plan_grasp" not in low.allowed
    assert "no grasp planner" in low.system
    backend = FakeBackend(scene)
    actions = Actions(backend, backend, task)
    outcome = execute(actions, "plan_grasp", {"name": scene.target}, low.allowed)
    assert outcome.is_error and actions.steps_used == 0
    result = run_trial(FakeBackend(scene), scene, low)
    assert result.outcome.success and result.steps == 10


def test_the_c_high_prompt_is_unchanged_since_the_pilot(scene, ledger):
    planner, _ = planner_for(scene, ledger)
    run_trial(FakeBackend(scene), scene, planner)
    assert planner.record.prompt_version == "9d9d018d9f8b"


def test_thinking_blocks_are_sent_back_unchanged(scene, ledger):
    thinking = {"type": "thinking", "thinking": "Plan the grasp.", "signature": "sig123"}
    inner = ScriptedPolicy(Task.from_scene(scene))
    client = MockClient(lambda messages: [thinking, *inner(messages)])
    planner = ClaudePlanner(client, model=HAIKU, ledger=ledger, bucket="dev")
    result = run_trial(FakeBackend(scene), scene, planner)
    assert result.outcome.success
    assert "thinking" not in client.requests[0]  # Haiku: same request as in the pilot
    second_turn = client.requests[1]["messages"][1]
    assert second_turn["role"] == "assistant" and second_turn["content"][0] == thinking


def test_unknown_sdk_blocks_keep_all_their_fields():
    from pickplace.llm.planner import _block_to_dict

    class Redacted:
        type = "redacted_thinking"

        def model_dump(self, exclude_none=False):
            return {"type": "redacted_thinking", "data": "abc"}

    assert _block_to_dict(Redacted()) == {"type": "redacted_thinking", "data": "abc"}


def test_sonnet_uses_its_thinking_off_setting(scene, ledger):
    client = MockClient(ScriptedPolicy(Task.from_scene(scene)))
    planner = ClaudePlanner(client, model="claude-sonnet-5-5", ledger=ledger, bucket="dev")
    run_trial(FakeBackend(scene), scene, planner)
    assert client.requests[0]["thinking"] == {"type": "between_tools"}
