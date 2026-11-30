# Failure analysis

Status: **experiments running (Nov 30). Every section below stays empty until the results are in.**

Observations from the pilot (development seeds, not results): Haiku often sent 2 or 3 actions in one message before seeing the earlier results (68 of 157 messages), and in 2 of 21 trials moved sideways straight after grasping instead of lifting first; in one of them it pushed another object 69 mm and still reported success, which the success criterion alone does not catch. The "disturbed" flag and the clean-success metric were added to the pre-registration because of this.

## Failure labels

Every trial gets exactly one label, assigned by `src/pickplace/eval/labels.py` from simulator state, never from the planner's own report. After every robot action the runner records how high each object is above where it started and how high the gripper is.

| Label | Rule |
|---|---|
| success | Target at rest within 2 cm of the zone centre, and no other object moved more than 1 cm |
| success_disturbed | Target placed successfully, but another object moved more than 1 cm |
| no_grasp | The gripper never closed |
| wrong_target | Another object was lifted more than 1 cm and the target never was |
| grasp_failed | The gripper closed, but the target was never lifted more than 1 cm |
| dropped | The target was lifted, then was back on the table before any release while the gripper was still more than 3 cm above it |
| placed_out_of_tolerance | The target was carried and released, but did not end at rest in the zone |

Flags that can apply alongside any label: **false success** (the planner said it succeeded, the referee says no), **budget exhausted** (25 steps used), **blocked move** (a move stopped early, usually a collision), **tool errors** (malformed or disallowed calls) and **disturbed** (another object moved more than 1 cm).

## Results by label

Empty until experiments are run.

## Precise manipulation

Empty until experiments are run. This section will cover where the low-level Claude planner loses accuracy and why.

## Fault recovery

Empty until experiments are run.

## Representative transcripts

Empty until experiments are run.
