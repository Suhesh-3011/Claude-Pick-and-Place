"""Print a generated scene as JSON: ``python -m pickplace.scene --seed 0 --clutter 3``."""

from __future__ import annotations

import argparse

from pickplace.scene.generator import MAX_CLUTTER, generate_scene


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate one pick-and-place scene.")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--clutter", type=int, default=0, help=f"distractors, 0 to {MAX_CLUTTER}")
    args = parser.parse_args()
    print(generate_scene(args.seed, args.clutter).to_json(), end="")


if __name__ == "__main__":
    main()
