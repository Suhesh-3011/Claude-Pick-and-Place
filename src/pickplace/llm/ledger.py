"""The cost ledger: every paid call is recorded, and caps are enforced before spending.

The ledger lives in one JSON file (``runs/ledger.json`` by default) so the
running total survives crashes and restarts. Spending is split into buckets,
each with its own cap, and the buckets together may never exceed the total
cap.

How overspending is prevented:

1. Before a trial starts, ``reserve`` checks that the bucket and the total
   each have at least ``trial_cap`` dollars left. If not, the trial does not
   start.
2. During a trial, the planner stops the trial as soon as its own cost
   reaches ``trial_cap``.

Together these mean no bucket can go over its cap by more than the cost of a
single API call, which is a fraction of a cent on Haiku.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from pickplace.llm.prices import Usage, cost

TOTAL_CAP = 10.00

# Buckets and caps from the working plan (Nov 16). They sum to TOTAL_CAP.
# Amended Nov 30 (pre-registration, amendment 1): $1.50 moved from haiku to
# sonnet for the exploratory Sonnet fault extension; Haiku's measured cost
# leaves it far below its new cap.
DEFAULT_BUCKETS: dict[str, float] = {
    "dev": 0.50,  # development and the pilot, Haiku (amendment 4: -$0.50)
    "haiku": 2.50,  # E1 to E5, E6, E7, E7F, E8 on Haiku (amendment 4: +$0.50)
    "sonnet": 6.50,  # Sonnet subset and E2 extension (amendment 2: +$1.00)
    "reserve": 0.50,  # reruns after infrastructure failures (amendment 2: -$1.00)
}


class BudgetRefused(RuntimeError):
    """Starting another trial could take a bucket or the total over its cap."""


@dataclass
class Ledger:
    path: Path
    caps: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_BUCKETS))
    total_cap: float = TOTAL_CAP
    spent: dict[str, float] = field(default_factory=dict)
    calls: int = 0

    def __post_init__(self) -> None:
        if sum(self.caps.values()) > self.total_cap + 1e-9:
            raise ValueError("bucket caps add up to more than the total cap")

    # ----- persistence -----

    @classmethod
    def open(cls, path: str | os.PathLike[str] = "runs/ledger.json", **kwargs) -> Ledger:
        path = Path(path)
        ledger = cls(path, **kwargs)
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            ledger.spent = {k: float(v) for k, v in data.get("spent", {}).items()}
            ledger.calls = int(data.get("calls", 0))
        return ledger

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "updated": datetime.now(UTC).isoformat(timespec="seconds"),
            "total_cap": self.total_cap,
            "caps": self.caps,
            "spent": self.spent,
            "total_spent": self.total_spent,
            "calls": self.calls,
        }
        # Write to a temporary file and rename, so a crash never leaves a half-written ledger.
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, self.path)

    # ----- spending -----

    @property
    def total_spent(self) -> float:
        return sum(self.spent.values())

    def remaining(self, bucket: str) -> float:
        self._check_bucket(bucket)
        return min(
            self.caps[bucket] - self.spent.get(bucket, 0.0),
            self.total_cap - self.total_spent,
        )

    def reserve(self, bucket: str, trial_cap: float) -> None:
        """Refuse unless a whole trial of up to ``trial_cap`` dollars fits under every cap."""
        left = self.remaining(bucket)
        if left < trial_cap:
            raise BudgetRefused(
                f"bucket {bucket!r} has ${left:.4f} left, a trial may cost up to ${trial_cap:.4f}"
            )

    def charge(self, bucket: str, model: str, usage: Usage) -> float:
        """Record one API call and save at once. Returns its cost in dollars."""
        self._check_bucket(bucket)
        dollars = cost(model, usage)
        self.spent[bucket] = self.spent.get(bucket, 0.0) + dollars
        self.calls += 1
        self.save()
        return dollars

    def _check_bucket(self, bucket: str) -> None:
        if bucket not in self.caps:
            raise KeyError(f"unknown budget bucket {bucket!r}; known: {sorted(self.caps)}")
