"""Live webcam test: skeleton, speed, and how steady each joint angle reads.

    python webcam_test.py                 use the default webcam
    python webcam_test.py --camera 1      use another webcam
    python webcam_test.py --video FILE    use a video file instead

Keys: SPACE starts the hold test, ESC quits (or stops the hold test).
The hold test asks for five stances, three times each. Nothing you do is
filmed or uploaded: only joint angles are saved, in webcam_results.json.
"""
import argparse
import json
import threading
import time
import urllib.request
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_tasks
from mediapipe.tasks.python import vision

HERE = Path(__file__).resolve().parent
URL = ("https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
       "pose_landmarker_{0}/float16/latest/pose_landmarker_{0}.task")
STANCES = ["Ready stance", "Left front stance, down block",
           "Right front stance, punch", "Back stance, knife hand",
           "Horse stance"]
REPEATS = 3
READY_S, HOLD_S = 6.0, 3.0
MIN_VISIBILITY = 0.5
MIN_SAMPLES = 10
ANGLES = {
    "left_elbow": (11, 13, 15), "right_elbow": (12, 14, 16),
    "left_shoulder": (13, 11, 23), "right_shoulder": (14, 12, 24),
    "left_hip": (11, 23, 25), "right_hip": (12, 24, 26),
    "left_knee": (23, 25, 27), "right_knee": (24, 26, 28),
}
BONES = [(11, 12), (11, 13), (13, 15), (12, 14), (14, 16), (11, 23), (12, 24),
         (23, 24), (23, 25), (25, 27), (24, 26), (26, 28), (27, 31), (28, 32)]
GREEN, GREY, WHITE, YELLOW = (80, 220, 80), (130, 130, 130), (255,) * 3, (0, 220, 255)


def model_path(name):
    path = HERE / "models" / f"pose_landmarker_{name}.task"
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        print("Downloading the pose model...")
        urllib.request.urlretrieve(URL.format(name), path)
    return path


def beep(frequency, ms):
    def play():
        try:
            import winsound
            winsound.Beep(frequency, ms)
        except (ImportError, RuntimeError):
            pass
    threading.Thread(target=play, daemon=True).start()


class Camera:
    """Reads the webcam on its own thread and keeps only the newest frame."""

    def __init__(self, index):
        self.cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
        if not self.cap.isOpened():
            self.cap = cv2.VideoCapture(index)
        if not self.cap.isOpened():
            raise SystemExit(f"Cannot open webcam {index}. Close other apps "
                             "that use it, or try --camera 1.")
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        self.frame, self.captured, self.running = None, 0.0, True
        self.new = threading.Condition()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _loop(self):
        while self.running:
            ok, frame = self.cap.read()
            with self.new:
                if not ok:
                    self.running = False
                else:
                    self.frame, self.captured = frame, time.perf_counter()
                self.new.notify_all()

    def read(self):
        with self.new:
            self.new.wait_for(lambda: self.frame is not None or not self.running, 5)
            frame, self.frame = self.frame, None
            return frame, self.captured

    def close(self):
        self.running = False
        self.thread.join(2)
        self.cap.release()


class VideoFile:
    """Plays a file at its own speed, for trying the test without a webcam."""

    def __init__(self, path):
        self.cap = cv2.VideoCapture(str(path))
        if not self.cap.isOpened():
            raise SystemExit(f"Cannot open {path}")
        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 30.0
        self.start, self.count = time.perf_counter(), 0

    def read(self):
        ok, frame = self.cap.read()
        if not ok:
            return None, 0.0
        self.count += 1
        time.sleep(max(0, self.start + self.count / self.fps - time.perf_counter()))
        return frame, time.perf_counter()

    def close(self):
        self.cap.release()


def joint_angles(world):
    """Angles in degrees; None where a joint is not clearly visible."""
    out = {}
    for name, ids in ANGLES.items():
        a, b, c = (np.array([world[i].x, world[i].y, world[i].z]) for i in ids)
        u, v = a - b, c - b
        size = np.linalg.norm(u) * np.linalg.norm(v)
        if size < 1e-9 or min(world[i].visibility for i in ids) < MIN_VISIBILITY:
            out[name] = None
        else:
            out[name] = float(np.degrees(np.arccos(np.clip(u @ v / size, -1, 1))))
    return out


class HoldTest:
    """Walks through every stance, timing a get-ready and a hold for each."""

    def __init__(self, now):
        self.steps = [(r, s) for r in range(REPEATS) for s in range(len(STANCES))]
        self.index, self.phase, self.since = 0, "ready", now
        self.samples = [[] for _ in self.steps]
        beep(600, 200)

    @property
    def done(self):
        return self.index >= len(self.steps)

    def update(self, now, angles):
        if self.done:
            return
        elapsed = now - self.since
        if self.phase == "ready" and elapsed >= READY_S:
            self.phase, self.since = "hold", now
            beep(1000, 250)
        elif self.phase == "hold":
            if angles:
                self.samples[self.index].append(angles)
            if elapsed >= HOLD_S:
                self.index, self.phase, self.since = self.index + 1, "ready", now
                beep(600, 200)

    def text(self, now):
        repeat, stance = self.steps[self.index]
        limit = READY_S if self.phase == "ready" else HOLD_S
        left = max(0, limit - (now - self.since))
        verb = "Get into" if self.phase == "ready" else "HOLD"
        return f"{verb}: {STANCES[stance]}", f"Round {repeat + 1} of {REPEATS}   {left:.0f}s"

    def report(self):
        """Per joint: wobble inside a hold, and spread between repeats."""
        joints = {}
        for name in ANGLES:
            wobble, spread, seen, total = [], [], 0, 0
            for s in range(len(STANCES)):
                medians = []
                for (_, stance), samples in zip(self.steps, self.samples):
                    if stance != s:
                        continue
                    values = [x[name] for x in samples if x[name] is not None]
                    seen, total = seen + len(values), total + len(samples)
                    if len(values) >= MIN_SAMPLES:
                        wobble.append(float(np.std(values)))
                        medians.append(float(np.median(values)))
                if len(medians) == REPEATS:
                    spread.append(max(medians) - min(medians))
            joints[name] = {
                "visible_pct": round(100 * seen / total) if total else 0,
                "wobble_deg": round(float(np.median(wobble)), 1) if wobble else None,
                "repeat_spread_deg": round(float(np.median(spread)), 1) if spread else None,
            }
        return joints


