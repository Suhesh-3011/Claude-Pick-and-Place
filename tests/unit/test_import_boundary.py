"""Settled decision 2: nothing above the HAL imports mujoco.

The simulator backend lives in ``pickplace/sim``. Every other module is parsed
and checked for a mujoco import, so the rule fails in CI instead of in review.
"""

import ast
from pathlib import Path

import pickplace

PACKAGE_ROOT = Path(pickplace.__file__).parent
ALLOWED = PACKAGE_ROOT / "sim"


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module.split(".")[0])
    return found


def test_only_the_sim_package_imports_mujoco():
    offenders = [
        str(path.relative_to(PACKAGE_ROOT))
        for path in sorted(PACKAGE_ROOT.rglob("*.py"))
        if ALLOWED not in path.parents and "mujoco" in imported_modules(path)
    ]
    assert offenders == []
