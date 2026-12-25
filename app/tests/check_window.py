"""Opens the real window on a video of you, without the webcam.

python tests/check_window.py "video.mp4"   (closes itself after 40 seconds)
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sensei_k import tracker  # noqa: E402,F401  (MediaPipe before Qt)
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from sensei_k import kata  # noqa: E402
from sensei_k.window import LearnWindow  # noqa: E402

app = QApplication([])
plan = kata.load(ROOT / "katas" / "heian_shodan")
print("teacher video found:", plan.video is not None)
window = LearnWindow(plan, Path(sys.argv[1]) if len(sys.argv) > 1 else plan.video)
print("voice available:", window.voice.engine is not None)
window.show()


def report():
    print("step", window.session.index + 1, "|", window.speed_label.text(),
          "| teacher picture:", window.teacher.image is not None,
          "| message:", window.you.message or "none", flush=True)
    window.grab().save(str(ROOT / "check_window.jpg"))


timer = QTimer()
timer.timeout.connect(report)
timer.start(5000)
QTimer.singleShot(40000, window.close)
begin = time.time()
app.exec()
print(f"closed cleanly after {time.time() - begin:.0f} s")
