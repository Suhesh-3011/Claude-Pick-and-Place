# Failure analysis

Status: **template. No experiments have been run, so there is nothing to analyse yet.**

## Failure labels

Every trial gets exactly one outcome label, assigned from simulator state, never from the planner's own report.

| Label | Meaning |
|---|---|
| success | Target at rest within tolerance of the zone centre |
| wrong target | A different object was moved |
| grasp failed | The gripper closed without securing the target |
| dropped in transit | The target was lifted, then lost before release |
| collision | The arm or the held object struck something it should not have |
| placed out of tolerance | The target was released but came to rest outside the zone tolerance |
| false verify | The planner reported success and the simulator disagrees |
| step budget exhausted | 25 tool calls used without finishing |
| invalid tool call | The planner issued a malformed or disallowed call |

The precise rule for each label is added here when the labeller is written.

## Results by label

Empty until experiments are run.

## Precise manipulation

Empty until experiments are run. This section will cover where the low-level Claude planner loses accuracy and why.

## Fault recovery

Empty until experiments are run.

## Representative transcripts

Empty until experiments are run.
