"""Replay a finished trial in MuJoCo and save it as an animated GIF.

    python -m pickplace.sim.replay runs/experiments/results/<trial id>.json

The trial is rebuilt from its result file: the same scene, the same condition
(faults fire at the same points), and the robot actions from its step log in
order. The simulator is deterministic, so the replay ends where the trial
ended; the command checks this and says so if it does not.

Nothing is sent to Claude: replays cost nothing. Needs Pillow
(``pip install -e .[media]``). On Linux without a display, set MUJOCO_GL=egl.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import mujoco

from pickplace.eval.conditions import apply_condition
from pickplace.eval.success import SETTLE_SECONDS, evaluate
from pickplace.hal import Pose
from pickplace.scene import generate_scene
from pickplace.sim.backend import CONTROL_SUBSTEPS, MuJoCoBackend
from pickplace.skills.grasp import canonical_yaw


class RecordingBackend(MuJoCoBackend):
    """A MuJoCo backend that renders a frame every ``every`` control periods."""

    def __init__(self, scene, width: int = 400, height: int = 300, fps: int = 12) -> None:
        super().__init__(scene)
        self._renderer = mujoco.Renderer(self.model, height, width)
        # A closer view than the model's overview camera: the arm and the table area.
        self._camera = mujoco.MjvCamera()
        self._camera.type = mujoco.mjtCamera.mjCAMERA_FREE
        self._camera.lookat[:] = [0.42, 0.0, 0.22]
        self._camera.distance, self._camera.azimuth, self._camera.elevation = 1.35, 160, -28
        self.caption = ""
        self.captions = []
        control_dt = self.model.opt.timestep * CONTROL_SUBSTEPS
        self._every = max(1, round(1.0 / (fps * control_dt)))
        self._periods = 0
        self.frames = []
        self.recording = False

    def _advance(self) -> None:
        super()._advance()
        self._periods += 1
        if self.recording and self._periods % self._every == 0:
            self._renderer.update_scene(self.data, camera=self._camera)
            self.frames.append(self._renderer.render().copy())
            self.captions.append(self.caption)


def replay(result: dict, *, width: int = 400, height: int = 300, fps: int = 12):
    """Re-run the trial's actions. Returns (backend with frames, placement error in metres)."""
    spec = result["spec"]
    scene = generate_scene(spec["seed"], spec["clutter"])
    backend = RecordingBackend(scene, width, height, fps)
    hal, perception, _ = apply_condition(spec["condition"], backend, scene)
    backend.reset()
    backend.recording = True
    title = (
        f"{result['method']}  {spec['condition']}  seed {spec['seed']}  clutter {spec['clutter']}"
    )
    for step in result["step_log"]:
        if "error" in step["result"]:
            continue  # rejected actions did nothing
        action, args = step["action"], step["arguments"]
        backend.caption = f"{title}\nstep {step['index']}: {action}"
        if action in ("detect", "verify"):
            perception.detect()  # faults that fire on detection fire here too
        elif action == "move_to":
            pose = Pose.top_down((args["x"], args["y"], args["z"]), canonical_yaw(args["yaw"]))
            hal.move_ee(pose, speed=args["speed"])
        elif action == "grasp":
            hal.close_gripper()
        elif action == "release":
            hal.open_gripper()
    verdict = "success" if result["outcome"]["success"] else "failure"
    backend.caption = f"{title}\nresult: {verdict} ({result.get('labels', {}).get('label', '')})"
    backend.wait(SETTLE_SECONDS)
    return backend, evaluate(backend, scene).placement_error


def save_gif(frames, captions, path: Path, fps: int, hold_last: float = 1.5) -> None:
    from PIL import Image, ImageDraw

    captioned = []
    for frame, caption in zip(frames, captions, strict=True):
        image = Image.fromarray(frame)
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, image.width, 30), fill=(25, 25, 25))
        draw.multiline_text((6, 2), caption, fill=(239, 239, 239), spacing=2)
        captioned.append(image)
    # One palette for every frame: per-frame palettes make the GIF encoder's
    # frame differencing compose some frames wrongly.
    samples = captioned[:: max(1, len(captioned) // 8)]
    montage = Image.new("RGB", (samples[0].width, samples[0].height * len(samples)))
    for i, sample in enumerate(samples):
        montage.paste(sample, (0, i * sample.height))
    palette = montage.quantize(colors=256, method=Image.Quantize.MEDIANCUT)
    images = [im.quantize(palette=palette, dither=Image.Dither.NONE) for im in captioned]
    images += [images[-1]] * round(hold_last * fps)  # pause on the final state
    path.parent.mkdir(parents=True, exist_ok=True)
    images[0].save(
        path,
        save_all=True,
        append_images=images[1:],
        duration=round(1000 / fps),
        loop=0,
        optimize=True,
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Replay a trial as a GIF.")
    parser.add_argument("result", type=Path, help="a results/<trial id>.json file")
    parser.add_argument("--out", type=Path, help="GIF path (default media/<trial id>.gif)")
    parser.add_argument("--width", type=int, default=400)
    parser.add_argument("--height", type=int, default=300)
    parser.add_argument("--fps", type=int, default=12)
    args = parser.parse_args(argv)

    result = json.loads(args.result.read_text(encoding="utf-8"))
    backend, error = replay(result, width=args.width, height=args.height, fps=args.fps)
    out = args.out or Path("media") / f"{result['trial_id']}.gif"
    save_gif(backend.frames, backend.captions, out, args.fps)
    recorded = result["outcome"]["placement_error"]
    same = math.isclose(error, recorded, abs_tol=0.002)
    print(f"Wrote {out} ({len(backend.frames)} frames).")
    print(
        f"Placement error: trial {1000 * recorded:.1f} mm, replay {1000 * error:.1f} mm"
        + ("" if same else "  <- the replay does not match the trial; do not use this GIF")
    )


if __name__ == "__main__":
    main()
