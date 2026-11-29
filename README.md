# Claude Pick-and-Place

Can a language model plan robot manipulation as well as a classical pipeline, and where does it break? This project puts Claude in charge of a simulated Franka Panda arm through a small set of tools and compares it, on identical scenes, with a scripted inverse-kinematics baseline.

> **Status (Nov 16, 2026): early build. There are no experimental results yet.**
> Done: hardware abstraction layer, an in-memory test backend, the seeded scene generator, the MuJoCo backend (Panda arm with inverse kinematics, gripper, perception, ground truth and fault hooks), the shared action layer, the grasp planner, baselines B1 and B2, and the success referee, with tests and CI.
> Not done: the Claude planner, fault injector, pose noise, the experiment runner, every experiment.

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
| C-low | Claude with low-level tools: it chooses end-effector coordinates itself |

Every method gets the same seeds, the same perception, the same step budget and the same timeout.

## Planned experiments

Trial counts are plans, not results. They are fixed in `docs/preregistration.md` before anything is run.

| ID | Question |
|---|---|
| E1 | Standard pick-and-place at clutter 0, 3 and 6 |
| E2 | Fault recovery: object slips, object moved after detection, wrong pose reported |
| E3 | Precision: low-level versus high-level tools |
| E4 | Perception error: pose noise at three levels |
| E5 | Run-to-run variance of the Claude planner |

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
  eval/     success referee and the trial runner                  no mujoco
  llm/      Claude planner: tools, tool-use loop, API and mock clients, prices, cost ledger
  sim/      MuJoCo backend: model, inverse kinematics, motion    the only package importing mujoco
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

## How Claude was used

Claude is both the subject of the study (the planner under test) and the main author of the code. The details, including what was decided by a human, are in [docs/claude-usage.md](docs/claude-usage.md).

## Third-party assets

The Franka Emika Panda model in `src/pickplace/sim/assets/franka_emika_panda` is copied unmodified from [MuJoCo Menagerie](https://github.com/google-deepmind/mujoco_menagerie) under the Apache 2.0 licence. The exact commit is recorded in `SOURCE.md` in that folder.

## Known limitations

These are fixed by the design and will be restated next to the results:

- Simulation only. Nothing here has been run on a real robot.
- Perception is the simulator's true object poses, plus controlled noise. There is no camera pipeline.
- The comparison with a larger Claude model uses a small paired sample. It shows direction, it is not a powered test.
