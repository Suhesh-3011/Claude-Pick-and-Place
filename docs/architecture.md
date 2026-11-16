# Architecture

Status: accepted on Nov 16, 2026 as the working design. Numeric defaults can change until the Nov 24 checkpoint, when they are frozen.

## Design decisions

| # | Decision | Why |
|---|---|---|
| P1 | **Cartesian-level HAL.** Planners command end-effector poses and the gripper. Inverse kinematics lives inside the simulator backend. | Both Claude tool sets and both baselines think in end-effector poses. A real Franka also offers Cartesian control, so the boundary is realistic. A joint-level HAL would need a second kinematic model of the arm outside MuJoCo. |
| P2 | **Four ports, three audiences.** `RobotHAL` and `Perception` go to planners, `GroundTruth` to the referee, `FaultPort` to the fault injector. | Failure labels come from simulator state, not from the planner's own report. Splitting the ports makes that structural: planner code is never handed true poses. |
| P3 | **Perception errors above the HAL, physical faults below.** Pose noise and wrong-pose faults are wrappers around `Perception`. Slips and moved objects go through `FaultPort`. | Noise is then identical for every method by construction, and testable without a simulator. |
| P4 | **Scenes are data.** The generator emits a `SceneSpec`; a backend builds its world from it. Experiment scenes are saved as JSON and committed with the pre-registration. | Every method provably gets the same scene, and results do not depend on the generator code staying unchanged. |
| P5 | **Time limits in simulator seconds.** Wall time is recorded but never decides an outcome. | Outcomes do not depend on how fast or how busy the machine is. |

## Layers

```
planners      B1, B2 (scripted)          C-high, C-low (Claude + tools)
                  |                               |
skills        motion primitives, grasp planner, tool layer
                  |
              perception wrappers (noise, wrong pose)        fault injector ---+
------------------|------------------------------------------------------------|---  HAL boundary
ports         RobotHAL + Perception      GroundTruth (referee)      FaultPort
                  |                          |                        |
backend       MuJoCo backend: model built from SceneSpec, IK, controllers, physics
```

## The ports

Defined in `src/pickplace/hal/interface.py`; data types in `src/pickplace/hal/types.py`.

| Port | Methods | Given to |
|---|---|---|
| `RobotHAL` | `reset`, `get_state`, `move_ee`, `open_gripper`, `close_gripper`, `wait` | planners |
| `Perception` | `detect` (name, pose, size and shape of each object) | planners |
| `GroundTruth` | `object_states`, `contacts` | success checker, failure labeller |
| `FaultPort` | `displace_object`, `set_grip_strength` | fault injector |

Conventions every backend follows:

- Commands block until they finish or time out, then return a result. No callbacks, no threads.
- `move_ee` moves in a straight line. A collision is not reported directly: the planner sees what a real robot would see, a `timeout` with a position error. The true contact list goes to the referee only.
- Physical failure is reported in the result. Exceptions are for programming errors only.
- `detect` returns objects sorted by name, so order carries no information about which one is the target.
- The target zone is part of the task description, not something perceived.
- Units are SI. The world frame has its origin at the robot base, z up. Quaternions are (w, x, y, z).

## Scenes

`generate_scene(seed, clutter)` in `src/pickplace/scene/generator.py` is a pure function. For one seed, the target and the zone are identical at every clutter level, and scenes are nested: the distractors at clutter 3 are the first three at clutter 6. Raising clutter on a seed only adds objects, so clutter comparisons are paired.

Current defaults (tunable until Nov 24): objects are 4 cm cubes and 4 cm by 5 cm cylinders in six colours; centres fall in a 30 cm by 50 cm region in front of the robot; footprints are at least 3 cm apart; the target starts at least 15 cm from the zone.

## The MuJoCo scene

`build_model(scene)` in `src/pickplace/sim/model.py` loads the Panda description unmodified and adds everything else in code: the table (its top is the plane the robot stands on), a floor 0.75 m below, one free body per object, a marker for the zone, a `grasp` site midway between the fingertip pads, lights and an `overview` camera. A `home` keyframe puts the arm in its home pose with the gripper open and every object where the scene says.

