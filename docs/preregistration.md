# Pre-registration

Status: FROZEN (Nov 30, 2026), before any experiment trial was run, after the pilot and the Sonnet cost check. After the freeze, this file changes only through dated amendments at the bottom.

## 0. What was seen before this was written

Only development seeds (1000 and above) have been run. The pilot on Nov 29 ran B1, B2 and C-high (Haiku 5.5) on seeds 1000 to 1006 at clutter 0, 3 and 6 in the standard condition: every method succeeded on all 21 scenes. In 2 of 21 Haiku trials, Claude moved sideways straight from grasp height instead of lifting first, and in one of them pushed another object 69 mm. On Nov 30, three Sonnet 5.5 trials (seeds 1000-1002, clutter 3) succeeded in 11 steps each, to measure cost. Mock runs (a scripted stand-in for Claude, no API) were used to check that the fault and noise conditions work. No Claude trial has been run under any fault, noise or C-low condition. Hypothesis H1b below was formed after seeing the pilot and is marked as such.

## 1. Hypotheses

- **H1a (E1, standard).** Every method succeeds on at least 95% of standard trials. Success rate does not separate the methods here; this is a check that the task works.
- **H1b (E1, formed after the pilot).** C-high moves another object by more than 1 cm in more trials than B2.
- **H2 (E2, faults).** C-high succeeds more often than B1 under faults (B1 has no recovery). Compared with B2 (scripted verify and retry) no direction is predicted.
- **H3 (E3, precision).** Without the grasp planner, C-low succeeds less often than C-high on the same scenes, and places the target less precisely.
- **Exploratory, no prediction:** how success falls with perception noise for each method (E4); how often repeated C-high runs on the same scene agree (E5); Sonnet compared with Haiku (directional only, small sample).

## 2. Task and success criterion

Pick the named target and place it in the zone. **Success:** after a 1 s settle, the target's centre is within 2 cm of the zone centre in the table plane, it is at rest (under 5 mm/s and 0.1 rad/s), and it is on the table. Judged from simulator state only. **Clean success** (secondary): success, and no other object moved more than 1 cm. Step budget: 25 actions per trial; `finish` costs no step.

Frozen settings: objects are 4 cm cubes and 4 cm by 5 cm cylinders, 50 g, six colours; scene region 30 cm by 50 cm; footprints at least 3 cm apart; target starts at least 15 cm from the zone. Contacts: elliptic cones, `impratio` 10, friction 1.0, torsional friction on objects. Arm: gravity compensation on, a move arrives within 1 mm and 0.02 rad with the arm stopped, default speed 0.25 m/s. Gripper gains 10 times the Menagerie default. MuJoCo 4.0.1, Python 3.11.

## 3. Methods

- **B1:** scripted, open loop: detect, plan grasp, hover, descend, grasp, lift, carry, descend, release, rise. 10 steps.
- **B2:** B1 plus checks: after grasping it checks the holding signal, at the end it verifies, and on failure it detects again and retries, up to 3 times within the 25-step budget.
- **C-high:** Claude with the tools `detect`, `plan_grasp`, `move_to`, `grasp`, `release`, `verify`, `finish` (prompt version `9d9d018d9f8b`, the same as in the pilot).
- **C-low:** the same without `plan_grasp`. The system prompt adds the gripper's geometry, and Claude works out the grasp itself.
- **Claude settings:** at most 30 turns, at most 1024 output tokens per response, no extended thinking, prompt caching on. Haiku 5.5 gets no thinking setting (it does not think unless asked). Sonnet 5.5 cannot turn thinking fully off; it gets `between_tools`, the API's off setting for it: no thinking before responding, but its short updates between tool calls come back as thinking blocks, whose tokens are billed and counted as output. Per-trial cost cap: Haiku $0.05, Sonnet $0.50.
- **Models:** `claude-haiku-5-5` (main), `claude-sonnet-5-5` (subset). Prices checked Nov 16, 2026.

## 4. Conditions

Defined in `src/pickplace/eval/conditions.py`:

| Condition | What happens |
|---|---|
| standard | nothing |
| fault_moved | right after the first detection, the target is moved 8 cm toward the middle of the work area |
| fault_wrong_pose | the first detection reports the target 4 cm off, in a direction drawn from the seed |
| fault_slip | on the first sideways move of more than 5 cm while holding something, the grip lets go |
| noise_low / mid / high | Gaussian noise on every detection: 5 mm / 0.05 rad, 10 mm / 0.1 rad, 20 mm / 0.2 rad |

