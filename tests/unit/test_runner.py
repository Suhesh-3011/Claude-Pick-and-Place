"""The resumable runner: one file per trial, nothing run twice, experiment seeds guarded."""

import json

import pytest

from pickplace.baselines import b2
from pickplace.eval.runner import TrialSpec, run_trials
from pickplace.hal.fake import FakeBackend
from pickplace.llm import ClaudePlanner, Ledger, MockClient, ScriptedPolicy
from pickplace.task import Task


def make_planner_factory(ledger, calls):
    def make(spec, scene):
        calls.append(spec.trial_id)
        if spec.method == "B2":
            return b2()
        client = MockClient(ScriptedPolicy(Task.from_scene(scene)))
        return ClaudePlanner(client, model="claude-haiku-5-5", ledger=ledger, bucket="dev")

    return make


def test_runner_saves_results_and_transcripts_and_resumes(tmp_path):
    ledger = Ledger.open(tmp_path / "ledger.json")
    specs = [TrialSpec("B2", 1000, 3), TrialSpec("C-high", 1000, 3, model="mock")]
    calls = []
    kwargs = dict(make_backend=FakeBackend, make_planner=make_planner_factory(ledger, calls))
    first = run_trials(specs, tmp_path / "out", log=lambda s: None, **kwargs)
    assert [r["outcome"]["success"] for r in first] == [True, True]
    assert (tmp_path / "out/results/B2_standard_s1000_c3_r0.json").exists()
    transcript = tmp_path / "out/transcripts/C-high-mock_standard_s1000_c3_r0.jsonl"
    assert json.loads(transcript.read_text().splitlines()[-1])["type"] == "summary"
    assert first[1]["claude"]["prompt_version"]

    spent = ledger.total_spent
    second = run_trials(specs, tmp_path / "out", log=lambda s: None, **kwargs)
    assert len(calls) == 2  # nothing was run again
    assert ledger.total_spent == spent
    assert [r["trial_id"] for r in second] == [r["trial_id"] for r in first]


def test_experiment_seeds_are_refused_by_default(tmp_path):
    with pytest.raises(ValueError, match="experiment seeds"):
        run_trials(
            [TrialSpec("B2", 7, 0)],
            tmp_path,
            make_backend=FakeBackend,
            make_planner=lambda spec, scene: b2(),
        )


def test_trial_ids_separate_models():
    a = TrialSpec("C-high", 1000, 3, model="claude-haiku-5-5").trial_id
    b = TrialSpec("C-high", 1000, 3, model="mock").trial_id
    assert a != b
