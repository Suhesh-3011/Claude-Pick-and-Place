# Failure analysis

Status: **complete (Dec 1, 2026).** The pre-registered results come first; the exploratory experiments (amendments 1, 3 and 4) are in their own section at the end.

All numbers here come from the result files of the frozen pre-registered run (2,190 trials) and can be regenerated with `python -m pickplace.analysis` and `python -m pickplace.digest`. "Haiku" and "Sonnet" mean the C-high method on Claude Haiku 5.5 and Claude Sonnet 5.5 unless C-low is named.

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

| Method | Trials | success | success_disturbed | grasp_failed | dropped | placed_out_of_tolerance |
|---|---|---|---|---|---|---|
| B1 | 600 | 411 | 0 | 129 | 55 | 5 |
| B2 | 600 | 571 | 2 | 4 | 2 | 21 |
| C-high Haiku | 690 | 615 | 28 | 32 | 2 | 13 |
| C-high Sonnet | 90 | 89 | 1 | 0 | 0 | 0 |
| C-low Haiku | 150 | 147 | 2 | 1 | 0 | 0 |
| C-low Sonnet | 60 | 59 | 1 | 0 | 0 | 0 |

(C-high Haiku includes the 90 repeat trials of E5. No trial was labelled no_grasp or wrong_target.)

What the labels say, in short:

- **The scripted pipeline fails by not noticing.** B1 has no checks, so every fault ends in a failure it reports as a success (189 false successes in 600 trials). B2's failures are almost all under heavy perception noise, where its retries run out of steps (36 trials used the whole 25-step budget).
- **Claude fails by mishandling the gripper,** and mostly notices. Haiku's 32 grasp failures are 24 fault trials, almost all of them grasping again with a closed gripper (next section), and 8 under perception noise. It never ran out of steps: when it judged that the remaining budget could not finish the task, it stopped and reported failure.
- **Claude disturbs other objects more often.** 28 Haiku trials succeeded but moved another object by more than 1 cm; B2 did so in 2.

## Fault recovery

Under the three injected faults (E2, 150 scenes each), B1 recovered from none except 2 wrong-pose scenes where the 4 cm error still caught the target, B2 recovered from all 150, Haiku from 125 and Sonnet from all 60 of its scenes.

| Fault | B1 | B2 | Haiku | Sonnet (seeds 0-19) |
|---|---|---|---|---|
| Target moved after the first detection | 0/50 | 50/50 | 35/50 | 20/20 |
| First reported pose 4 cm off | 2/50 | 50/50 | 40/50 | 20/20 |
| Grip released while carrying | 0/50 | 50/50 | 50/50 | 20/20 |

Haiku handled the slip every time: the drop is obvious (the next verify shows the target far from the zone) and the object lands upright and free. Its 25 failures all came from the two faults where the first grasp closes on empty air.

**The habit behind the failures: grasping again with a closed gripper.** When a grasp comes back empty, the result says so plainly (`"holding": false, "gripper_width": 0.0`). B2 always opens the gripper, lifts straight up, looks again and re-plans. Haiku looked again and re-planned too, but often skipped the opening:

| Moved and wrong-pose trials with a second grasp | Trials | Success |
|---|---|---|
| Haiku reopened the gripper before the second grasp | 61 | 59 |
| Haiku did not | 37 | 14 |
| Sonnet (reopened every time) | 59 | 59 |

23 of Haiku's 25 failures are in the second row. With the fingers closed, each new descent lands on or next to the target instead of around it, pushes it, sometimes tips it, and the next detection finds it somewhere else again. The sideways move Haiku often made straight from grasp height adds to this: after the target was moved 8 cm, the closed gripper's path to the new position runs into it. Each push is reported only indirectly (the next detection shows the target has moved, sometimes tilted); a move that hits the target still returns `reached`, so nothing tells Claude that its own gripper caused the push. In all 25 failed trials Claude's closing note says the target was being pushed, nudged or knocked; only one names the closed gripper as the cause. It gave up honestly in every case, with `success: false`.

Representative transcript, Haiku, fault_moved, seed 2 (abridged; replay: [media/C-high-claude-haiku-5-5_fault_moved_s2_c3_r0.gif](../media/C-high-claude-haiku-5-5_fault_moved_s2_c3_r0.gif)):

```
grasp            -> holding: false, gripper_width: 0.0
  says: The grasp reports nothing held (width 0). I'll re-check the cube's position.
detect, plan_grasp (the cube is now 8 cm further along y)
move_to above the new position, move_to down, grasp      (no release before this)
                 -> holding: false
  says: Still not holding. I'll look again to see where the cube actually is.
... two more attempts, each with the gripper still closed; the cube is pushed and tilts ...
finish(success=false): "Four grasp attempts failed: each descent pushed the red cube ...
                        so the gripper closed on nothing and the cube never reached the zone"
```