## 5. Experiments and trial counts

Defined in `src/pickplace/experiments.py`. Experiment seeds are 0 to 999 and were never used in development. Baselines run on every scene; Sonnet runs on the first seeds of each Haiku experiment.

| ID | Conditions | Methods | Clutter | Haiku seeds | Haiku trials | Sonnet seeds | Sonnet trials |
|---|---|---|---|---|---|---|---|
| E1 | standard | B1, B2, C-high | 0, 3, 6 | 0-99 | 300 | 0-9 | 30 |
| E2 | three faults | B1, B2, C-high | 3 | 0-49 | 150 | 0-19 | 60 |
| E3 | standard | C-low (compared with C-high from E1) | 0, 3, 6 | 0-49 | 150 | 0-19 | 60 |
| E4 | three noise levels | B1, B2, C-high | 3 | 0-49 | 150 | none | 0 |
| E5 | standard, 3 repeats | C-high | 3 | 0-29 | 90 | none | 0 |
| | | | | | **840** | | **150** |

## 6. Metrics

- Success rate with Wilson 95% intervals, per experiment, condition and clutter level
- Clean success rate
- Placement error in mm (successful trials)
- Steps, API calls, tokens, cost, cost per success
- False-success rate: the planner said it succeeded and the referee says it did not
- One failure label per trial, from simulator state: success, success_disturbed, no_grasp, wrong_target, grasp_failed, dropped, placed_out_of_tolerance; with flags for false success, step budget exhausted, blocked move, tool errors and disturbed objects (`src/pickplace/eval/labels.py`)

## 7. Analysis plan

- **Primary comparisons (Haiku), paired on shared scenes, exact McNemar test, Holm correction across the four:** H2 C-high against B1 and against B2 (all faults pooled); H3 C-low against C-high (E1 scenes with seeds 0-49); H1b C-high against B2 on "another object moved more than 1 cm" (E1).
- **H1a** is checked descriptively: lower bound of the Wilson interval at least 90%.
- **Everything else is descriptive:** per-fault and per-noise-level rates, Sonnet against Haiku, E5 agreement (share of scenes where all three repeats have the same outcome), costs, labels.
- **Failure analysis:** every failed or disturbed Claude trial gets its label. Transcripts of a sample (all of them if fewer than 30) are read and summarised by cause.

## 8. Exclusions and reruns

No trial is excluded or rerun because of its outcome. A trial may be rerun only after an infrastructure failure (an API error after retries, a crash, a power cut): its result file is then missing and the runner runs it again; reruns are paid from the reserve bucket and listed in the results. Trials that hit the turn limit, the cost cap or the step budget count as failures.

## 9. Budget

Hard cap $10 (also set in the API console). Buckets: dev $1.00, haiku $3.50, sonnet $4.00, reserve $1.50. Measured on development seeds: Haiku C-high $0.0009 per trial (21 trials, max $0.0011); Sonnet C-high $0.0178 per trial (3 trials, $0.0161 to $0.0199). Estimates from these: Haiku experiments about $0.80, Sonnet about $2.70 for 150 trials; fault trials may cost more. Spent before the freeze: $0.089. If Sonnet costs more than the bucket allows, Sonnet trials are cut from the end of each experiment's seed list, E3 first.

## Amendments

### Amendment 1 (Nov 30, 2026, about 14:00 IST): three exploratory experiments

Made while the pre-registered run was in progress. At that time the console output of all E1 Haiku trials and of the first few E2 Haiku trials had been seen; no analysis had been run. No Sonnet experiment trial and no E3, E4 or E5 trial had run. Nothing in sections 1 to 9 changes: the pre-registered hypotheses, trials and analyses stay exactly as frozen. The experiments below are exploratory, analysed with uncorrected tests, and reported in their own section, after the pre-registered results.

