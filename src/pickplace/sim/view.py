"""Open one generated scene in the MuJoCo viewer.

    python -m pickplace.sim.view --seed 0 --clutter 6

The arm holds its home pose and the objects sit where the scene put them.
Close the window to exit.
"""

from __future__ import annotations

import argparse

import mujoco.viewer

from pickplace.scene import MAX_CLUTTER, generate_scene
from pickplace.sim.model import build_model, new_data


def main() -> None:
    parser = argparse.ArgumentParser(description="View one pick-and-place scene in MuJoCo.")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--clutter", type=int, default=6, help=f"distractors, 0 to {MAX_CLUTTER}")
    args = parser.parse_args()

    scene = generate_scene(args.seed, args.clutter)
    model = build_model(scene)
    data = new_data(model)
    print(f"Target: {scene.target}  ->  zone at ({scene.zone.x:.3f}, {scene.zone.y:.3f})")
    mujoco.viewer.launch(model, data)


if __name__ == "__main__":
    main()
