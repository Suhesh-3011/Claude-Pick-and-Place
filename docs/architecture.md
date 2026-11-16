# Architecture

Status: accepted on Nov 16, 2026 as the working design. Numeric defaults can change until the Nov 24 checkpoint, when they are frozen.

## Design decisions

| # | Decision | Why |
|---|---|---|
| P1 | **Cartesian-level HAL.** Planners command end-effector poses and the gripper. Inverse kinematics lives inside the simulator backend. | Both Claude tool sets and both baselines think in end-effector poses. A real Franka also offers Cartesian control, so the boundary is realistic. A joint-level HAL would need a second kinematic model of the arm outside MuJoCo. |
| P2 | **Four ports, three audiences.** `RobotHAL` and `Perception` go to planners, `GroundTruth` to the referee, `FaultPort` to the fault injector. | Failure labels come from simulator state, not from the planner's own report. Splitting the ports makes that structural: planner code is never handed true poses. |
| P3 | **Perception errors above the HAL, physical faults below.** Pose noise and wrong-pose faults are wrappers around `Perception`. Slips and moved objects go through `FaultPort`. | Noise is then identical for every method by construction, and testable without a simulator. |
| P4 | **Scenes are data.** The generator emits a `SceneSpec`; a backend builds its world from it. Experiment scenes are saved as JSON and committed with the pre-registration. | Every method provably gets the same scene, and results do not depend on the generator code staying unchanged. |
| P5 | **Time limits in simulator seconds.** Wall time is recorded but never decides an outcome. | The same trial gives the same result on a laptop and in CI. |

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
| `Perception` | `detect` | planners |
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

## Rules enforced by tests

- No module outside `pickplace/sim` imports `mujoco` (`tests/unit/test_import_boundary.py`).
- The same seed gives a byte-identical scene, checked against a stored hash.
- The fake backend implements all four ports, so everything above the HAL is tested without MuJoCo.
- In MuJoCo, objects settle where the scene put them, touch only the table, and two runs of the same scene give bit-identical state (`tests/sim/test_model.py`).

## Backends

| Backend | Purpose | State |
|---|---|---|
| `pickplace.hal.fake.FakeBackend` | Fast deterministic tests. Kinematic, no collisions, not physics. Never used for results. | done |
| `pickplace.sim` (MuJoCo 4.0.1, Franka Panda from MuJoCo Menagerie) | All experiments | scene model done (`sim/model.py`); the four ports, IK and motion are not built yet |

## Not decided yet

- Fault trigger rules (when a slip or displacement fires).
- Tool schemas shown to Claude, and units and rounding in tool results.
- Exact tolerances for "reached" and "at rest": set from the pilot, frozen Nov 24.
