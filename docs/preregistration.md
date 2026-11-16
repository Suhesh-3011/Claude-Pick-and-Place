# Pre-registration

Status: **template, not yet registered.** This file is completed and committed at the Nov 24 checkpoint, before any experiment is run. After that commit it changes only through dated amendments at the bottom.

## 1. Hypotheses

To be written before the pilot numbers are seen for anything other than cost.

## 2. Task and success criterion

Pick the named target and place it in the zone. Success: the target is at rest within 2 cm of the zone centre, judged from simulator state. Step budget: 25 tool calls per trial.

Frozen values to record here on Nov 24: scene configuration, "at rest" thresholds, motion tolerances, time limits.

## 3. Methods

B1, B2, C-high, C-low as defined in the README. Models and exact model IDs to record here.

## 4. Scenes and seeds

List of seeds per experiment and the commit hash of the frozen scene files under `data/scenes/`.

## 5. Experiments and trial counts

| ID | Conditions | Seeds | Trials | Model |
|---|---|---|---|---|
| E1 | | | | |
| E2 | | | | |
| E3 | | | | |
| E4 | | | | |
| E5 | | | | |

## 6. Metrics

- Success rate with Wilson 95% intervals, per clutter level and fault type
- Paired comparison on shared seeds (McNemar test)
- Placement error in mm
- Steps, wall time, tokens, cost, cost per success
- False-success rate: the planner reports done but the simulator says failed
- Failure label on every trial, assigned from simulator state

## 7. Analysis plan

Which comparisons are primary, which are exploratory, and how multiple comparisons are handled.

## 8. Exclusions and reruns

When a trial may be rerun (infrastructure failure only) and how that is logged.

## 9. Budget

Hard cap and per-bucket caps, with measured per-trial cost from the pilot.

## Amendments

None.