Contact settings chosen for grasping (tunable until Nov 24): elliptic friction cones with `impratio` 10, object and table friction 1.0, torsional friction enabled on objects.

Measured on MuJoCo 4.0.1, seed 0 at clutter 6: objects stay within 0.02 mm of their scene position over 60 simulated seconds. Cylinders resting on a flat face jitter at about 0.2 mm/s without moving anywhere, so the "at rest" speed threshold must sit above that.

## Motion in MuJoCo

`MuJoCoBackend` in `src/pickplace/sim/backend.py` implements all four ports on one simulation.

- **`move_ee`** draws a straight line from the current commanded pose to the target and walks a waypoint along it with a minimum-jerk profile, so `speed` is the average speed. At 100 Hz it takes one damped-least-squares IK step toward the waypoint (`sim/ik.py`) and sends the joint angles to the Panda's position actuators. The spare seventh degree of freedom pulls gently toward the home posture.
- **Statuses.** `out_of_workspace`: the target is outside the allowed box; nothing moves. `unreachable`: IK cannot solve the target from the current posture; nothing moves. `timeout`: the arm did not arrive within the time limit, for example because something is in the way; the arm then holds wherever it actually is instead of continuing to push. `reached`: within 1 mm and 0.02 rad of the target with the arm stopped.
- **Gravity compensation** is switched on for the robot's bodies, as a real Franka's controller does. Without it the arm sags by a few millimetres.
- **Gripper.** `close_gripper` reports `holding` when the fingers stop more than 5 mm apart. The Menagerie gripper squeezes with about 1 N per finger, which drops a 50 g object in a fast move, so its gains are multiplied by 10 in code (about 10 N per finger, closer to a real Franka hand). `set_grip_strength` scales those gains for fault injection.
- **Known limit: wrist yaw.** IK is local, so a top-down target whose yaw is more than about 90 degrees from the home yaw can be `unreachable` because the wrist joint would have to cross its limit. The gripper is symmetric, so every grasp has an equivalent yaw inside that range (0 to pi). The grasp planner must choose it.
- **Determinism.** No randomness and no wall-clock time are involved. On one machine the same commands give bit-identical state, which is tested. Across machines the last bits of floating-point results can differ, so outcomes should agree but are not guaranteed to be bit-identical.

Development checks on MuJoCo 4.0.1 (these exercise the backend; they are not experimental results and not a baseline):

- 150 of 150 random free-space moves with yaw inside the supported range reached their target, each within 1 mm.
- A fixed test script (move over the target, descend, close, lift, carry, lower, open) placed the target within 5.1 mm of the zone centre on seeds 0 to 29 at clutter 0, 3 and 6. The script has no collision avoidance and nudged a distractor on one of those seeds.
- A trial of about 10 simulated seconds runs in under half a second of wall time.

## Actions, baselines and the referee

**Task** (`pickplace/task.py`). What a planner is told: the target's name, the zone, the tolerance, the table height and the step budget. It contains no object poses.

**Actions** (`pickplace/skills/actions.py`). The six high-level actions shared by the baselines and the high-level Claude tools: `detect`, `plan_grasp`, `move_to`, `grasp`, `release`, `verify`. Each call uses one step of the trial's budget and is logged; when the budget is used up the next call raises and nothing moves. `Actions` holds only the robot and perception ports, so `verify` re-detects through perception and can be wrong when perception is wrong.

**Grasp planner** (`pickplace/skills/grasp.py`). Top-down grasps from detections. For a box it considers the two ways of closing on parallel faces; for a cylinder, every 15 degrees. It keeps the options the gripper can span and picks the one whose open fingers are clear of the other detected objects, preferring the yaw nearest home once clearance is sufficient. Yaw is always in 0 to pi.

