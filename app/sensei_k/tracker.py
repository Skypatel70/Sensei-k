"""Find the body in webcam or video frames, on a background thread."""
import threading
import time
import urllib.request
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_tasks
from mediapipe.tasks.python import vision
from PySide6.QtCore import QThread, Signal

MODEL = Path(__file__).resolve().parents[1] / "models" / "pose_landmarker_full.task"
URL = ("https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
       "pose_landmarker_full/float16/latest/pose_landmarker_full.task")
WIDTH = 960
SMOOTH_S = 0.08  # steadies the skeleton without a visible lag


def model_bytes():
    if not MODEL.exists():
        MODEL.parent.mkdir(exist_ok=True)
        part = MODEL.with_suffix(".part")
        urllib.request.urlretrieve(URL, part)
        part.replace(MODEL)
    return MODEL.read_bytes()


def _array(landmarks):
    return np.array([[p.x, p.y, p.z, p.visibility] for p in landmarks])


class Tracker(QThread):
    """Emits (frame, image landmarks, world landmarks, seconds).

    Frames are not mirrored, so left stays left. Frames are dropped when the
    window has not finished with the last one, so the delay never builds up.
    """
    tracked = Signal(object, object, object, float)
    failed = Signal(str)

    def __init__(self, source, parent=None):
        super().__init__(parent)
        self.source = source          # camera number, or a video path
        self.stopping = threading.Event()
        self.free = threading.Event()
        self.free.set()

    def stop(self):
        self.stopping.set()
        self.wait(5000)

    def _open(self):
        if not isinstance(self.source, int):
            return cv2.VideoCapture(str(self.source))
        cap = cv2.VideoCapture(self.source, cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap = cv2.VideoCapture(self.source)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return cap

    def run(self):
        try:
            self._run()
        except Exception as error:  # shown in the window instead of vanishing
            self.failed.emit(f"Tracking stopped: {error}")

    def _run(self):
        options = vision.PoseLandmarkerOptions(
            base_options=mp_tasks.BaseOptions(model_asset_buffer=model_bytes()),
            running_mode=vision.RunningMode.VIDEO)
        cap = self._open()
        if not cap.isOpened():
            cap.release()
            what = (f"webcam {self.source}. Close other apps that use it"
                    if isinstance(self.source, int) else str(self.source))
            self.failed.emit(f"Cannot open {what}.")
            return
        live = isinstance(self.source, int)
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        begin, last_ms, count = time.perf_counter(), -1, 0
        smooth, smooth_at = None, 0.0
        try:
            with vision.PoseLandmarker.create_from_options(options) as tracker:
                while not self.stopping.is_set():
                    ok, frame = cap.read()
                    if not ok:
                        self.failed.emit("The webcam stopped." if live else "The video ended.")
                        return
                    count += 1
                    if not live:  # play a file at its own speed
                        ahead = begin + count / fps - time.perf_counter()
                        if ahead > 0:
                            time.sleep(ahead)
                    now = time.perf_counter()
                    h, w = frame.shape[:2]
                    if w > WIDTH:
                        frame = cv2.resize(frame, (WIDTH, round(h * WIDTH / w)))
                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    last_ms = max(last_ms + 1, int((now - begin) * 1000))
                    result = tracker.detect_for_video(
                        mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), last_ms)
                    image = world = None
                    if result.pose_landmarks:
                        image = _array(result.pose_landmarks[0])
                        world = _array(result.pose_world_landmarks[0])
                        if smooth is not None and now - smooth_at < 0.5:
                            keep = np.exp(-(now - smooth_at) / SMOOTH_S)
                            world = keep * smooth + (1 - keep) * world
                        smooth, smooth_at = world, now
                    if self.free.is_set():
                        self.free.clear()
                        self.tracked.emit(rgb, image, world, now)
        finally:
            cap.release()


class ClipPlayer(QThread):
    """Plays the teacher's clip for one step, holds the pose, and repeats."""
    frame = Signal(object, bool)   # image, and whether this is the held pose
    HOLD_S = 2.0

    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.path = path
        self.clip = None
        self.changed = threading.Condition()
        self.stopping = self.paused = False

    def show_clip(self, start_ms, end_ms):
        with self.changed:
            self.clip = (start_ms, end_ms)
            self.changed.notify_all()

    def pause(self, paused):
        with self.changed:
            self.paused = paused
            self.changed.notify_all()

    def stop(self):
        with self.changed:
            self.stopping = True
            self.changed.notify_all()
        self.wait(5000)

    def _wait(self, seconds, clip):
        """Sleep, but wake at once for a new clip. True if still on this clip."""
        with self.changed:
            self.changed.wait_for(lambda: self.stopping or self.clip != clip, seconds)
            self.changed.wait_for(lambda: self.stopping or self.clip != clip or not self.paused)
            return not self.stopping and self.clip == clip

    def run(self):
        cap = cv2.VideoCapture(str(self.path))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        try:
            while True:
                with self.changed:
                    self.changed.wait_for(lambda: self.stopping or self.clip)
                    if self.stopping:
                        return
                    clip = self.clip
                first, last = (round(ms * fps / 1000) for ms in clip)
                cap.set(cv2.CAP_PROP_POS_FRAMES, first)
                due = time.perf_counter()
                for number in range(first, last + 1):
                    ok, picture = cap.read()
                    if not ok:
                        break
                    h, w = picture.shape[:2]
                    if w > WIDTH:
                        picture = cv2.resize(picture, (WIDTH, round(h * WIDTH / w)))
                    self.frame.emit(cv2.cvtColor(picture, cv2.COLOR_BGR2RGB), number == last)
                    due = max(due + 1 / fps, time.perf_counter() - 0.1)
                    if not self._wait(max(0, due - time.perf_counter()), clip):
                        break
                else:
                    self._wait(self.HOLD_S, clip)
                    continue
                if self.clip == clip:
                    self._wait(1.0, clip)  # unreadable clip: do not spin
        finally:
            cap.release()
