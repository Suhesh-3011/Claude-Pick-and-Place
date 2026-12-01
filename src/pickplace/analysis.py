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


def exploratory(row: Row) -> bool:
    """Trials from the exploratory experiments of amendments 1 and 3 (E2X, E6, E7, E7F)."""
    s = row["spec"]
    return (
        s["condition"] == "language"
        or s["method"] in ("C-high-lift", "C-high-regrasp")
        or (s.get("model") == SONNET and s["condition"] in FAULTS and s["seed"] >= 20)
        or s["seed"] >= 500  # E8, new scenes
    )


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


def report(all_rows: list[Row]) -> str:
    rows = [r for r in all_rows if not exploratory(r)]
    extra = [r for r in all_rows if exploratory(r)]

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

    out = [
        "# Results",
        "",
        f"{len(rows)} pre-registered trials, {len(extra)} exploratory trials (reported last).",
        "",
    ]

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

    if extra:
        out += ["", exploratory_report(all_rows)]
    cost = sum(r.get("claude", {}).get("cost", 0.0) for r in all_rows)
    out += ["", f"Total Claude cost in these results: ${cost:.4f}."]
    return "\n".join(out)


def exploratory_report(rows: list[Row]) -> str:
    """Amendment 1: E2X, E6, E7. Uncorrected tests, reported as exploratory."""
    out = ["## Exploratory experiments (amendment 1, not pre-registered)", ""]

    def where(**want) -> list[Row]:
        return [
            r
            for r in rows
            if all(r["spec"].get(k) == v for k, v in want.items()) and r["spec"]["repeat"] == 0
        ]

    # E6: target described in words.
    language = where(condition="language")
    if language:
        out += [
            "### E6: target described in words (Haiku)",
            "",
            summary_table(language, lambda r: f"clutter {r['spec']['clutter']}"),
            "",
            label_table(language, lambda r: f"clutter {r['spec']['clutter']}"),
            "",
        ]
        kinds: dict[str, list[bool]] = defaultdict(list)
        for r in language:
            kinds[r.get("description", "")].append(success(r))
        out += ["| Description | Success |", "|---|---|"]
        out += [f"| {k} | {pct(sum(v), len(v))} |" for k, v in sorted(kinds.items())]
        out.append("")

    # E7: the lift-first rule against plain C-high on the same E1 scenes.
    lift = where(method="C-high-lift", condition="standard")  # E7 only
    if lift:
        plain = [
            r
            for r in where(method="C-high", condition="standard", model=HAIKU)
            if r["spec"]["clutter"] in (3, 6) and r["spec"]["seed"] < 100
        ]
        out += [
            "### E7: one added motion rule (Haiku, E1 scenes at clutter 3 and 6)",
            "",
            summary_table(plain + lift, method_name),
            "",
            "| Outcome | Pairs | C-high-lift | C-high | Only C-high-lift | Only C-high "
            "| p (exact McNemar, uncorrected) |",
            "|---|---|---|---|---|---|---|",
        ]
        for name, outcome in (("success", success), ("another object moved > 1 cm", disturbed)):
            t = paired(lift, plain, outcome)
            out.append(
                f"| {name} | {t['pairs']} | {t['a']} | {t['b']} | {t['only_a']} | {t['only_b']} "
                f"| {t['p']:.4f} |"
            )
        out.append("")

    # E7F: the gripper rule on E2's fault scenes, against plain C-high in E2.
    lift_faults = [
        r
        for r in where(method="C-high-regrasp")
        if r["spec"]["condition"] in FAULTS and r["spec"]["seed"] < 500
    ]
    if lift_faults:
        plain_faults = [
            r
            for r in where(method="C-high", model=HAIKU)
            if r["spec"]["condition"] in FAULTS and r["spec"]["seed"] < 500
        ]
        out += [
            "### E7F: gripper rules on E2's fault scenes (Haiku; decided after seeing E2)",
            "",
            summary_table(
                plain_faults + lift_faults,
                lambda r: f"{r['spec']['condition']} / {method_name(r)}",
            ),
            "",
            "| Outcome (all faults) | Pairs | C-high-regrasp | C-high | Only C-high-regrasp "
            "| Only C-high | p (exact McNemar, uncorrected) |",
            "|---|---|---|---|---|---|---|",
        ]
        for name, outcome in (("success", success), ("another object moved > 1 cm", disturbed)):
            t = paired(lift_faults, plain_faults, outcome)
            out.append(
                f"| {name} | {t['pairs']} | {t['a']} | {t['b']} | {t['only_a']} | {t['only_b']} "
                f"| {t['p']:.4f} |"
            )
        out.append("")

    # E8: the same rule on 50 new scenes, registered before running (amendment 4).
    new = [r for r in rows if r["spec"]["seed"] >= 500 and r["spec"]["repeat"] == 0]
    if any(r["spec"]["method"] == "C-high-regrasp" for r in new):
        out += [
            "### E8: the gripper rule on 100 new scenes "
            "(seeds 500-549, two faults; registered before running)",
            "",
            summary_table(new, lambda r: f"{r['spec']['condition']} / {method_name(r)}"),
            "",
            "| Comparison (both faults) | Pairs | First | Second | Only first | Only second "
            "| p (exact McNemar) |",
            "|---|---|---|---|---|---|---|",
        ]
        regrasp = [r for r in new if r["spec"]["method"] == "C-high-regrasp"]
        for name, other in (
            ("C-high-regrasp vs C-high", [r for r in new if r["spec"]["method"] == "C-high"]),
            ("C-high-regrasp vs B2", [r for r in new if r["spec"]["method"] == "B2"]),
        ):
            t = paired(regrasp, other, success)
            out.append(
                f"| {name} | {t['pairs']} | {t['a']} | {t['b']} | {t['only_a']} | {t['only_b']} "
                f"| {t['p']:.4f} |"
            )
        out.append("")

    # E2X: Sonnet on all 50 E2 scenes.
    sonnet = [r for r in where(model=SONNET) if r["spec"]["condition"] in FAULTS]
    if any(r["spec"]["seed"] >= 20 for r in sonnet):
        haiku = [r for r in where(model=HAIKU, method="C-high") if r["spec"]["condition"] in FAULTS]
        b2 = [r for r in where(method="B2") if r["spec"]["condition"] in FAULTS]
        out += [
            "### E2X: Sonnet on all E2 fault scenes (seeds 0-49; 20-49 added by amendment 1)",
            "",
            summary_table(
                sonnet + haiku + b2, lambda r: f"{r['spec']['condition']} / {method_name(r)}"
            ),
            "",
            "| Comparison (all faults) | Pairs | First | Second | Only first | Only second "
            "| p (uncorrected) |",
            "|---|---|---|---|---|---|---|",
        ]
        for name, other in (("Sonnet vs Haiku", haiku), ("Sonnet vs B2", b2)):
            t = paired(sonnet, other, success)
            out.append(
                f"| {name} | {t['pairs']} | {t['a']} | {t['b']} | {t['only_a']} | {t['only_b']} "
                f"| {t['p']:.4f} |"
            )
    return "\n".join(out)


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    root = Path(argv[0] if argv else "runs/experiments")
    print(report(load(root / "results")))


if __name__ == "__main__":
    main()
