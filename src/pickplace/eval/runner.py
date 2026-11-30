"""Run many trials, resumably, and save every one to disk.

Layout under the output directory::

    results/<trial id>.json       one file per finished trial
    transcripts/<trial id>.jsonl  Claude trials only: every request, response and tool result

A trial whose result file exists is skipped, so a run that crashed or was
stopped picks up where it left off and never pays twice for the same trial.
Result files are written last, after the transcript, by an atomic rename.

Development seeds are 1000 and above. Seeds below 1000 are reserved for the
experiments and are refused unless ``allow_experiment_seeds`` is set, which
should only happen after the pre-registration is committed.
"""

from __future__ import annotations

import dataclasses
import json
import os
import tempfile
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pickplace.eval.conditions import apply_condition
from pickplace.eval.labels import TruthRecorder, label_trial
from pickplace.eval.trial import TrialResult, run_trial
from pickplace.hal.interface import Backend
from pickplace.planner import Planner
from pickplace.scene import generate_scene
from pickplace.scene.spec import SceneSpec

FIRST_DEV_SEED = 1000


@dataclass(frozen=True)
class TrialSpec:
    method: str
    seed: int
    clutter: int
    condition: str = "standard"
    repeat: int = 0
    model: str = ""  # Claude trials only: the model, or "mock" for the free mock client

    @property
    def trial_id(self) -> str:
        method = f"{self.method}-{self.model}" if self.model else self.method
        return f"{method}_{self.condition}_s{self.seed}_c{self.clutter}_r{self.repeat}"


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def result_to_dict(result: TrialResult) -> dict[str, Any]:
    data = dataclasses.asdict(result)
    data["step_log"] = [dataclasses.asdict(s) for s in result.step_log]
    return data


def run_trials(
    specs: Iterable[TrialSpec],
    out_dir: str | os.PathLike[str],
    *,
    make_backend: Callable[[SceneSpec], Backend],
    make_planner: Callable[[TrialSpec, SceneSpec], Planner],
    allow_experiment_seeds: bool = False,
    log: Callable[[str], None] = print,
) -> list[dict[str, Any]]:
    out = Path(out_dir)
    specs = list(specs)
    if not allow_experiment_seeds:
        reserved = sorted({s.seed for s in specs if s.seed < FIRST_DEV_SEED})
        if reserved:
            raise ValueError(
                f"seeds {reserved[:5]}... are experiment seeds; use seeds >= {FIRST_DEV_SEED}"
            )
    finished = []
    for i, spec in enumerate(specs, 1):
        result_path = out / "results" / f"{spec.trial_id}.json"
        if result_path.exists():
            finished.append(json.loads(result_path.read_text(encoding="utf-8")))
            continue
        scene = generate_scene(spec.seed, spec.clutter)
        planner = make_planner(spec, scene)
        description = ""
        if spec.condition == "language":
            from pickplace.language import describe_target

            description = describe_target(scene) or ""
            if not description:
                raise ValueError(f"no unambiguous description for seed {spec.seed}")
        backend = make_backend(scene)
        hal, perception, fault = apply_condition(spec.condition, backend, scene)
        recorder = TruthRecorder(hal, backend, scene)
        started = time.perf_counter()
        result = run_trial(
            backend, scene, planner, hal=recorder, perception=perception, description=description
        )
        record = getattr(planner, "record", None)
        data = {
            "trial_id": spec.trial_id,
            "spec": dataclasses.asdict(spec),
            "wall_time": time.perf_counter() - started,
            "fault": dataclasses.asdict(fault),
            "description": description,
            "labels": label_trial(result, recorder, record.tool_errors if record else 0),
            **result_to_dict(result),
        }
        if record is not None:
            from pickplace.llm.planner import transcript_lines

            header = {"trial_id": spec.trial_id, **dataclasses.asdict(spec)}
            lines = transcript_lines(record, header)
            _write_atomic(out / "transcripts" / f"{spec.trial_id}.jsonl", "\n".join(lines) + "\n")
            data["claude"] = {
                "model": record.model,
                "prompt_version": record.prompt_version,
                "calls": record.calls,
                "usage": dataclasses.asdict(record.usage),
                "cost": record.cost,
                "tool_errors": record.tool_errors,
                "end_reason": record.end_reason,
                "finish_note": record.finish_note,
            }
        _write_atomic(result_path, json.dumps(data, indent=1, default=str))
        finished.append(data)
        ok = data["labels"]["label"]
        extra = f" ${data['claude']['cost']:.5f}" if "claude" in data else ""
        log(f"[{i}/{len(specs)}] {spec.trial_id}: {ok}, {result.steps} steps{extra}")
    return finished
