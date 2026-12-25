"""The spoken calls, in a process of their own.

Godot can speak, but on Windows it makes the voice on the thread that draws, so
the picture can stutter or even hang. Here a slow voice only delays the voice.
"""
import subprocess
import sys
import threading
from pathlib import Path


class Voice:
    def __init__(self):
        self.on = True
        self.lines, self.new = [], threading.Condition()
        try:
            self.process = subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve())], stdin=subprocess.PIPE, text=True, encoding="utf-8",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as error:
            print(f"No voice: {error}")
            self.process = None
            return
        threading.Thread(target=self._write, daemon=True).start()

    def say(self, text):
        """Returns at once. A newer line replaces one that is still waiting."""
        if self.process and self.on and text:
            with self.new:
                self.lines[:] = [text]
                self.new.notify()

    def toggle(self):
        self.on = not self.on
        if not self.on:
            with self.new:
                self.lines[:] = [""]        # stop talking
                self.new.notify()

    def _write(self):
        try:
            while True:
                with self.new:
                    self.new.wait_for(lambda: self.lines)
                    line = self.lines.pop()
                self.process.stdin.write(line + "\n")
                self.process.stdin.flush()
        except (OSError, ValueError):
            pass                            # the voice stopped; the game goes on

    def close(self):
        if self.process:
            self.process.kill()
            try:
                self.process.stdin.close()
            except OSError:
                pass


def main():
    from PySide6.QtCore import QCoreApplication, QObject, Signal
    from PySide6.QtTextToSpeech import QTextToSpeech

    class Lines(QObject):
        came = Signal(str)

    app = QCoreApplication([])
    engine = QTextToSpeech()
    if engine.state() == QTextToSpeech.State.Error or not engine.availableVoices():
        print("No speech on this computer.", flush=True)
        return
    engine.setRate(0.1)
    lines = Lines()

    def speak(text):
        engine.stop()
        if text:
            engine.say(text)
    lines.came.connect(speak)

    def read():
        for line in sys.stdin:
            lines.came.emit(line.strip())
        app.quit()                          # the game closed
    threading.Thread(target=read, daemon=True).start()
    app.exec()


if __name__ == "__main__":
    main()
