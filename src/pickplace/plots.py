"""Figures for the README, drawn from experiment result files.

    python -m pickplace.plots runs/experiments --out media

Writes:
- ``success_by_condition.png``: success rate with Wilson 95% intervals for every
  method under every condition, all at clutter 3 so the conditions compare
  like for like;
- ``placement_error.png``: placement error of successful standard trials, per
  method, the precision question (H3).

Each figure has the same numbers in a table in the results summary
(``python -m pickplace.analysis``), so nothing is shown by colour alone.
Needs matplotlib (``pip install -e .[media]``).
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path

from pickplace.analysis import exploratory, load, method_name, success, wilson
from pickplace.experiments import FAULTS, NOISE

# Fixed colour per method, in categorical order, so a method keeps its colour in
# every figure. Validated as a set (CVD separation and normal-vision floor pass).
METHOD_ORDER = [
    "B1",
    "B2",
    "C-high (Haiku)",
    "C-high (Sonnet)",
    "C-low (Haiku)",
    "C-low (Sonnet)",
    "C-high-regrasp (Haiku)",
]
COLORS = dict(
    zip(
        METHOD_ORDER,
        ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2"],
        strict=True,
    )
)
CONDITIONS = ["standard", *FAULTS, *NOISE]
LABELS = {
    "standard": "standard",
    "fault_moved": "moved after\ndetection",
    "fault_wrong_pose": "wrong first\npose",
    "fault_slip": "slip in\ntransport",
    "noise_low": "noise\nlow",
    "noise_mid": "noise\nmid",
    "noise_high": "noise\nhigh",
}
TEXT, TEXT_2, GRID = "#191919", "#666666", "#e6e6e6"


def _style(ax) -> None:
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=TEXT_2, length=0)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def success_by_condition(rows, path: Path) -> None:
    import matplotlib.pyplot as plt

    cells: dict[tuple[str, str], list[bool]] = defaultdict(list)
    for r in rows:
        s = r["spec"]
        if s["clutter"] == 3 and s["repeat"] == 0 and s["condition"] in CONDITIONS:
            cells[(s["condition"], method_name(r))].append(success(r))
    methods = [m for m in METHOD_ORDER if any(k[1] == m for k in cells)]
    conditions = [c for c in CONDITIONS if any(k[0] == c for k in cells)]

    fig, ax = plt.subplots(figsize=(11, 4.2), dpi=150)
    width = 0.8 / len(methods)
    for j, condition in enumerate(conditions):
        present = [m for m in methods if cells.get((condition, m))]
        start = j - width * len(present) / 2  # centre the bars that exist for this condition
        for i, method in enumerate(present):
            outcomes = cells[(condition, method)]
            k, n = sum(outcomes), len(outcomes)
            lo, hi = wilson(k, n)
            x, y = start + width * (i + 0.5), 100 * k / n
            ax.bar(x, y, width=width * 0.9, color=COLORS[method], edgecolor="white", linewidth=1)
            ax.errorbar(
                [x],
                [y],
                yerr=[[max(0.0, y - 100 * lo)], [max(0.0, 100 * hi - y)]],
                fmt="none",
                ecolor=TEXT_2,
                elinewidth=1,
                capsize=0,
            )
            if k == 0:  # a zero bar has no height: mark it so it is not read as missing
                ax.plot(
                    [x - width * 0.4, x + width * 0.4],
                    [0.6, 0.6],
                    color=COLORS[method],
                    linewidth=3,
                    solid_capstyle="butt",
                )
                ax.annotate("0", (x, 2), ha="center", va="bottom", color=TEXT_2, fontsize=7)
    for method in methods:  # legend entries, in the fixed method order
        ax.bar([0], [0], width=0, color=COLORS[method], label=method)
    ax.set_xticks(range(len(conditions)), [LABELS[c] for c in conditions], color=TEXT)
    ax.set_ylim(0, 105)
    ax.set_ylabel("success rate (%)", color=TEXT_2)
    ax.set_title(
        "Success by condition, clutter 3 (whiskers: Wilson 95% intervals)",
        loc="left",
        color=TEXT,
        fontsize=11,
    )
    _style(ax)
    ax.legend(
        frameon=False,
        ncol=len(methods),
        loc="upper left",
        bbox_to_anchor=(0, -0.16),
        labelcolor=TEXT,
    )
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor="white")
    plt.close(fig)


def fault_recovery(rows, path: Path) -> None:
    """Exploratory figure: every method on all 150 E2 fault scenes, including the
    gripper rule (E7F) and Sonnet's full run (E2 seeds 0-19 plus E2X seeds 20-49)."""
    import matplotlib.pyplot as plt

    order = ["B1", "B2", "C-high (Haiku)", "C-high-regrasp (Haiku)", "C-high (Sonnet)"]
    cells: dict[tuple[str, str], list[bool]] = defaultdict(list)
    for r in rows:
        if (
            r["spec"]["condition"] in FAULTS
            and r["spec"]["repeat"] == 0
            and r["spec"]["seed"] < 500
        ):
            cells[(r["spec"]["condition"], method_name(r))].append(success(r))
    methods = [m for m in order if any(k[1] == m for k in cells)]
    if "C-high-regrasp (Haiku)" not in methods:
        return
    fig, ax = plt.subplots(figsize=(9, 4.2), dpi=150)
    width = 0.8 / len(methods)
    for j, condition in enumerate(FAULTS):
        for i, method in enumerate(methods):
            outcomes = cells.get((condition, method))
            if not outcomes:
                continue
            k, n = sum(outcomes), len(outcomes)
            lo, hi = wilson(k, n)
            x, y = j - 0.4 + width * (i + 0.5), 100 * k / n
            ax.bar(x, y, width=width * 0.9, color=COLORS[method], edgecolor="white", linewidth=1)
            ax.errorbar(
                [x],
                [y],
                yerr=[[max(0.0, y - 100 * lo)], [max(0.0, 100 * hi - y)]],
                fmt="none",
                ecolor=TEXT_2,
                elinewidth=1,
                capsize=0,
            )
            ax.annotate(f"{k}", (x, y + 1.5), ha="center", va="bottom", color=TEXT_2, fontsize=7)
    for method in methods:
        label = {"C-high-regrasp (Haiku)": "Haiku + gripper rule (E7F)"}.get(method, method)
        ax.bar([0], [0], width=0, color=COLORS[method], label=label)
    ax.set_xticks(range(len(FAULTS)), [LABELS[c] for c in FAULTS], color=TEXT)
    ax.set_ylim(0, 112)
    ax.set_yticks(range(0, 101, 20))
    ax.set_ylabel("success rate (%)", color=TEXT_2)
    ax.set_title(
        "Fault recovery on the same 50 scenes per fault (numbers: successes of 50)",
        loc="left",
        color=TEXT,
        fontsize=11,
    )
    _style(ax)
    ax.legend(frameon=False, ncol=3, loc="upper left", bbox_to_anchor=(0, -0.16), labelcolor=TEXT)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor="white")
    plt.close(fig)


