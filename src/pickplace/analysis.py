"""Turn experiment result files into the tables and tests in the pre-registration.

    python -m pickplace.analysis runs/experiments > results/summary.md

Standard library only. Implements section 7 of docs/preregistration.md:
Wilson 95% intervals, exact McNemar tests on paired scenes with Holm
correction across the four primary comparisons, and descriptive tables.
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from pathlib import Path
from statistics import median
from typing import Any

from pickplace.experiments import FAULTS, HAIKU, NOISE, SONNET

Row = dict[str, Any]


# ----- statistics -----


def wilson(successes: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    """Wilson score 95% interval for a proportion."""
    if n == 0:
        return (math.nan, math.nan)
    p = successes / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


def mcnemar_exact(only_a: int, only_b: int) -> float:
    """Two-sided exact McNemar p-value from the discordant pair counts."""
    n = only_a + only_b
    if n == 0:
        return 1.0
    k = min(only_a, only_b)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2**n
    return min(1.0, 2 * tail)


def holm(pvalues: dict[str, float]) -> dict[str, float]:
    """Holm-adjusted p-values."""
    ordered = sorted(pvalues.items(), key=lambda kv: kv[1])
    adjusted, running = {}, 0.0
    for i, (name, p) in enumerate(ordered):
        running = max(running, min(1.0, (len(ordered) - i) * p))
        adjusted[name] = running
    return adjusted


# ----- loading -----


def load(results_dir: Path) -> list[Row]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(results_dir.glob("*.json"))]


def method_name(row: Row) -> str:
    model = row["spec"].get("model", "")
    short = {HAIKU: "Haiku", SONNET: "Sonnet"}.get(model, model)
    return f"{row['spec']['method']} ({short})" if model else row["spec"]["method"]


def scene_key(row: Row) -> tuple:
    s = row["spec"]
    return (s["seed"], s["clutter"], s["condition"], s["repeat"])


def success(row: Row) -> bool:
    return bool(row["outcome"]["success"])


def disturbed(row: Row) -> bool:
    return row["max_distractor_shift"] > 0.01


# ----- tables -----


def pct(k: int, n: int) -> str:
    if n == 0:
        return "-"
    low, high = wilson(k, n)
    return f"{k}/{n} ({100 * k / n:.0f}%, {100 * low:.0f}-{100 * high:.0f})"


def summary_table(rows: list[Row], group: Callable[[Row], str]) -> str:
    groups: dict[str, list[Row]] = defaultdict(list)
    for r in rows:
        groups[group(r)].append(r)
    lines = [
        "| Group | Success (95% CI) | Clean success | False successes | Median error (mm) "
        "| Median steps | Cost per trial | Cost per success |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name in sorted(groups):
        g = groups[name]
        wins = [r for r in g if success(r)]
        clean = sum(success(r) and not disturbed(r) for r in g)
        errors = [1000 * r["outcome"]["placement_error"] for r in wins]
        cost = sum(r.get("claude", {}).get("cost", 0.0) for r in g)
        error = f"{median(errors):.1f}" if errors else "-"
        per_success = f"${cost / len(wins):.4f}" if wins else "-"
        lines.append(
            f"| {name} | {pct(len(wins), len(g))} | {pct(clean, len(g))} "
            f"| {sum(r['false_success'] for r in g)} | {error} "
            f"| {median(r['steps'] for r in g):.0f} | ${cost / len(g):.4f} | {per_success} |"
        )
    return "\n".join(lines)


def label_table(rows: list[Row], group: Callable[[Row], str]) -> str:
    counts: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        counts[group(r)][r["labels"]["label"]] += 1
    labels = sorted({label for c in counts.values() for label in c})
    lines = ["| Group | " + " | ".join(labels) + " |", "|---" * (len(labels) + 1) + "|"]
    for name in sorted(counts):
        lines.append(f"| {name} | " + " | ".join(str(counts[name][x]) for x in labels) + " |")
    return "\n".join(lines)


def paired(
    rows_a: Iterable[Row], rows_b: Iterable[Row], outcome: Callable[[Row], bool], key=scene_key
) -> dict[str, Any]:
    a = {key(r): outcome(r) for r in rows_a}
    b = {key(r): outcome(r) for r in rows_b}
    shared = sorted(set(a) & set(b))
    only_a = sum(a[k] and not b[k] for k in shared)
    only_b = sum(b[k] and not a[k] for k in shared)
    return {
        "pairs": len(shared),
        "a": sum(a[k] for k in shared),
        "b": sum(b[k] for k in shared),
        "only_a": only_a,
        "only_b": only_b,
        "p": mcnemar_exact(only_a, only_b),
    }


# ----- the report -----


def report(rows: list[Row]) -> str:
    def pick(method: str, conditions: Iterable[str], model: str = "") -> list[Row]:
        conditions = set(conditions)
        return [
            r
            for r in rows
            if r["spec"]["method"] == method
            and r["spec"]["condition"] in conditions
            and r["spec"].get("model", "") == model
            and r["spec"]["repeat"] == 0
        ]

    out = ["# Results", "", f"{len(rows)} trials.", ""]

    def by_condition(r: Row) -> str:
        return f"{r['spec']['condition']} / {method_name(r)}"

    def by_clutter(r: Row) -> str:
        return f"clutter {r['spec']['clutter']} / {method_name(r)}"

    standard = [
        r for r in rows if r["spec"]["condition"] == "standard" and r["spec"]["repeat"] == 0
    ]
    out += ["## Standard condition (E1, E3)", "", summary_table(standard, by_clutter), ""]
    for name, conditions in (("Faults (E2)", FAULTS), ("Perception noise (E4)", NOISE)):
        chosen = [r for r in rows if r["spec"]["condition"] in conditions]
        out += [f"## {name}", "", summary_table(chosen, by_condition), ""]
    out += ["## Failure labels", "", label_table(rows, by_condition), ""]

    # Primary comparisons (Haiku), section 7.
    def without_repeat(r: Row) -> tuple:
        return (r["spec"]["seed"], r["spec"]["clutter"], r["spec"]["condition"])

    tests = {
        "H2: C-high vs B1, faults": paired(
            pick("C-high", FAULTS, HAIKU), pick("B1", FAULTS), success
        ),
        "H2: C-high vs B2, faults": paired(
            pick("C-high", FAULTS, HAIKU), pick("B2", FAULTS), success
        ),
        "H3: C-low vs C-high, standard": paired(
            pick("C-low", ["standard"], HAIKU),
            [r for r in pick("C-high", ["standard"], HAIKU) if r["spec"]["seed"] < 50],
            success,
            key=without_repeat,
        ),
        "H1b: C-high vs B2, another object moved > 1 cm": paired(
            pick("C-high", ["standard"], HAIKU), pick("B2", ["standard"]), disturbed
        ),
    }
    adjusted = holm({k: v["p"] for k, v in tests.items()})
    out += [
        "## Primary comparisons (Haiku, exact McNemar, Holm-adjusted)",
        "",
        "| Comparison | Pairs | First method | Second method | Only first | Only second "
        "| p | p (Holm) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name, t in tests.items():
        out.append(
            f"| {name} | {t['pairs']} | {t['a']} | {t['b']} | {t['only_a']} | {t['only_b']} "
            f"| {t['p']:.4f} | {adjusted[name]:.4f} |"
        )

    # E5: agreement across repeats.
    repeats: dict[tuple, list[bool]] = defaultdict(list)
    for r in rows:
        if r["spec"]["repeat"] > 0:
            repeats[(r["spec"]["seed"], r["spec"]["clutter"])].append(success(r))
    if repeats:
        complete = [v for v in repeats.values() if len(v) == 3]
        agree = sum(len(set(v)) == 1 for v in complete)
        out += [
            "",
            "## Repeat agreement (E5)",
            "",
            f"All three repeats agree on {pct(agree, len(complete))} scenes.",
        ]

    cost = sum(r.get("claude", {}).get("cost", 0.0) for r in rows)
    out += ["", f"Total Claude cost in these results: ${cost:.4f}."]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    root = Path(argv[0] if argv else "runs/experiments")
    print(report(load(root / "results")))


if __name__ == "__main__":
    main()
