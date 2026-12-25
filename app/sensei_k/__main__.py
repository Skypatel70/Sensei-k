"""Start Learn mode: python -m sensei_k"""
import argparse
import sys
from pathlib import Path

# MediaPipe before Qt: on Windows, loading Qt first can break MediaPipe's DLLs.
from .tracker import model_bytes
from PySide6.QtWidgets import QApplication

from . import kata
from .window import LearnWindow

KATAS = Path(__file__).resolve().parents[1] / "katas"


def main():
    parser = argparse.ArgumentParser(description="Learn a kata step by step")
    parser.add_argument("--kata", default="heian_shodan")
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--you", type=Path, help="use a video of you instead of the webcam")
    parser.add_argument("--teacher", type=Path, help="the teacher's video, if it is not found")
    args = parser.parse_args()
    model_bytes()  # downloads the pose model the first time
    app = QApplication(sys.argv[:1])
    window = LearnWindow(kata.load(KATAS / args.kata, args.teacher), args.you or args.camera)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
