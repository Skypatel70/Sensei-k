"""Records a session for finding faults. Only play_debug.bat turns this on.

Saves the webcam picture without sound, and one line for every picture: your
joints, the move the game waited for, and why it did or did not count. All of
it stays in one folder on this computer.
"""
import json
import queue
import threading
import time
from pathlib import Path

import numpy as np

PIECE_S = 20           # the film is saved in pieces, so a crash loses little
LONGEST_S = 300
MOST_BYTES = 1_000_000_000      # of all recordings together
FPS = 30.0             # only for playing the film; log.jsonl has the true times


def numbers(points):
    if points is None or not np.isfinite(points).all():
        return None
    return np.round(points, 4).tolist()


class Recorder:
    def __init__(self, folder):
        """Raises OSError when there is no room left."""
        folder = Path(folder)
        folder.mkdir(exist_ok=True)
        (folder / ".gitignore").write_text("*\n")        # films of you are never published
        used = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())
        if used > MOST_BYTES:
            raise OSError(f"The recordings take {used / 1e9:.1f} GB. Delete some in {folder}")
        self.folder = folder / time.strftime("%Y-%m-%d %H-%M-%S")
        self.folder.mkdir()
        self.log = open(self.folder / "log.jsonl", "w", encoding="utf-8")
        self.lock = threading.Lock()
        self.began, self.count, self.film, self.piece = None, 0, None, -1
        self.on = True
        # Saving a picture takes time that the game should not wait for.
        self.waiting = queue.Queue(maxsize=60)
        self.worker = threading.Thread(target=self._save, daemon=True)
        self.worker.start()

    def frame(self, now, rgb, image, world, state, why):
        """Returns False once the recording is over."""
        if not self.on:
            return False
        if self.began is None:
            self.began = now
        if now - self.began > LONGEST_S:
            self.close()
            return False
        at = None
        if rgb is not None:
            try:
                self.waiting.put_nowait((int((now - self.began) / PIECE_S), rgb))
                at, self.count = self.count, self.count + 1
            except queue.Full:
                pass        # the picture is lost, its line is not
        self._line({"s": round(now - self.began, 4), "picture": at, "state": state, "why": why,
                    "image": numbers(image), "world": numbers(world)})
        return True

    def event(self, now, event):
        if self.on:
            self._line({"s": round(now - (self.began or now), 4), "event": event})

    def _line(self, what):
        with self.lock:
            if not self.log.closed:
                self.log.write(json.dumps(what, separators=(",", ":"), default=float) + "\n")
                self.log.flush()

    def _save(self):
        import cv2
        while True:
            item = self.waiting.get()
            if item is None:
                break
            piece, rgb = item
            if piece != self.piece:
                if self.film:
                    self.film.release()
                h, w = rgb.shape[:2]
                self.piece = piece
                self.film = cv2.VideoWriter(str(self.folder / f"film_{piece:02}.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (w, h))
            self.film.write(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
        if self.film:
            self.film.release()

    def close(self):
        if self.on:
            self.on = False
            self.waiting.put(None)
            self.worker.join(20)
            with self.lock:
                self.log.close()
