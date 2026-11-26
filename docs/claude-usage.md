# How Claude was used

Claude has two roles in this project, and they are kept separate.

## 1. Claude as the subject

Claude models are the planners being evaluated (methods C-high and C-low). Model IDs, prompts, tool definitions and full transcripts will be recorded for every trial.

## 2. Claude as the author

The code, tests and documentation in this repository were written by Claude, working in Claude's chat and coding tools, under my direction. The split is:

- **I decide:** the research question, the experiment design, the budget, the architecture. Architecture choices are put to me as proposals and I approve or change them.
- **Claude does:** design proposals, implementation, tests, documentation and write-ups.

## Log

| Date | What Claude did | What I decided |
|---|---|---|
| Nov 16, 2026 (session 1) | Proposed the HAL design (docs/architecture.md, P1 to P5). Wrote the scaffold, HAL types and ports, the fake backend, the scene generator, the MuJoCo scene builder, inverse kinematics and the MuJoCo backend, and their tests. Chose contact, control and gripper settings, listed in docs/architecture.md. | Simulator, models, budget and experiment plan. Approved the HAL proposal. |

| Nov 16, 2026 (session 1, continued) | Wrote the action layer, grasp planner, baselines B1 and B2, the success referee and the trial runner. Suggested design changes; applied only the ones with no downside (neighbour-aware grasps, recording distractor displacement). | Approved the at-rest, success, B2 retry and step-counting rules. Asked that suggestions be applied only where they are a sure improvement. |

| Nov 26, 2026 (session 2) | Wrote the Claude planner: tool schemas (proposed), the tool-use loop, the real and mock API clients, prices, the cost ledger with per-bucket caps, JSONL transcripts, the resumable runner and its command line, and their tests. No paid API call was made. | |

## What this means for the results

Because the same model family wrote the evaluation code and is being evaluated, the safeguards are structural rather than a matter of trust: outcome labels come from simulator state through a port the planner cannot access, every method runs on identical frozen scenes, and the analysis plan is committed before any experiment runs.