- **E2X (Sonnet on all of E2):** Sonnet C-high on the E2 scenes with seeds 20-49 (90 trials), so that Sonnet covers the same 150 fault scenes as Haiku and the baselines. Purpose: a better-powered Sonnet comparison on fault recovery than the 60-trial subset. Because it was decided after E2 results began to appear, it is exploratory.
- **E6 (target described in words):** C-high on Haiku, clutter 3 and 6, 75 scenes each (seeds from 200 upward whose target has an unambiguous description, `src/pickplace/language.py`). The task names no object; it describes the target by position, for example "the cube closest to the robot" or "the object furthest to the left", never by colour, and the target must win its description by at least 2 cm. In these trials `verify` reports which objects are in the zone instead of reporting on the target. Purpose: a task the scripted pipeline cannot do without new code for every kind of description. No baseline runs; the result is the success rate and the wrong-target rate.
- **E7 (one added motion rule):** C-high on Haiku with one sentence added to the system prompt (lift straight up after grasping before moving sideways; lower straight down before releasing), on E1's scenes at clutter 3 and 6 (200 trials). Compared, paired by scene, with C-high in E1 on success and on moving another object more than 1 cm. Purpose: test a fix for the failure seen in the pilot.
- **Budget:** $1.50 moved from the haiku bucket (now $2.00) to the sonnet bucket (now $5.50); total cap unchanged at $10. Estimated extra cost: E2X about $1.60-2.40, E6 about $0.15, E7 about $0.20.

### Amendment 2 (Nov 30, 2026, about 19:45 IST): Sonnet budget for E2X

After the pre-registered run, measured Sonnet cost per fault trial was $0.025 (moved), $0.035 (slip) and $0.025 (wrong pose), so E2X needs about $2.55, but the sonnet bucket had $2.35 left, and the per-trial cap of $0.50 would have stopped E2X after about 65 of 90 trials, cutting mostly slip trials. Changes, affecting only E2X: $1.00 moved from the reserve bucket (no trial needed a rerun; now $0.50) to the sonnet bucket (now $6.50); the Sonnet per-trial cost cap lowered from $0.50 to $0.10, still 2.5 times the most expensive Sonnet trial so far ($0.040). Total cap unchanged at $10; total spent after the pre-registered run: $4.22.

### Amendment 3 (Nov 30, 2026, about 20:00 IST): E7F, the motion rule on the fault scenes

Decided after seeing all pre-registered results, so it is exploratory and its hypothesis comes from the data. **E7F** runs a rule-augmented C-high (Haiku) on the 150 E2 fault scenes (seeds 0-49, clutter 3, three faults) and compares it, paired by scene, with C-high in E2 on success and on moving another object more than 1 cm, with uncorrected exact McNemar tests. Estimated cost about $0.30 from the haiku bucket.

*Revised the same evening (about 21:30 IST), before any E7F trial had run.* The first version used the lift-first rule of E7 (C-high-lift), based on a first reading of the failures: in every failed Haiku fault trial, Claude had at some point moved sideways from grasp height right after a grasp. A closer look found the main cause: in 23 of the 25 failures, after an empty grasp Claude grasped again without reopening the gripper, so the closed fingers came down on the target and pushed or tipped it. Among fault_moved and fault_wrong_pose trials with a second grasp, Haiku succeeded in 59 of 61 when it reopened the gripper first and in 14 of 37 when it did not; Sonnet reopened it every time (59 of 59 successes). E7F therefore uses method **C-high-regrasp**: the C-high prompt plus a gripper rule (after an empty grasp, release and lift straight up before anything else; make sure the gripper is open before descending to grasp) and the E7 lift-first rule.

### Amendment 4 (Dec 1, 2026, registered before any E8 trial was run): E8, the gripper rule on new scenes

E7F tested the gripper rule on the same scenes whose failures it was written from, so it could not show that the rule generalises. **E8** tests it on 50 scenes never used before (seeds 500-549, clutter 3), under the two faults where Haiku failed in E2 (fault_moved and fault_wrong_pose): 100 scenes. On each scene four methods run: B1, B2, C-high and C-high-regrasp (the E7F prompt, unchanged), all on Haiku.

- **Hypothesis H8:** C-high-regrasp succeeds more often than C-high on these scenes.
- **Test:** exact McNemar, paired by scene, two-sided, alpha 0.05, no correction (it is the only test of this amendment). C-high-regrasp against B2 is reported descriptively.
- **What would count against the rule generalising:** no significant difference, or C-high succeeding about as often as in E2 and C-high-regrasp clearly below its E7F rate (148 of 150).
- **Budget:** $0.50 moved from the dev bucket (now $0.50; $0.09 used) to the haiku bucket (now $2.50); total cap unchanged at $10. Estimated cost about $0.40.