def draw(frame, landmarks, lines):
    """Draw on the unmirrored frame, flip it, then add readable text."""
    h, w = frame.shape[:2]
    if landmarks:
        points = [(int(p.x * w), int(p.y * h)) for p in landmarks]
        for a, b in BONES:
            clear = min(landmarks[a].visibility, landmarks[b].visibility) >= MIN_VISIBILITY
            cv2.line(frame, points[a], points[b], GREEN if clear else GREY, 4)
    view = cv2.flip(frame, 1)
    y = 0
    for text, scale, color in lines:
        y += int(42 * scale)
        cv2.putText(view, text, (16, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 6)
        cv2.putText(view, text, (16, y), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 2)
    return view


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--video", type=Path)
    parser.add_argument("--model", choices=("lite", "full", "heavy"), default="full")
    parser.add_argument("--start", action="store_true", help="start the hold test at once")
    args = parser.parse_args()

    options = vision.PoseLandmarkerOptions(
        base_options=mp_tasks.BaseOptions(
            model_asset_buffer=model_path(args.model).read_bytes()),
        running_mode=vision.RunningMode.VIDEO)
    source = VideoFile(args.video) if args.video else Camera(args.camera)
    title = "Sensei-K webcam test"
    cv2.namedWindow(title, cv2.WINDOW_NORMAL | cv2.WINDOW_KEEPRATIO | cv2.WINDOW_GUI_NORMAL)
    cv2.resizeWindow(title, 1440, 810)
    test, joints = None, None
    ticks, delays, last_ms, begin = [], [], -1, time.perf_counter()
    try:
        with vision.PoseLandmarker.create_from_options(options) as tracker:
            if args.start:
                test = HoldTest(time.perf_counter())
            while True:
                frame, captured = source.read()
                if frame is None:
                    print("The camera or video stopped.")
                    break
                h, w = frame.shape[:2]
                if w > 960:
                    frame = cv2.resize(frame, (960, round(h * 960 / w)))
                image = mp.Image(image_format=mp.ImageFormat.SRGB,
                                 data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                last_ms = max(last_ms + 1, int((captured - begin) * 1000))
                result = tracker.detect_for_video(image, last_ms)
                now = time.perf_counter()
                ticks.append(now)
                delays.append((now - captured) * 1000)
                found = bool(result.pose_landmarks)
                angles = joint_angles(result.pose_world_landmarks[0]) if found else None

                recent = [t for t in ticks[-60:] if now - t < 2]
                fps = (len(recent) - 1) / (recent[-1] - recent[0]) if len(recent) > 1 else 0
                lines = [(f"{fps:.0f} FPS   {np.median(delays[-60:]):.0f} ms", 0.8, WHITE)]
                if test and not test.done:
                    test.update(now, angles)
                if test and test.done and joints is None:
                    joints = test.report()
                if test and not test.done:
                    big, small = test.text(now)
                    lines += [(big, 1.4, YELLOW), (small, 1.4, YELLOW)]
                elif joints:
                    lines.append(("Done. Results saved when you press ESC.", 0.8, YELLOW))
                else:
                    lines.append(("Step back until your feet show, then SPACE", 0.8, YELLOW))
                if not found:
                    lines.append(("Nobody in view", 0.8, GREY))
                cv2.imshow(title, draw(frame, result.pose_landmarks[0] if found else None, lines))
                key = cv2.waitKey(1) & 0xFF
                closed = cv2.getWindowProperty(title, cv2.WND_PROP_VISIBLE) < 1
                if closed or (key == 27 and (test is None or test.done)):
                    break
                if key == 27:
                    test, joints = None, None
                elif key == 32 and (test is None or test.done):
                    test, joints = HoldTest(now), None
    finally:
        source.close()
        cv2.destroyAllWindows()

    if len(ticks) < 2:
        raise SystemExit("No frames were tracked.")
    report = {
        "model": args.model, "source": args.video.name if args.video else "webcam",
        "fps": round((len(ticks) - 1) / (ticks[-1] - ticks[0]), 1),
        "delay_ms_median": round(float(np.median(delays)), 1),
        "delay_ms_p95": round(float(np.percentile(delays, 95)), 1),
        "joints": joints,
    }
    path = HERE / "webcam_results.json"
    path.write_text(json.dumps(report, indent=2))
    print(f"\n{report['fps']} frames a second, {report['delay_ms_median']} ms from capture to pose")
    if joints:
        print(f"\n{'Joint':16}{'Visible':>9}{'Wobble':>9}{'Between repeats':>18}")
        for name, j in joints.items():
            cell = lambda v: "-" if v is None else f"{v} deg"
            print(f"{name:16}{str(j['visible_pct']) + '%':>9}{cell(j['wobble_deg']):>9}"
                  f"{cell(j['repeat_spread_deg']):>18}")
    else:
        print("The hold test was not finished, so there are no joint results.")
    print(f"\nSaved {path}")


if __name__ == "__main__":
    main()
