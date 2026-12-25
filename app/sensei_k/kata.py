"""Load a kata: its steps, and the teacher's pose at each one."""
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .biomechanics import Features, features, turn

WAYS = {"front": 0, "left": 90, "right": -90, "the back": 180,
        "the front left corner": 45, "the front right corner": -45}
LEAD_IN_MS = 4000  # longest run-up shown before a pose


@dataclass
class Step:
    number: int
    name: str          # "Left down block"
    japanese: str      # "gedan barai", or ""
    facing: str        # in words, measured from the ready stance
    degrees: float     # the same way in degrees: 0 is front, 90 is left
    clip_ms: tuple     # start and end of the video clip; it ends on the pose
    target: Features   # turned so that the front of the kata faces the camera


@dataclass
class Kata:
    title: str
    steps: list
    video: Path | None


def find_video(hint, folders):
    for folder in folders:
        for path in sorted(folder.glob("*.mp4")):
            if hint.lower() in path.name.lower():
                return path
    return None


def load(folder, video=None):
    folder = Path(folder)
    plan = json.loads(next(folder.glob("*.blueprint.json")).read_text(encoding="utf-8"))
    world = np.load(folder / plan["landmarks_file"])
    points, fps = world["world"], float(world["fps"])
    # Tracking may have started part-way into the video; "first_frame" says where.
    first = plan["first_frame"]
    steps = []
    for s in plan["steps"]:
        frame = round(s["keyframe_ms"] * fps / 1000) - first
        pose = np.median(points[max(0, frame - 2):frame + 3], axis=0)
        name, _, rest = s["label"].partition(" (")
        japanese = rest.partition(")")[0]
        if "kiai" in rest:
            name += " with kiai"
        end = s["keyframe_ms"]
        target = features(pose)
        # The video cuts between cameras; undo where this one stood.
        target.bones = turn(target.bones, -s["camera_degrees"])
        steps.append(Step(s["step_id"], name, japanese, s["facing"], WAYS[s["facing"]],
                          (max(s["start_ms"], end - LEAD_IN_MS, 0), end), target))
    if video is None:
        root = Path(__file__).resolve().parents[1]
        video = find_video(plan["video_hint"], [folder, root, root.parent])
    return Kata(plan["title"], steps, Path(video) if video else None)
