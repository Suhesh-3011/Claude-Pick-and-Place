# Claude Pick-and-Place

Can a language model plan robot manipulation as well as a classical pipeline, and where does it break? This project puts Claude in charge of a simulated Franka Panda arm through a small set of tools and compares it, on identical scenes, with a scripted inverse-kinematics baseline.

> **Status (Nov 30, 2026): experiments running. There are no experimental results yet.**
> The pre-registration ([docs/preregistration.md](docs/preregistration.md)) was frozen on Nov 30, before any experiment trial was run. Everything needed for the experiments is built and tested; the results section is filled in only from the actual runs.

## Research question

How does an LLM planner compare with a classical pipeline on success rate, steps and cost, where does it fail on precise manipulation, and can it recover from faults that a scripted pipeline cannot?

## Task

Pick a named target object and place it inside a target zone. A trial succeeds when the object is at rest within 2 cm of the zone centre, judged from simulator state. Scenes have 0, 3 or 6 distractor objects. Each trial has a budget of 25 tool calls.

## Methods compared

| ID | Method |
|---|---|
| B1 | Scripted baseline: inverse kinematics and a top-down grasp planner, no recovery |
| B2 | The same baseline with a verify-and-retry loop |
| C-high | Claude with high-level tools: detect, plan_grasp, move_to, grasp, release, verify |
| C-low | Claude without the grasp planner: it works out where and how to grip from the detections and the gripper's geometry |

Every method gets the same seeds, the same perception, the same step budget and the same timeout.

## Experiments

Fixed in [docs/preregistration.md](docs/preregistration.md) before any experiment trial was run. Claude runs on Claude Haiku 5.5 for every experiment, and on Claude Sonnet 5.5 for a paired subset. Baselines run on every scene.

| ID | Question | Claude trials (Haiku / Sonnet) |
|---|---|---|
| E1 | Standard pick-and-place at clutter 0, 3 and 6 | 300 / 30 |
| E2 | Fault recovery: target moved after detection, wrong first pose, slip while carrying | 150 / 60 |
| E3 | Precision: Claude without the grasp planner (C-low) | 150 / 60 |
| E4 | Perception noise at three levels | 150 / 0 |
| E5 | Run-to-run agreement: 30 scenes, 3 repeats | 90 / 0 |

Exploratory experiments, added on Nov 30 by a dated amendment and reported separately:

| ID | Question | Claude trials (Haiku / Sonnet) |
|---|---|---|
| E2X | Sonnet on all 150 fault scenes of E2 | 0 / 90 more |
| E6 | The target described in words ("the cube closest to the robot"), which the scripted pipeline cannot read | 150 / 0 |
| E7 | One added motion rule aimed at the failure seen in the pilot | 200 / 0 |
| E7F | Gripper rules aimed at the habit behind Haiku's fault failures, on E2's fault scenes (decided after seeing E2) | 150 / 0 |

Budget: $10 in total, enforced by a cost ledger that refuses to start a trial that might not fit. Measured cost per trial on development seeds: Haiku $0.0009, Sonnet $0.018.

## Results

None yet. This section stays empty until the experiments have actually been run.

## Architecture

Planners never touch the simulator. They talk to a hardware abstraction layer (HAL) with four narrow ports, and only one package, `pickplace/sim`, is allowed to import MuJoCo. Success and failure labels are computed from a ground-truth port that planner code is never given, so a label cannot depend on what the planner claims. See [docs/architecture.md](docs/architecture.md).

```
src/pickplace/
  hal/      types, the four ports, an in-memory fake backend     no mujoco
  scene/    scenes as data and the seeded generator              no mujoco
  skills/   the six shared actions and the grasp planner          no mujoco
  baselines/ B1 and B2                                            no mujoco
  eval/     referee, conditions (faults, noise), failure labels, runner   no mujoco
  llm/      Claude planner: tools, tool-use loop, API and mock clients, prices, cost ledger
  experiments.py, run_experiment.py   the pre-registered experiments
  analysis.py, plots.py, digest.py    results tables and tests, figures, behaviour digest
  sim/      MuJoCo backend: model, inverse kinematics, motion, replay to GIF   the only package importing mujoco
            assets/franka_emika_panda/   Panda model from MuJoCo Menagerie (Apache 2.0)
tests/unit/ runs anywhere, no simulator needed
tests/sim/  needs mujoco==4.0.1
docs/       architecture, pre-registration, failure analysis, how Claude was used
```

## Quick start

Windows Command Prompt, Python 3.11:

```bat
python -m venv .venv
.venv\Scripts\activate
python -m pip install -e ".[dev,sim,claude]"
pytest
python -m pickplace.scene --seed 0 --clutter 3
python -m pickplace.sim.view --seed 0 --clutter 6
python -m pickplace.run --methods B1 B2 C-high --seeds 1000-1002 --clutter 0 3 6
```

The last command runs the baselines and a free mock of the Claude planner. Add `--real` to call the API: that needs `ANTHROPIC_API_KEY` in a `.env` file (copy `.env.example`) and charges `runs/ledger.json`, which refuses to start a trial once its budget bucket is full.

The scene command prints one generated scene as JSON; the same seed always gives the same bytes. The view command opens that scene in the MuJoCo viewer with the arm holding its home pose.

### Reproducing the experiments

```bat
scripts\run_all.bat
python -m pickplace.analysis runs/experiments > results.md
python -m pip install -e ".[media]"
python -m pickplace.plots runs/experiments --out media
python -m pickplace.digest runs/experiments > digest.md
python -m pickplace.sim.replay runs/experiments/results/<trial id>.json
```

`run_all.bat` runs every pre-registered experiment and can be stopped and restarted without repeating or re-paying for a finished trial. Every Claude trial is saved with its full transcript, so the tables can be re-checked and any trial replayed as a GIF without calling the API again.

## How Claude was used

Claude is both the subject of the study (the planner under test) and the main author of the code. The details, including what was decided by a human, are in [docs/claude-usage.md](docs/claude-usage.md).

## Third-party assets

The Franka Emika Panda model in `src/pickplace/sim/assets/franka_emika_panda` is copied unmodified from [MuJoCo Menagerie](https://github.com/google-deepmind/mujoco_menagerie) under the Apache 2.0 licence. The exact commit is recorded in `SOURCE.md` in that folder.

## Known limitations

These are fixed by the design and will be restated next to the results:

- Simulation only. Nothing here has been run on a real robot.
- Perception is the simulator's true object poses, plus controlled noise. There is no camera pipeline.
- One task family (top-down pick-and-place of small cubes and cylinders) and one robot.
- The faults are injected at fixed points of the task, and each trial has at most one.
- The comparison with a larger Claude model uses a small paired sample. It shows direction, it is not a powered test.
