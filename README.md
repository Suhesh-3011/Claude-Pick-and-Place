# Claude Pick-and-Place

Can a language model plan robot manipulation as well as a classical pipeline, and where does it break? This project puts Claude in charge of a simulated Franka Panda arm through a small set of tools and compares it, on identical scenes, with a scripted inverse-kinematics baseline.

> **Status (Dec 1, 2026): complete.** 3,180 trials: 2,190 pre-registered, run after the pre-registration ([docs/preregistration.md](docs/preregistration.md)) was frozen, and 990 exploratory, added by dated amendments and reported separately. Total API cost $7.82. Every number below comes from the saved result files.

## Key findings

- **Standard pick-and-place is solved by everything.** Claude Haiku and both scripted baselines placed the target in all 300 standard scenes, Claude Sonnet in all 30 it ran.
- **When something goes wrong mid-task, Claude recovers; the open-loop script does not.** Under injected faults Haiku recovered in 125 of 150 scenes, the scripted pipeline without checks in 2. A scripted retry loop still did best (150 of 150).
- **Haiku's failures come from one habit.** In 23 of its 25 failed fault scenes it grasped again without reopening the gripper, so the closed fingers pushed the target away. Sonnet always reopened (148 of 150).
- **A short rule in the prompt fixed it, including on scenes it had never seen.** Told to reopen and lift after an empty grasp, and to lift before moving sideways, Haiku recovered in 148 of 150 of the original fault scenes, Sonnet's level at about a fifteenth of the cost. On 100 new scenes, with the test registered before running, it recovered in all 100, against 78 without the rule (p < 0.001) and 98 for the scripted retry loop.
- **Claude is honest about failure,** with 4 false claims of success in 990 trials against 189 in 600 for the script without checks. And it handles targets described in words ("the cube closest to the robot", 149 of 150), which the scripted pipeline cannot do without new code for each kind of description.

| Haiku, target moved after detection: grasps again with a closed gripper and fails | Sonnet, same scene: reopens, lifts, re-detects and succeeds |
|---|---|
| ![Haiku failure](media/C-high-claude-haiku-5-5_fault_moved_s2_c3_r0.gif) | ![Sonnet recovery](media/C-high-claude-sonnet-5-5_fault_moved_s2_c3_r0.gif) |

![Fault recovery](media/fault_recovery.png)

The GIFs are replays of saved trials, checked to end where the recorded trial ended. Details, statistics and limitations follow.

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
| E8 | The E7F rule on 100 new fault scenes, against plain Haiku on the same scenes (hypothesis registered before running) | 200 / 0 |

Budget: $10 in total, enforced by a cost ledger that refuses to start a trial that might not fit. Measured cost per trial on development seeds: Haiku $0.0009, Sonnet $0.018.

## Results

2,190 pre-registered trials (1,200 baseline, 990 Claude), API cost $4.13 (plus $0.09 for the pilot and testing). Full tables: [results/summary.md](results/summary.md). Every failed, false-success or disturbing Claude trial, step by step: [results/digest.md](results/digest.md). Failure analysis: [docs/failure-analysis.md](docs/failure-analysis.md).

**In short:** on the standard task every method succeeds. When something goes wrong mid-task, Claude recovers where the open-loop script cannot, but a scripted retry loop still beats Claude Haiku, and Haiku's failures come from one identifiable habit: grasping again without reopening the gripper. Claude almost never claims a success it did not achieve. In exploratory follow-ups, a short rule in the prompt removed that habit and lifted Haiku to Sonnet's level at a fifteenth of the cost, and Claude handled targets described in words, which the scripted pipeline cannot do without new code.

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

### Exploratory experiments

Added after the freeze by dated amendments 1, 3 and 4 ([docs/preregistration.md](docs/preregistration.md)) and kept apart from the results above. E7F was designed after seeing E2's failures and tested on the same scenes; E8 then tested the unchanged rule on 100 new scenes, with its hypothesis and test registered before it ran.

