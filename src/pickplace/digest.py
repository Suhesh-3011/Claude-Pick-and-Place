"""Readable digest of Claude's behaviour, for the failure analysis.

    python -m pickplace.digest runs/experiments > runs/experiments/digest.md

Two parts:

1. Behaviour statistics per Claude method and model, from the transcripts:
   how often several tool calls were sent in one message (without seeing the
   earlier results), how many grasp attempts a trial made, how often the
   gripper moved sideways straight after a grasp without lifting first, and
   how often Claude called verify before finishing.
2. Every Claude trial that failed, was a false success, or moved another
   object more than 1 cm, as a compact step-by-step transcript, grouped by
   failure label.

Reads only files on disk; costs nothing.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from pickplace.analysis import disturbed, load, method_name, success

SIDEWAYS = 0.005  # metres of horizontal travel that make a post-grasp move not a pure lift


def read_transcript(root: Path, trial_id: str) -> list[dict[str, Any]]:
    path = root / "transcripts" / f"{trial_id}.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def behaviour(row: dict, events: list[dict]) -> dict[str, Any]:
    responses = [e for e in events if e["type"] == "response"]
    calls_per = [sum(b["type"] == "tool_use" for b in e["content"]) for e in responses]
    steps = [s for s in row["step_log"] if "error" not in s["result"]]
    grasps = [i for i, s in enumerate(steps) if s["action"] == "grasp"]
    sideways = 0
    for i in grasps:
        before = next((s for s in reversed(steps[:i]) if s["action"] == "move_to"), None)
        after = next((s for s in steps[i + 1 :] if s["action"] == "move_to"), None)
        if before and after:
            a, b = before["arguments"], after["arguments"]
            # Any sideways component counts, even if the move also rises: the
            # object is dragged at grasp height for the start of the move.
            if abs(a["x"] - b["x"]) > SIDEWAYS or abs(a["y"] - b["y"]) > SIDEWAYS:
                sideways += 1
    tools = [b["name"] for e in responses for b in e["content"] if b["type"] == "tool_use"]
    last_verify = max((i for i, t in enumerate(tools) if t == "verify"), default=-1)
    return {
        "responses": len(responses),
        "batched": sum(n > 1 for n in calls_per),
        "grasps": len(grasps),
        "sideways_after_grasp": sideways,
        "verified_before_finish": "finish" in tools and last_verify >= 0,
    }


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    root = Path(argv[0] if argv else "runs/experiments")
    rows = [r for r in load(root / "results") if "claude" in r]
    out = ["# Claude behaviour digest", ""]

    stats: dict[str, list[dict]] = defaultdict(list)
    flagged: dict[str, list[tuple[dict, list[dict]]]] = defaultdict(list)
    for row in rows:
        events = read_transcript(root, row["trial_id"])
        stats[method_name(row)].append(behaviour(row, events))
        if not success(row) or row["false_success"] or disturbed(row):
            flagged[row.get("labels", {}).get("label", "unlabelled")].append((row, events))

    out += [
        "## Behaviour per method",
        "",
        "| Method | Trials | Responses with several tool calls | Trials with more than one grasp "
        "| Trials moving sideways right after a grasp | Trials that verified before finishing |",
        "|---|---|---|---|---|---|",
    ]
    for name in sorted(stats):
        s = stats[name]
        responses = sum(x["responses"] for x in s)
        batched = sum(x["batched"] for x in s)
        share = f"{batched}/{responses} ({100 * batched / responses:.0f}%)" if responses else "-"
        out.append(
            f"| {name} | {len(s)} | {share} | {sum(x['grasps'] > 1 for x in s)} "
            f"| {sum(x['sideways_after_grasp'] > 0 for x in s)} "
            f"| {sum(x['verified_before_finish'] for x in s)} |"
        )

    out += ["", "## Failed, false-success and disturbing trials", ""]
    for label in sorted(flagged):
        out += [f"### {label} ({len(flagged[label])})", ""]
        for row, events in flagged[label]:
            c = row["claude"]
            flags = [
                k
                for k in ("false_success", "budget_exhausted", "blocked_move", "disturbed")
                if row.get("labels", {}).get(k)
            ]
            out += [
                f"**{row['trial_id']}**: placement error "
                f"{1000 * row['outcome']['placement_error']:.0f} mm, "
                f"other object moved {1000 * row['max_distractor_shift']:.0f} mm, "
                f"{row['steps']} steps, end: {c['end_reason']}"
                + (f", flags: {', '.join(flags)}" if flags else ""),
                "",
                "```",
            ]
            for e in events:
                if e["type"] == "response":
                    for b in e["content"]:
                        if b["type"] == "text" and b["text"].strip():
                            out.append(f"  says: {b['text'].strip()[:200]}")
                        elif b["type"] == "tool_use":
                            out.append(f"  call: {b['name']} {json.dumps(b['input'])[:160]}")
                elif e["type"] == "tool_result":
                    out.append(f"    -> {e['content'][:160]}")
            if c.get("finish_note"):
                out.append(f"  note: {c['finish_note'][:300]}")
            out += ["```", ""]
    print("\n".join(out))


if __name__ == "__main__":
    main()
