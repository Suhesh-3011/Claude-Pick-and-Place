import pytest

from pickplace.baselines import b1, b2
from pickplace.eval import evaluate, run_trial
from pickplace.hal import Pose
from pickplace.hal.fake import TOP_DOWN, FakeBackend
from pickplace.scene import generate_scene
from pickplace.skills import ActionError, Actions, BudgetExhausted
from pickplace.task import Task
from tests.helpers import DisplaceAfterFirstDetect


@pytest.fixture
def scene():
    return generate_scene(4, 3)


@pytest.fixture
def backend(scene):
    return FakeBackend(scene)


def make_actions(backend, scene, budget=25):
    return Actions(backend, backend, Task.from_scene(scene, budget))


# ----- the action layer -----


def test_task_carries_no_object_poses(scene):
    task = Task.from_scene(scene)
    assert task.target == scene.target
    assert not hasattr(task, "objects")


def test_every_action_uses_one_step_and_is_logged(backend, scene):
    actions = make_actions(backend, scene)
    actions.detect()
    plan = actions.plan_grasp(scene.target)
    actions.move_to(plan.x, plan.y, plan.z, plan.yaw)
    actions.grasp()
    actions.release()
    actions.verify()
    assert actions.steps_used == 6
    assert actions.steps_left == 19
    assert [s.action for s in actions.steps] == [
        "detect", "plan_grasp", "move_to", "grasp", "release", "verify",
    ]  # fmt: skip
    assert [s.index for s in actions.steps] == [1, 2, 3, 4, 5, 6]
    assert actions.steps[2].result["status"] == "reached"


def test_reading_the_robot_state_is_free(backend, scene):
    actions = make_actions(backend, scene)
    actions.robot_state()
    assert actions.steps_used == 0


def test_budget_stops_further_actions(backend, scene):
    actions = make_actions(backend, scene, budget=2)
    actions.detect()
    actions.detect()
    before = backend.get_state()
    with pytest.raises(BudgetExhausted):
        actions.grasp()
    assert backend.get_state() == before
    assert actions.steps_used == 2


def test_misuse_is_an_error_and_still_costs_a_step(backend, scene):
    actions = make_actions(backend, scene)
    with pytest.raises(ActionError):
        actions.plan_grasp(scene.target)  # nothing detected yet
    actions.detect()
    with pytest.raises(ActionError):
        actions.plan_grasp("no_such_object")
    with pytest.raises(ActionError):
        actions.move_to(0.5, 0.0, float("nan"), 0.0)
    assert actions.steps_used == 4
    assert "error" in actions.steps[0].result


def test_verify_reports_distance_from_the_zone(backend, scene):
    actions = make_actions(backend, scene)
    far = actions.verify()
    assert far.found and not far.within_tolerance
    assert far.distance >= 0.15
    backend.displace_object(scene.target, Pose((scene.zone.x + 0.01, scene.zone.y, 0.0)))
    near = actions.verify()
    assert near.within_tolerance
    assert near.distance == pytest.approx(0.01)


# ----- the referee -----


def test_referee_requires_tolerance_rest_and_table(backend, scene):
    assert not evaluate(backend, scene).success
    backend.displace_object(scene.target, Pose((scene.zone.x, scene.zone.y, 0.0)))
    placed = evaluate(backend, scene)
    assert placed.success and placed.placement_error == pytest.approx(0.0)

    backend.displace_object(scene.target, Pose((scene.zone.x + 0.021, scene.zone.y, 0.0)))
    outside = evaluate(backend, scene)
    assert not outside.success and not outside.within_tolerance
    assert outside.placement_error == pytest.approx(0.021)


def test_referee_rejects_an_object_still_in_the_gripper(backend, scene):
    target = scene.object(scene.target)
    backend.move_ee(Pose((target.x, target.y, target.size[2] / 2), TOP_DOWN))
    assert backend.close_gripper().holding
    backend.move_ee(Pose((scene.zone.x, scene.zone.y, 0.1), TOP_DOWN))
    held = evaluate(backend, scene)
    assert held.within_tolerance and not held.on_table and not held.success


# ----- the baselines, on the fake backend -----


@pytest.mark.parametrize("make, steps", [(b1, 10), (b2, 11)])
@pytest.mark.parametrize("clutter", [0, 3, 6])
def test_baselines_complete_the_task(make, steps, clutter):
    for seed in range(15):
        scene = generate_scene(seed, clutter)
        result = run_trial(FakeBackend(scene), scene, make())
        assert result.outcome.success, (seed, clutter)
        assert result.claims_success and not result.false_success
        assert result.steps == steps
        assert result.attempts == 1
        assert result.max_distractor_shift == 0.0
        assert (result.method, result.seed, result.clutter) == (make().name, seed, clutter)


def test_b1_cannot_notice_a_moved_object_and_reports_success_anyway(scene):
    backend = FakeBackend(scene)
    fault = DisplaceAfterFirstDetect(backend, scene)
    result = run_trial(backend, scene, b1(), perception=fault)
    assert fault.fired
    assert not result.outcome.success
    assert result.claims_success and result.false_success
    assert result.steps == 10


def test_b2_recovers_from_a_moved_object(scene):
    backend = FakeBackend(scene)
    fault = DisplaceAfterFirstDetect(backend, scene)
    result = run_trial(backend, scene, b2(), perception=fault)
    assert result.outcome.success
    assert result.attempts == 2
    assert not result.false_success
    assert 11 < result.steps <= 25


def test_b2_running_out_of_steps_is_recorded(scene):
    backend = FakeBackend(scene)
    fault = DisplaceAfterFirstDetect(backend, scene)
    result = run_trial(backend, scene, b2(), perception=fault, step_budget=12)
    assert result.budget_exhausted
    assert result.steps == 12
    assert not result.claims_success and not result.outcome.success


def test_b2_gives_up_honestly_when_the_object_keeps_escaping(scene):
    class AlwaysMoves(DisplaceAfterFirstDetect):
        def detect(self):
            self.fired = False
            self._shift = -self._shift
            return super().detect()

    backend = FakeBackend(scene)
    result = run_trial(backend, scene, b2(), perception=AlwaysMoves(backend, scene), step_budget=60)
    assert not result.outcome.success
    assert not result.claims_success and not result.false_success
    assert result.attempts == 4  # the first try and three retries


def test_planner_instances_can_be_reused(scene):
    planner = b2()
    first = run_trial(FakeBackend(scene), scene, planner)
    second = run_trial(FakeBackend(scene), scene, planner)
    assert first == second
