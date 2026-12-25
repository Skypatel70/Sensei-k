"""Turn the teacher's tracked poses into clean, smooth motion for the fighter.

    python tools/clean_motion.py            (from the game folder)

A camera game has to guess each picture on its own. Here the whole recording is
known, so every moment can use the pictures before and after it: held poses
become still, fast moves stay sharp, and an arm the camera lost for a moment is
filled in from both sides. Bones keep one length. Writes motions/<kata>.npz.
"""
import json
import sys
from pathlib import Path

import numpy as np

GAME = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(GAME), str(GAME.parent / "app")]
from sensei_fight.body import Feet, Refine  # noqa: E402
from sensei_fight.motion import BONES, build, directions  # noqa: E402

STILL_FRAMES, FAST_FRAMES = 7.0, 1.5      # how far to look either side, at 30 pictures a second
STEP_FRAMES = 5                           # a foot stands or moves for at least this long


def smooth(values, weights, reach):
    """Average over time, with its own reach at every moment."""
    n = len(values)
    out = np.empty_like(values)
    for i in range(n):
        r = int(np.ceil(3 * reach[i]))
        a, b = max(0, i - r), min(n, i + r + 1)
        w = np.exp(-0.5 * ((np.arange(a, b) - i) / reach[i]) ** 2)[:, None] * weights[a:b]
        out[i] = (values[a:b] * w[..., None]).sum(axis=0) / np.maximum(w.sum(axis=0), 1e-9)[:, None]
    return out


def clean(world, image, fps, plan, aspect=16 / 9):
    good = np.isfinite(world).all(axis=(1, 2)) & np.isfinite(image).all(axis=(1, 2))
    refine, body = Refine(), np.zeros_like(world)
    last = world[np.argmax(good)]
    for i in range(len(world)):
        if good[i]:
            last = refine.update(world[i], image[i], aspect, i / fps)
        body[i] = last
    ways = directions(body)
    seen = np.array([np.minimum(body[:, a, 3], body[:, b, 3]) for a, b in BONES]).T
    seen = np.hstack([seen, np.ones((len(seen), 2))])            # spine and face
    weights = np.clip(seen, 0.05, 1) ** 2 * np.where(good, 1, 0.01)[:, None]
    # First a light pass to see how fast the body moves, then the real one.
    light = smooth(ways, weights, np.full(len(ways), 2.0))
    speed = np.linalg.norm(np.gradient(light, axis=0), axis=2) * fps      # radians a second
    speed = np.sort(speed, axis=1)[:, -4:].mean(axis=1)
    speed = np.array([speed[max(0, i - 2):i + 3].max() for i in range(len(speed))])
    amount = np.clip((speed - 0.25) / 2.5, 0, 1)
    reach = STILL_FRAMES * (FAST_FRAMES / STILL_FRAMES) ** amount
    ways = smooth(ways, weights, reach)
    ways /= np.linalg.norm(ways, axis=2, keepdims=True)
    return build(extend(ways, plan["steps"], fps, plan["first_frame"]))


def rotate(ways, axis, angle):
    c, s = np.cos(angle)[:, None], np.sin(angle)[:, None]
    return ways * c + np.cross(axis, ways) * s        # the axis is square to them


def extend(ways, steps, fps, first_frame):
    """Down blocks and punches end with a straight arm. The tracker shows it bent
    by 35 to 60 degrees, mostly because it guesses the elbow's depth."""
    frame = lambda ms: round(ms * fps / 1000) - first_frame
    for step, after in zip(steps, steps[1:] + steps[-1:]):
        if not any(word in step["label"].lower() for word in ("down block", "punch")):
            continue
        upper, lower = (2, 3) if step["label"].startswith("Left") else (4, 5)
        # It stays straight until it moves again, which bends it far more.
        again = after["label"].split()[0] == step["label"].split()[0]
        a, b = frame(step["start_ms"]) + 8, frame((step if again else after)["end_ms"]) + 8
        when = np.clip(np.minimum(np.arange(len(ways)) - a, b - np.arange(len(ways))) / 10 + 0.5, 0, 1)
        axis = np.cross(ways[:, upper], ways[:, lower])
        long = np.linalg.norm(axis, axis=1, keepdims=True)
        bend = np.arctan2(long[:, 0], (ways[:, upper] * ways[:, lower]).sum(axis=1))
        keep = np.clip((np.degrees(bend) - 35) / 50, 0, 1)
        less = bend * (1 - keep * keep * (3 - 2 * keep)) * 0.9 * when
        axis = axis / np.maximum(long, 1e-6)
        ways[:, upper] = rotate(ways[:, upper], axis, less / 2)
        ways[:, lower] = rotate(ways[:, lower], axis, -less / 2)
    return ways


def standing(image, fps, aspect=16 / 9):
    feet = Feet(aspect)
    stand = np.array([list(feet.update(p, i / fps)) for i, p in enumerate(image)])
    stand = np.concatenate([stand[2:], stand[-1:], stand[-1:]])     # it looks 0.1 s back
    for foot in stand.T:
        edges = np.flatnonzero(np.diff(foot.astype(int))) + 1
        runs = np.split(np.arange(len(foot)), edges)
        for run in runs[1:-1]:
            if len(run) < STEP_FRAMES:
                foot[run] = foot[run[0] - 1]
    return stand


def main(kata="heian_shodan"):
    folder = GAME.parent / "app" / "katas" / kata
    data = np.load(folder / f"{kata}.landmarks.npz")
    plan = json.loads((folder / f"{kata}.blueprint.json").read_text(encoding="utf-8"))
    fps = float(data["fps"])
    body = clean(data["world"], data["image"], fps, plan)
    (GAME / "motions").mkdir(exist_ok=True)
    np.savez_compressed(GAME / "motions" / f"{kata}.npz", body=body.astype(np.float32),
                        feet=standing(data["image"], fps), fps=fps)
    print(f"{len(body)} poses")


if __name__ == "__main__":
    main(*sys.argv[1:])
