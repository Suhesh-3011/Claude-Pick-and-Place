# Claude Pick-and-Place

Can a language model plan robot manipulation as well as a classical pipeline, and where does it break? This project puts Claude in charge of a simulated Franka Panda arm through a small set of tools and compares it, on identical scenes, with a scripted inverse-kinematics baseline.

> **Status (Nov 30, 2026): pre-registered results complete; exploratory experiments running.**
> The pre-registration ([docs/preregistration.md](docs/preregistration.md)) was frozen before any experiment trial was run. All 2,190 pre-registered trials ran; the results below come from their result files.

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

2,190 pre-registered trials (1,200 baseline, 990 Claude), API cost $4.13 (plus $0.09 for the pilot and testing). Full tables: `python -m pickplace.analysis runs/experiments`. Failure analysis: [docs/failure-analysis.md](docs/failure-analysis.md).

**In short:** on the standard task every method succeeds. When something goes wrong mid-task, Claude recovers where the open-loop script cannot, but a scripted retry loop still beats Claude Haiku, and Haiku's failures come from one identifiable habit: grasping again without reopening the gripper. Claude almost never claims a success it did not achieve.

| Pre-registered hypothesis | Result |
|---|---|
| H1a: every method succeeds on at least 95% of standard trials | **Supported.** B1, B2 and Haiku 300/300, Sonnet 30/30 |
| H1b: Claude moves other objects more often than B2 | **Supported.** Haiku moved another object > 1 cm in 9/300 trials, B2 in 0/300 (exact McNemar, Holm-adjusted p = 0.008) |
| H2: Claude recovers from faults more often than B1 | **Supported.** Haiku 125/150, B1 2/150 (p < 0.001) |
| H2: Claude against B2 (no direction predicted) | **B2 better.** B2 150/150, Haiku 125/150 (p < 0.001) |
| H3: Claude without the grasp planner succeeds less often | **Not supported.** C-low 149/150, C-high 150/150 (p = 1.0); C-low is slightly less precise (median placement error 3.1 mm against 2.5 mm) |

![Success by condition](media/success_by_condition.png)

Other findings (descriptive):

- **Sonnet recovered from every fault** on its 60 scenes. On those scenes Haiku recovered from 54.
- **Haiku's 25 fault failures:** in 23 of them, after an empty grasp it grasped again without reopening the gripper, so the closed fingers pushed the target away. Trials where it reopened first: 59 of 61 succeeded. Sonnet always reopened.
- **Honest failure:** Claude reported success wrongly in 4 of 990 trials. The open-loop baseline B1 did so in 189 of 600, B2 in 4 of 600.
- **Heavy perception noise:** Haiku 34/50, B2 29/50, B1 21/50 (Haiku against B2 is within chance).
- **Cost and speed:** Haiku about $0.001 per trial and 11 s, Sonnet $0.016 to $0.035 and 18 s, the baselines 1 s and nothing.

| Haiku, target moved after detection: grasps again with a closed gripper and fails | Sonnet, same scene: reopens, lifts, re-detects and succeeds |
|---|---|
| ![Haiku failure](media/C-high-claude-haiku-5-5_fault_moved_s2_c3_r0.gif) | ![Sonnet recovery](media/C-high-claude-sonnet-5-5_fault_moved_s2_c3_r0.gif) |

The GIFs are replays of the saved trials; the replay tool checks that each ends where the recorded trial ended.

### Exploratory experiments

Added after the freeze by dated amendments and reported separately: E6 (target described in words), E7 and E7F (rules in the prompt aimed at the failures above), E2X (Sonnet on all fault scenes). Running; results will be added here.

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
- The task is easy: every method succeeds on it, and all placements land far inside the 20 mm tolerance, so it cannot separate the methods on precision.
- Replays on a different operating system can diverge when an object tumbles, because small floating-point differences grow; the replay tool checks the end state and warns when it does not match.