On the same scene Sonnet released the gripper after the empty grasp, lifted, re-detected and succeeded (replay: [media/C-high-claude-sonnet-5-5_fault_moved_s2_c3_r0.gif](../media/C-high-claude-sonnet-5-5_fault_moved_s2_c3_r0.gif)).

Exploratory experiment E7F tests whether stating the habit as a rule in the prompt removes these failures (amendment 3); see the last section.

## Disturbing other objects

On the standard task (E1, 300 scenes) every method placed the target every time, but Haiku moved another object by more than 1 cm in 9 trials, by 12 to 60 mm (5 at clutter 6, 4 at clutter 3); B2 never did (pre-registered H1b, exact McNemar p = 0.0078 after Holm correction). The pilot showed the cause and the full run is consistent with it: Haiku sometimes moved sideways straight from grasp height instead of lifting first, dragging the target through its neighbours. Success alone does not see this, which is why the clean-success measure and the "disturbed" flag were added to the pre-registration after the pilot. Replay: [media/C-high-claude-haiku-5-5_standard_s7_c3_r0.gif](../media/C-high-claude-haiku-5-5_standard_s7_c3_r0.gif).

## Precise manipulation

Pre-registered hypothesis H3 expected Claude to succeed less often without the grasp planner. It did not: C-low Haiku placed the target in 149 of 150 scenes against 150 of 150 for C-high on the same scenes (p = 1.0), and C-low Sonnet in 60 of 60. Given the gripper's geometry in the prompt, Claude computed usable grasps itself, using fewer steps (median 9 against 10 to 11, because it skips `plan_grasp`).

It was a little less precise. Median placement error of successful standard trials:

| Method | Clutter 0 | Clutter 3 | Clutter 6 |
|---|---|---|---|
| B2 | 2.2 mm | 2.3 mm | 2.4 mm |
| C-high Haiku | 2.7 mm | 2.5 mm | 2.5 mm |
| C-low Haiku | 3.3 mm | 2.9 mm | 3.0 mm |
| C-low Sonnet | 2.2 mm | 2.5 mm | 2.8 mm |

All of these are far inside the 20 mm tolerance, so the task as designed does not test precision hard enough to separate the methods. That is a limitation of the task, not evidence that precision does not matter.

The single C-low failure is instructive (seed 26, clutter 0; replay: [media/C-low-claude-haiku-5-5_standard_s26_c0_r0.gif](../media/C-low-claude-haiku-5-5_standard_s26_c0_r0.gif)). Haiku grasped the cylinder and then moved straight to the zone at grasp height, sliding it along the table instead of carrying it, released it while it was still wobbling, checked immediately, saw it within tolerance and reported success. The referee waits one second and requires the object to be at rest, so the trial failed, and it is one of Claude's 4 false successes in 990 trials. The other 3 were under medium perception noise, where the noisy `verify` said the target was inside the 20 mm tolerance and it was in fact 20 to 25 mm away.

## Perception noise

| Noise | B1 | B2 | Haiku |
|---|---|---|---|
| low (5 mm, 0.05 rad) | 50/50 | 50/50 | 50/50 |
| mid (10 mm, 0.1 rad) | 38/50 | 44/50 | 44/50 |
| high (20 mm, 0.2 rad) | 21/50 | 29/50 | 34/50 |

Under heavy noise Haiku did best of the three, but the difference from B2 is within chance (exploratory paired test p = 0.33; against B1 p = 0.007, uncorrected). B1 fails silently (29 false successes at high noise). B2's failures are mostly placements just outside the tolerance after a noisy final check (16 of 21); Haiku's split between such placements (8) and grasp failures (7) of 16.

## Consistency

In E5, Haiku ran 30 standard scenes three times each and succeeded every time, so the outcomes agree on all 30. The behaviour is less fixed than the outcome: the number of steps was the same in all three repeats on 15 of the 30 scenes. On a task this easy, the test cannot show how often a failure would repeat.

## Representative transcripts

Every Claude trial's full transcript is saved, and every failed, false-success or disturbing trial is collected, grouped by label, by `python -m pickplace.digest runs/experiments`. The excerpts above are from the trials replayed in the GIFs.

## Exploratory experiments

These were added after the pre-registration was frozen (amendments 1, 3 and 4) and are reported apart from the pre-registered results. E8 is the exception that was registered in full before it ran; the others use uncorrected tests and should be read as follow-ups.

### E7F: telling Haiku about its habit

Haiku ran the 150 E2 fault scenes again with one paragraph added to its system prompt: if a grasp comes back empty, open the gripper and lift straight up before anything else, always make sure the gripper is open before descending, and lift straight up after grasping before moving sideways.

