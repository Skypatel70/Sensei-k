"""Track a kata video, check it suits tracking, and slice it into steps.

    python slice_video.py VIDEO [--start 0] [--end 60] [--gap 0.4] [--prominence 0.5]
Writes <video>_steps.json, <video>_steps.jpg and <video>.landmarks.npz to out/.
"""
import argparse
import json
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_tasks
from mediapipe.tasks.python import vision

HERE = Path(__file__).resolve().parent
ANGLES = {"left_elbow": (11, 13, 15), "right_elbow": (12, 14, 16),
          "left_shoulder": (13, 11, 23), "right_shoulder": (14, 12, 24),
          "left_hip": (11, 23, 25), "right_hip": (12, 24, 26),
          "left_knee": (23, 25, 27), "right_knee": (24, 26, 28)}
BONES = [(11, 12), (11, 13), (13, 15), (12, 14), (14, 16), (11, 23), (12, 24),
         (23, 24), (23, 25), (25, 27), (24, 26), (26, 28)]
MOVERS = [15, 16, 27, 28, 23, 24]  # wrists, ankles, hips
CUT_LEVEL = 15  # brightness change between frames that means a new shot
SPEED_LIMIT = 0.5  # torso lengths a second; faster than this is not a hold


def camera_shift(prev, grey, box):
    """Background movement between frames, in pixels, ignoring the person."""
    mask = np.full(grey.shape, 255, np.uint8)
    if box is not None:
        x0, y0, x1, y1 = box
        mask[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = 0
    pts = cv2.goodFeaturesToTrack(prev, 150, 0.01, 8, mask=mask)
    if pts is None or len(pts) < 12:
        return None, None
    new, ok, _ = cv2.calcOpticalFlowPyrLK(prev, grey, pts, None)
    ok = ok.ravel() == 1
    if ok.sum() < 12:
        return None, None
    m, inliers = cv2.estimateAffinePartial2D(pts[ok], new[ok])
    if m is None:
        return None, None
    return m, float(inliers.mean())


def track(path, start, end):
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise SystemExit(f"Cannot open {path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    model = HERE / "models" / "pose_landmarker_full.task"
    options = vision.PoseLandmarkerOptions(
        base_options=mp_tasks.BaseOptions(model_asset_buffer=model.read_bytes()),
        running_mode=vision.RunningMode.VIDEO)
    image, world, shifts, cuts = [], [], [], []
    prev, prev_small, box, i, size = None, None, None, -1, None
    empty = np.full((33, 4), np.nan)
    with vision.PoseLandmarker.create_from_options(options) as tracker:
        while cap.grab():
            i += 1
            if i < start * fps:
                continue
            if end and i > end * fps:
                break
            ok, frame = cap.retrieve()
            if not ok:
                break
            size = frame.shape[1], frame.shape[0]
            w = min(960, size[0])
            frame = cv2.resize(frame, (w, round(size[1] * w / size[0])))
            h = frame.shape[0]
            r = tracker.detect_for_video(mp.Image(
                image_format=mp.ImageFormat.SRGB,
                data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)), int(i * 1000 / fps))
            rows = lambda p: np.array([[q.x, q.y, q.z, q.visibility] for q in p[0]]) if p else empty
            image.append(rows(r.pose_landmarks))
            world.append(rows(r.pose_world_landmarks))
            if r.pose_landmarks:
                xy = image[-1][:, :2] * [w, h]
                pad = 0.12 * h
                box = [*(xy.min(0) - pad).astype(int), *(xy.max(0) + pad).astype(int)]
            grey = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            small = cv2.resize(grey, (64, 36)).astype(np.int16)
            move = np.eye(2, 3)
            if prev is not None:
                m, _ = camera_shift(prev, grey, box)
                if np.abs(small - prev_small).mean() > CUT_LEVEL:
                    cuts.append(len(image) - 1)
                elif m is not None:
                    move = m
            shifts.append(move)
            prev, prev_small = grey, small
    cap.release()
    if len(image) < 2 * fps:
        raise SystemExit("Fewer than two seconds of video were read.")
    return np.array(image), np.array(world), np.array(shifts), cuts, fps, size, (w, h)


def fill(x):
    x = x.copy()
    for j in np.ndindex(x.shape[1:]):
        s = x[(slice(None),) + j]
        bad = np.isnan(s)
        s[bad] = np.interp(np.flatnonzero(bad), np.flatnonzero(~bad), s[~bad])
    return x


def joint_speed(image, shifts, fps, wh):
    """Mean speed of wrists, ankles and hips, without the camera's movement."""
    from scipy.signal import savgol_filter
    xy = image[:, :, :2] * wh
    torso = float(np.median(np.linalg.norm(
        (xy[:, 11] + xy[:, 12] - xy[:, 23] - xy[:, 24]) / 2, axis=1)))
    p = savgol_filter(xy[:, MOVERS], 9, 2, axis=0)
    step = np.zeros((len(p), len(MOVERS), 2))
    for t in range(1, len(p)):
        carried = p[t - 1] @ shifts[t][:, :2].T + shifts[t][:, 2]
        step[t] = p[t] - carried
    speed = np.linalg.norm(step, axis=2).mean(1) * fps / torso
    return np.convolve(np.pad(speed, 2, "edge"), np.ones(5) / 5, "valid"), torso


def angles_at(world, f):
    out = {}
    for name, (a, b, c) in ANGLES.items():
        window = world[max(0, f - 2):f + 3]
        u, v = window[:, a, :3] - window[:, b, :3], window[:, c, :3] - window[:, b, :3]
        cos = (u * v).sum(1) / np.linalg.norm(u, axis=1) / np.linalg.norm(v, axis=1)
        out[name] = {"deg": round(float(np.median(np.degrees(np.arccos(np.clip(cos, -1, 1))))), 1),
                     "visibility": round(float(window[:, [a, b, c], 3].min()), 2)}
    return out


def sheet(path, image, holds, first, fps, out, columns=5):
    cap, tiles, want = cv2.VideoCapture(str(path)), [], {h + first: n for n, h in enumerate(holds)}
    i = -1
    while cap.grab() and len(tiles) < len(holds):
        i += 1
        if i not in want:
            continue
        _, f = cap.retrieve()
        h, w = f.shape[:2]
        q = (image[i - first, :, :2] * [w, h]).astype(int)
        for a, b in BONES:
            color = (0, 200, 0) if a % 2 and b % 2 else (0, 0, 255) if not (a % 2 or b % 2) else (255, 160, 0)
            cv2.line(f, tuple(map(int, q[a])), tuple(map(int, q[b])), color, max(2, h // 180))
        side = int(h * 0.62)  # crop around the person so the pose is readable
        cx = int(np.clip(q[23:25, 0].mean(), side, max(side, w - side)))
        f = f[:, max(0, cx - side):cx + side]
        f = cv2.resize(f, (384, round(f.shape[0] * 384 / f.shape[1])))
        cv2.rectangle(f, (0, 0), (170, 34), (0, 0, 0), -1)
        cv2.putText(f, f"{want[i] + 1}  {i / fps:.1f}s", (6, 26), 0, 0.8, (0, 255, 255), 2)
        tiles.append(f)
    cap.release()
    tall = max(t.shape[0] for t in tiles)
    tiles = [cv2.copyMakeBorder(t, 0, tall - t.shape[0], 0, 0, cv2.BORDER_CONSTANT) for t in tiles]
    while len(tiles) % columns:
        tiles.append(np.zeros_like(tiles[0]))
    rows = [np.hstack(tiles[k:k + columns]) for k in range(0, len(tiles), columns)]
    ok, data = cv2.imencode(".jpg", np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 88])
    out.write_bytes(data.tobytes())


def main():
    from scipy.signal import find_peaks
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("video", type=Path)
    ap.add_argument("--start", type=float, default=0)
    ap.add_argument("--end", type=float)
    ap.add_argument("--gap", type=float, default=0.4)
    ap.add_argument("--prominence", type=float, default=0.5)
    a = ap.parse_args()
    raw, world, shifts, cuts, fps, size, wh = track(a.video, a.start, a.end)
    found = ~np.isnan(raw[:, 0, 0])
    if found.mean() < 0.3:
        raise SystemExit("The person was found in under 30% of frames.")
    image, world = fill(raw), fill(world)
    speed, torso = joint_speed(image, shifts, fps, wh)
    for c in cuts:
        speed[max(0, c - 3):c + 4] = np.nan
    speed = np.interp(np.arange(len(speed)), np.flatnonzero(~np.isnan(speed)), speed[~np.isnan(speed)])
    peaks = find_peaks(-speed, distance=max(1, int(a.gap * fps)), prominence=a.prominence)[0]
    holds = [int(p) for p in peaks if speed[p] < SPEED_LIMIT and found[p]]
    first = int(np.ceil(a.start * fps))
    pan = np.linalg.norm(shifts[:, :, 2] + (shifts[:, :, :2] @ (np.array(wh) / 2)) - np.array(wh) / 2, axis=1)
    height = (image[:, [27, 28, 29, 30], 1].max(1) - image[:, 0, 1])[found]
    away = image[:, 11, 0] < image[:, 12, 0]
    seen = image[:, [13, 14, 15, 16, 25, 26, 27, 28], 3].min(1) >= 0.5
    steps, begin = [], 0
    for n, f in enumerate(holds):
        steps.append({"step_id": n + 1, "label": "", "reviewed": False,
                      "start_ms": round((begin + first) * 1000 / fps),
                      "end_ms": round((f + first) * 1000 / fps),
                      "keyframe_ms": round((f + first) * 1000 / fps),
                      "hold_speed": round(float(speed[f]), 2), "facing_away": bool(away[f]),
                      "targets": angles_at(world, f)})
        begin = f
    report = {
        "schema_version": 1, "video_id": a.video.stem, "fps": round(fps, 2),
        "size": size, "seconds": round(len(raw) / fps, 1), "pose_model": "pose_landmarker_full",
        "check": {
            "person_found_pct": round(100 * found.mean(), 1),
            "nose_to_feet_pct_of_frame": round(100 * float(np.median(height))),
            "all_limbs_clear_pct": round(100 * float((seen & found).mean())),
            "facing_away_pct": round(100 * float(away.mean())),
            "camera_moving_pct": round(100 * float((pan > 0.5).mean())),
            "cuts_at_s": [round((c + first) / fps, 1) for c in cuts],
            "raw_dips": len(find_peaks(-speed)[0]), "dips_after_filter": len(peaks)},
        "steps": steps}
    out = HERE / "out"
    out.mkdir(exist_ok=True)
    (out / f"{a.video.stem}_steps.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    np.savez_compressed(out / f"{a.video.stem}.landmarks.npz", image=image, world=world, speed=speed, fps=fps)
    if holds:
        sheet(a.video, image, holds, first, fps, out / f"{a.video.stem}_steps.jpg")
    print(json.dumps({k: v for k, v in report.items() if k != "steps"}, indent=2))
    print("steps:", len(steps))
    for s in steps:
        t = s["targets"]
        print(f"{s['step_id']:3} {s['keyframe_ms'] / 1000:6.1f}s speed {s['hold_speed']:.2f}"
              f" {'away  ' if s['facing_away'] else 'toward'} "
              + " ".join(f"{k.replace('left_', 'L').replace('right_', 'R')}={v['deg']:.0f}" for k, v in t.items()))


if __name__ == "__main__":
    main()
