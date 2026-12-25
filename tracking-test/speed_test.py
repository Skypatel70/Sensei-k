"""Time MediaPipe Pose Landmarker on a video file, one model at a time.

Usage: python speed_test.py VIDEO [--seconds 30] [--width 960]
Downloads the three models next to this script on first run. Prints a table
and writes speed_results.json.
"""
import argparse
import json
import os
import platform
import time
import urllib.request
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_tasks
from mediapipe.tasks.python import vision

URL = ("https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
       "pose_landmarker_{0}/float16/latest/pose_landmarker_{0}.task")
WARMUP = 15
HERE = Path(__file__).resolve().parent


def model_path(name):
    path = HERE / "models" / f"pose_landmarker_{name}.task"
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        urllib.request.urlretrieve(URL.format(name), path)
    return path


def run(name, video, seconds, width):
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise SystemExit(f"Cannot open {video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    # Load the model from bytes: MediaPipe can fail on some Windows paths.
    base = mp_tasks.BaseOptions(model_asset_buffer=model_path(name).read_bytes())
    options = vision.PoseLandmarkerOptions(
        base_options=base, running_mode=vision.RunningMode.VIDEO)
    detect_ms, total_ms, found = [], [], 0
    with vision.PoseLandmarker.create_from_options(options) as tracker:
        for i in range(int(seconds * fps)):
            start = time.perf_counter()
            ok, frame = cap.read()
            if not ok:
                break
            h, w = frame.shape[:2]
            frame = cv2.resize(frame, (width, round(h * width / w)))
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            t = time.perf_counter()
            result = tracker.detect_for_video(image, int(i * 1000 / fps))
            end = time.perf_counter()
            detect_ms.append((end - t) * 1000)
            total_ms.append((end - start) * 1000)
            found += bool(result.pose_landmarks)
    cap.release()
    d, a = np.array(detect_ms[WARMUP:]), np.array(total_ms[WARMUP:])
    return {
        "model": name,
        "frames": len(detect_ms),
        "person_found_pct": round(100 * found / len(detect_ms), 1),
        "track_ms_median": round(float(np.median(d)), 1),
        "track_ms_p95": round(float(np.percentile(d, 95)), 1),
        "with_decode_ms_median": round(float(np.median(a)), 1),
        "fps_with_decode": round(1000 / float(a.mean()), 1),
        "frames_over_33ms_pct": round(100 * float((a > 33.3).mean()), 1),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("video", type=Path)
    parser.add_argument("--seconds", type=float, default=30)
    parser.add_argument("--width", type=int, default=960)
    args = parser.parse_args()
    report = {
        "cpu": platform.processor(), "cores": os.cpu_count(),
        "os": platform.platform(), "python": platform.python_version(),
        "video": args.video.name, "width": args.width,
        "results": [run(m, args.video, args.seconds, args.width)
                    for m in ("lite", "full", "heavy")],
    }
    (HERE / "speed_results.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