**Baselines** (`pickplace/baselines/scripted.py`). One fixed sequence: detect, plan_grasp, move above, descend, grasp, lift, carry, lower, release, retreat (10 steps).
- B1 runs it once, open loop, and always reports success because it checks nothing.
- B2 checks every result, adds `verify` (11 steps), and starts over when a move, the grasp or the verification fails, up to 3 retries inside the same budget. If it gives up it says so.

**Referee** (`pickplace/eval/success.py`). After a 1 s settle, a trial succeeds when the target's centre is within tolerance of the zone centre in the table plane, the target is at rest (under 5 mm/s and 0.1 rad/s), and it is touching the table and not the robot. Only ground truth is read.

**Trial runner** (`pickplace/eval/trial.py`). `run_trial(backend, scene, planner)` resets, runs the planner on `Actions`, settles, asks the referee, and records steps, attempts, simulated time, whether the planner's claim was false, and how far the most-disturbed distractor moved. The robot and perception ports can be swapped for wrappers (noise, faults) without touching planner or referee.

Development check on MuJoCo 4.0.1, development seeds 1000 to 1049 (not experiment seeds, not results):

- Without faults, B1 and B2 both succeeded on 50 of 50 seeds at clutter 0, 3 and 6, with a median placement error near 2 mm and no distractor moved more than 5 mm.
- With the target moved 8 cm right after its first detection, B1 succeeded on 0 of 50 and reported success every time; B2 succeeded on 50 of 50 using 18 steps.

- Crowding does not change this. On development seeds 1000 to 1039, with the gap between objects cut from 3 cm to 0.5 cm, 11 distractors and a 20 cm by 30 cm region, B1 and B2 still succeeded on 40 of 40. The only visible effect was a distractor pushed more than 5 mm in 5 of those 40 trials.

What this means for the design: with exact perception the baselines are at the ceiling however cluttered the table is, so success rate alone will not separate methods in the standard condition. Differences will have to show in the fault, noise and low-level-tool conditions, in side effects such as disturbed distractors, and in steps and cost. This is an open design question for the Nov 24 checkpoint.

## Rules enforced by tests

- No module outside `pickplace/sim` imports `mujoco` (`tests/unit/test_import_boundary.py`).
- The same seed gives a byte-identical scene, checked against a stored hash.
- The fake backend implements all four ports, so everything above the HAL is tested without MuJoCo.
- In MuJoCo, objects settle where the scene put them, touch only the table, and two runs of the same scene give bit-identical state (`tests/sim/test_model.py`).
- Each action costs exactly one step, the budget is enforced, B1 and B2 complete the task on both backends, and B2 recovers from a moved object where B1 does not (`tests/unit/test_actions_and_baselines.py`, `tests/sim/test_baselines.py`).
- The MuJoCo backend implements all four ports; each motion status, the gripper, both fault hooks, reset and repeatability are covered (`tests/sim/test_backend.py`, `tests/sim/test_ik.py`).

## Backends

| Backend | Purpose | State |
|---|---|---|
| `pickplace.hal.fake.FakeBackend` | Fast deterministic tests. Kinematic, no collisions, not physics. Never used for results. | done |
| `pickplace.sim.backend.MuJoCoBackend` (MuJoCo 4.0.1, Franka Panda from MuJoCo Menagerie) | All experiments | done: all four ports, tested |

## Not decided yet

- Whether to change the standard task given the ceiling above. Closer spacing was tried and does not help. Candidates that target the Claude planners instead: a long block that fits the gripper one way, and look-alike distractors.
- Which seeds are development seeds and which are experiment seeds. So far all development checks used seeds 1000 and up.
- Fault trigger rules (when a slip or displacement fires), and the grip-strength value that counts as a slip fault.
- Whether the low-level Claude tools map yaw into the supported range automatically or leave that to the model.
- Tool schemas shown to Claude, and units and rounding in tool results.
- Exact tolerances for "reached" and "at rest": set from the pilot, frozen Nov 24.