| Experiment | Result |
|---|---|
| **E8**: the same rule on 100 new scenes (seeds never used before; target moved or wrong first pose), registered before running | **100/100**, against 78/100 for plain Haiku on the same scenes (22 scenes fixed, none lost; exact McNemar p < 0.001) and 98/100 for B2. All 22 plain-Haiku failures involved grasping again with a closed gripper; with the rule, no trial did |
| **E7F**: Haiku with a gripper rule in the prompt (after an empty grasp, open and lift before anything else; includes E7's lift-first rule) on E2's 150 fault scenes | **148/150**, against 125/150 without the rule (24 scenes fixed, 1 lost; exact McNemar p < 0.001). Haiku never again grasped with a closed gripper (0 of 150 trials, against 37 of 150 without the rule). Same cost per trial, about $0.002 |
| **E2X**: Sonnet on all 150 fault scenes (90 added to its 60) | **148/150**, against Haiku 125/150 (p < 0.001) and B2 150/150 (p = 0.5). About $0.025 to $0.035 per trial, 13 to 17 times Haiku's cost |
| **E7**: Haiku with a lift-first rule on E1's 200 scenes at clutter 3 and 6 | Success unchanged (200/200 both), but **no object disturbed** (0/200, against 9/200; p = 0.004). Slightly less precise (median 2.9 mm against 2.5 mm) |
| **E6**: the target described in words ("the cube closest to the robot", "the object furthest to the left"), never named, on 150 new scenes | **149/150**. The one failure picked the wrong object, from a slip in its own reasoning; it reported success. The scripted pipeline cannot do this task without new code for every kind of description |

The fault-recovery figure under Key findings shows these results per fault. The two scenes that both Haiku with the rule and Sonnet failed are the same wrong-pose scene (seed 28): the first, deliberately misplaced descent knocked the cylinder onto its side, where a top-down grasp cannot take it. B2 succeeded on that scene, and we could not find why its first attempt did not tip the cylinder.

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
docs/       architecture, pre-registration, failure analysis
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
scripts\run_extra.bat
python -m pickplace.analysis runs/experiments > results.md
python -m pip install -e ".[media]"
python -m pickplace.plots runs/experiments --out media
python -m pickplace.digest runs/experiments > digest.md
python -m pickplace.sim.replay runs/experiments/results/<trial id>.json
```

On Linux or macOS use `scripts/run_all.sh` and `scripts/run_extra.sh` instead of the `.bat` files. `requirements-lock.txt` lists the exact package versions the results were produced with.

`run_all.bat` runs every pre-registered experiment and `run_extra.bat` every exploratory one; both can be stopped and restarted without repeating or re-paying for a finished trial. Every Claude trial is saved with its full transcript, so the tables can be re-checked and any trial replayed as a GIF without calling the API again.

## How Claude is used

Claude is the robot's high-level planner. It never controls joints or sees images: it decides what to do next by calling tools, and the robot carries each call out in the simulator.

**The loop.** Each trial is one conversation through the Anthropic Messages API with tool use:

1. Claude receives a fixed system prompt (how the world, the gripper and the step budget work), the tool definitions, and a task message: the target's name (or, in E6, a description of it), the zone, the tolerance and the budget. It is never told where objects are.
2. Claude replies with one or more tool calls. Each call is executed on the robot, uses one step from the 25-step budget, and returns a short JSON result (positions in metres to 1 mm, angles in radians, steps left).
3. Claude reads the results and decides the next calls, until it calls `finish` with its own verdict on whether it succeeded. The simulator's referee then judges the trial independently.

**Tools.**

| Tool | What it does |
|---|---|
| `detect` | Lists every object with its name, shape, size and pose |
| `plan_grasp` | Gripper position and angle for a top-down grasp of a named object, and the clearance to its neighbours (not given to C-low) |
| `move_to` | Moves the gripper in a straight line to a position and angle; reports reached, blocked or unreachable |
| `grasp` / `release` | Closes or opens the gripper; `grasp` reports whether something is held |
| `verify` | Looks again and reports how far the target is from the zone (in E6, which objects are in the zone) |
| `finish` | Ends the trial with Claude's verdict; uses no step |

**Variants.**

| Method | Model | Difference |
|---|---|---|
| C-high | Haiku 5.5 (all experiments), Sonnet 5.5 (paired subset, E2X) | All tools |
| C-low | Haiku 5.5, Sonnet 5.5 | No `plan_grasp`; the prompt describes the gripper's geometry and Claude works out grasps itself |
| C-high-lift (E7) | Haiku 5.5 | C-high plus one motion rule: lift straight up after grasping |
| C-high-regrasp (E7F) | Haiku 5.5 | C-high plus a gripper rule: after an empty grasp, open and lift before anything else, and check the gripper is open before descending; also includes the E7 lift-first rule |

**Settings.** At most 30 turns and 1,024 output tokens per reply; extended thinking off (for Sonnet, the API's `between_tools` setting); prompt caching on the system prompt, tools and conversation, which served about 90% of input tokens from cache across all trials. A cost ledger enforces the $10 budget before every trial. Prompts and tool definitions are in `src/pickplace/llm/`; every trial records a hash of them, its token usage and cost, and its full transcript.

**What Claude is compared with.** Two scripted baselines (B1, B2) use the same tools in a fixed order, so every method faces the same scenes, perception, faults, step budget and referee.

## Licence

MIT, see [LICENSE](LICENSE).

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
- The gripper rule was always tested together with the lift-first rule, so their separate effects on fault recovery are not known. It was confirmed on new scenes (E8), but only for the two fault types it was written for; the lift-first rule (E7) was tested only on the scenes that motivated it.
- E6's descriptions are spatial only (nearest, furthest, left, right), chosen so the referent is never ambiguous; real instructions are messier.
- Replays on a different operating system can diverge when an object tumbles, because small floating-point differences grow; the replay tool checks the end state and warns when it does not match.
