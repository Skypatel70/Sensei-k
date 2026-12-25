"""Build the reviewed Heian Shodan blueprint from the steps picked by eye.

Run slice_video.py on the video first (slow run: --start 11 --end 148.5).
    python make_blueprint.py out/NAME.landmarks.npz VIDEO --start 11
"""
import argparse
import json
from pathlib import Path

import numpy as np

from slice_video import angles_at, sheet

# Keyframe time in seconds, move. Names follow the usual Shotokan order.
STEPS = [
    (19.9, "Ready stance (yoi)"),
    (25.2, "Left down block (gedan barai)"), (30.3, "Right lunge punch (oi-zuki)"),
    (37.0, "Right down block (gedan barai)"), (41.7, "Right hammer fist (tetsui)"),
    (46.8, "Left lunge punch (oi-zuki)"), (53.9, "Left down block (gedan barai)"),
    (61.4, "Right rising block (age-uke)"), (67.4, "Left rising block (age-uke)"),
    (72.3, "Right rising block (age-uke), kiai"),
    (77.9, "Left down block (gedan barai)"), (83.5, "Right lunge punch (oi-zuki)"),
    (89.2, "Right down block (gedan barai)"), (95.6, "Left lunge punch (oi-zuki)"),
    (101.6, "Left down block (gedan barai)"), (106.9, "Right lunge punch (oi-zuki)"),
    (111.6, "Left lunge punch (oi-zuki)"), (115.5, "Right lunge punch (oi-zuki), kiai"),
    (121.1, "Left knife-hand block (shuto-uke)"), (126.7, "Right knife-hand block (shuto-uke)"),
    (133.1, "Right knife-hand block (shuto-uke)"), (137.5, "Left knife-hand block (shuto-uke)"),
    (141.8, "Finish (yame)"),
]
TOLERANCE = {"hip": 20, "knee": 25, "shoulder": 25, "elbow": 40}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("landmarks", type=Path)
    ap.add_argument("video", type=Path)
    ap.add_argument("--start", type=float, default=0)
    a = ap.parse_args()
    data = np.load(a.landmarks)
    fps, speed = float(data["fps"]), data["speed"]
    first = int(np.ceil(a.start * fps))
    steps, frames, begin = [], [], 0
    for n, (seconds, label) in enumerate(STEPS):
        near = round(seconds * fps) - first
        lo = max(0, near - 5)
        f = lo + int(np.argmin(speed[lo:near + 6]))
        targets = angles_at(data["world"], f)
        for joint, t in targets.items():
            t["tolerance"] = TOLERANCE[joint.split("_")[1]]
            t["scored"] = t["visibility"] >= 0.5
        steps.append({"step_id": n + 1, "label": label, "reviewed": True,
                      "start_ms": round((begin + first) * 1000 / fps),
                      "end_ms": round((f + first) * 1000 / fps),
                      "keyframe_ms": round((f + first) * 1000 / fps), "targets": targets})
        frames.append(f)
        begin = f
    out = a.landmarks.parent
    blueprint = {"schema_version": 1, "video_id": "heian_shodan_ref", "fps": round(fps, 2),
                 "pose_model": "pose_landmarker_full", "landmarks_file": a.landmarks.name,
                 "steps": steps}
    (out / "heian_shodan.blueprint.json").write_text(json.dumps(blueprint, indent=2), encoding="utf-8")
    sheet(a.video, data["image"], frames, first, fps, out / "heian_shodan_steps.jpg", columns=6)
    hidden = sum(not t["scored"] for s in steps for t in s["targets"].values())
    print(f"{len(steps)} steps, {hidden} of {8 * len(steps)} joint targets hidden")
    for s in steps:
        print(s["step_id"], round(s["keyframe_ms"] / 1000, 1), s["label"],
              {k: v["deg"] for k, v in s["targets"].items() if "knee" in k},
              "hidden:", [k for k, v in s["targets"].items() if not v["scored"]])


if __name__ == "__main__":
    main()