| Fault | Haiku | Haiku with the rule | Sonnet | B2 |
|---|---|---|---|---|
| Target moved after the first detection | 35/50 | 50/50 | 50/50 | 50/50 |
| First reported pose 4 cm off | 40/50 | 49/50 | 48/50 | 50/50 |
| Grip released while carrying | 50/50 | 49/50 | 50/50 | 50/50 |
| **All faults** | **125/150** | **148/150** | **148/150** | **150/150** |

The rule fixed 24 scenes and lost 1 (exact McNemar p < 0.001). Haiku followed it every time: in no trial did it grasp again with a closed gripper (37 of 150 trials had done so without the rule). Cost and steps were unchanged (about $0.002 and a median of 20 steps per trial). Haiku with the rule now matches Sonnet on these scenes at about a fifteenth of the price, and comes within 2 scenes of the scripted B2.

The caveat matters: the rule was written after reading these failures and was tested on the same scenes. That is why E8 tested it again on new scenes (next section).

The remaining failures:

- **Wrong-pose seed 28** (failed by both Haiku with the rule and Sonnet): the first, deliberately misplaced descent knocked the cylinder onto its side. A top-down grasp cannot take a lying cylinder, and every attempt pushed it further until it was out of the arm's reach. Both Claude methods recognised what was happening and stopped with `success: false`. B2 succeeded on this scene with what looks like the same first steps; we did not find out why its first descent did not tip the cylinder.
- **Slip seed 26** (Haiku with the rule): after the slip, Claude re-grasped and carried the cylinder to the zone, but it came to rest 40 mm from the centre after release, with too few steps left for another try.
- **Wrong-pose seed 29** (Sonnet): the same tipping as seed 28; the cylinder rolled off the table.

### E8: the same rule on new scenes

E7F could not show that the rule generalises, because it was tested on the scenes it was written from. E8 tested the unchanged rule on 100 scenes never used before (seeds 500-549, with the target moved after detection or a wrong first pose), with all four methods on every scene and the hypothesis and test registered before any trial ran (amendment 4).

| Fault | B1 | B2 | Haiku | Haiku with the rule |
|---|---|---|---|---|
| Target moved after the first detection | 0/50 | 50/50 | 38/50 | 50/50 |
| First reported pose 4 cm off | 1/50 | 48/50 | 40/50 | 50/50 |
| **Both** | **1/100** | **98/100** | **78/100** | **100/100** |

The registered hypothesis holds: with the rule, Haiku succeeded on 22 scenes where it failed without it, and failed on none where it had succeeded (exact McNemar p < 0.001). Every one of plain Haiku's 22 failures involved grasping again with a closed gripper; with the rule, no trial did. Against B2 the rule version is 100 to 98, which is within chance (p = 0.5). Cost per trial was about $0.0017 with the rule and $0.0019 without.

### E7: lifting first, on the standard task

With the lift-first rule, Haiku moved no other object in 200 standard scenes at clutter 3 and 6, against 9 of 200 without it (p = 0.004); success stayed at 200/200. It cost a little precision (median placement error 2.9 mm against 2.5 mm) and one step (median 11 against 10). This confirms the pilot's diagnosis of the disturbances: they came from moving sideways straight from grasp height.

### E2X: Sonnet on all fault scenes

Over all 150 fault scenes Sonnet recovered from 148, against Haiku's 125 (p < 0.001) and B2's 150 (p = 0.5). It always reopened the gripper after an empty grasp. Its two failures are the tipped-cylinder scenes above. Each Sonnet fault trial cost $0.025 to $0.035, 13 to 17 times as much as Haiku.

### E6: targets described in words

In 150 new scenes (75 at clutter 3, 75 at clutter 6), Claude was given a description instead of the target's name, such as "the cube closest to the robot" or "the object furthest to the left", never mentioning colour, and the target always won its description by at least 2 cm. Haiku placed the right object in 149. Its `verify` in these trials reported only which objects were in the zone, so it could not learn the answer from the tool. Five successful trials moved another object more than 1 cm.

The one failure (seed 271, "the cylinder closest to the robot") is a reasoning slip. Haiku wrote that the orange cylinder was about 0.45 m from the robot and the yellow one about 0.48 m. In fact the yellow cylinder was the nearer, at 0.48 m; the orange cylinder was 0.67 m away, and 0.46 m was the distance of the orange cube. It moved the orange cylinder, saw it in the zone, and reported success. This is a false success the referee caught, and the only wrong-target trial in the project.

The scripted baselines are not in this table because they cannot do the task: picking "the cylinder closest to the robot" needs code written for that kind of description. That is the clearest advantage of a language-model planner seen here, and it comes at about $0.001 and 11 seconds per trial.