def placement_error(rows, path: Path) -> None:
    import random
    import statistics

    import matplotlib.pyplot as plt

    errors: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        s = r["spec"]
        if s["condition"] == "standard" and s["repeat"] == 0 and success(r):
            errors[method_name(r)].append(1000 * r["outcome"]["placement_error"])
    methods = [m for m in METHOD_ORDER if errors.get(m)]

    fig, ax = plt.subplots(figsize=(10, 4.2), dpi=150)
    jitter = random.Random(0)
    for i, method in enumerate(methods):
        values = sorted(errors[method])
        xs = [i + jitter.uniform(-0.18, 0.18) for _ in values]
        ax.scatter(xs, values, s=14, color=COLORS[method], alpha=0.7, linewidths=0)
        median = statistics.median(values)
        ax.plot([i - 0.28, i + 0.28], [median, median], color=TEXT, linewidth=2)
    ax.axhline(20, color=TEXT_2, linewidth=1, linestyle="--")
    ax.annotate(
        "tolerance 20 mm",
        (len(methods) - 0.5, 20.5),
        color=TEXT_2,
        fontsize=8,
        ha="right",
        va="bottom",
    )
    ticks = [
        f"{m}\nn={len(errors[m])}\nmedian {statistics.median(errors[m]):.1f} mm" for m in methods
    ]
    ax.set_xticks(range(len(methods)), ticks, color=TEXT)
    ax.set_xlim(-0.5, len(methods) - 0.2)
    ax.set_ylim(0, 22)
    ax.set_ylabel("placement error (mm)", color=TEXT_2)
    ax.set_title(
        "Placement error of successful standard trials (bar: median)",
        loc="left",
        color=TEXT,
        fontsize=11,
    )
    _style(ax)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor="white")
    plt.close(fig)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Draw the README figures.")
    parser.add_argument("runs", nargs="?", default="runs/experiments", type=Path)
    parser.add_argument("--out", default="media", type=Path)
    args = parser.parse_args(argv)
    all_rows = load(args.runs / "results")
    rows = [r for r in all_rows if not exploratory(r)]  # pre-registered figures
    success_by_condition(rows, args.out / "success_by_condition.png")
    placement_error(rows, args.out / "placement_error.png")
    fault_recovery(all_rows, args.out / "fault_recovery.png")
    print(f"Wrote figures to {args.out} from {len(all_rows)} trials.")


if __name__ == "__main__":
    main()
