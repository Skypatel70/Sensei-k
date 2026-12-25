"""The Learn mode window: the teacher on the left, you on the right."""
import threading
import time
from math import cos, radians, sin

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QProgressBar, QPushButton,
                               QVBoxLayout, QWidget)

from .biomechanics import MIN_VISIBILITY, TOLERANCE, wrap
from .practice import LEVELS, PASS_FACING, LearnSession
from .tracker import ClipPlayer, Tracker

GREEN, YELLOW, RED, GREY = "#35d07f", "#ffd23f", "#ff5a5f", "#8a8f98"
CUE_S = 1.2  # how long a correction stays on screen
CAMERA_TIP = ("Tip: stand so the camera sees you diagonally, halfway between your front and your side. "
              "Press R to start again.")
# Drawn line -> the features that colour it.
BONES = [((11, 12), ()), ((23, 24), ()), ((11, 23), ("left_hip",)), ((12, 24), ("right_hip",)),
         ((11, 13), ("left_upper_arm", "left_shoulder")), ((12, 14), ("right_upper_arm", "right_shoulder")),
         ((13, 15), ("left_forearm", "left_elbow")), ((14, 16), ("right_forearm", "right_elbow")),
         ((23, 25), ("left_thigh",)), ((24, 26), ("right_thigh",)),
         ((25, 27), ("left_shin", "left_knee")), ((26, 28), ("right_shin", "right_knee"))]


def chime(notes):
    def play():
        try:
            import winsound
            for frequency, ms in notes:
                winsound.Beep(frequency, ms)
        except (ImportError, RuntimeError):
            pass
    threading.Thread(target=play, daemon=True).start()


class Voice:
    """Speaks if the computer can; stays silent if it cannot."""

    def __init__(self, parent):
        self.on, self.engine = True, None
        try:
            from PySide6.QtTextToSpeech import QTextToSpeech
            engine = QTextToSpeech(parent)
            if engine.state() != QTextToSpeech.State.Error and engine.availableVoices():
                self.engine = engine
        except Exception as error:
            print(f"No speech on this computer: {error}")

    def say(self, text):
        if self.on and self.engine and text:
            self.engine.stop()
            self.engine.say(text)

    def stop(self):
        if self.engine:
            self.engine.stop()


class Picture(QWidget):
    """Shows an image, optionally mirrored, with a skeleton on top."""

    def __init__(self, title):
        super().__init__()
        self.title, self.message = title, ""
        self.image, self.points, self.errors = None, None, {}
        self.tolerance = TOLERANCE
        self.mirror, self.ring = True, 0.0
        self.compass = None  # (where to face, where you face), degrees left of front
        self.setMinimumSize(320, 220)

    def show_image(self, rgb, points=None, errors=None):
        h, w = rgb.shape[:2]
        self.image = QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()
        self.points, self.errors = points, errors or {}
        self.update()

    def _color(self, names, seen):
        if not seen:
            return GREY
        ratios = [self.errors[n] / self.tolerance.get(n, TOLERANCE[n]) for n in names if n in self.errors]
        if not ratios:
            return "#ffffff" if not names else GREY
        worst = max(ratios)
        return GREEN if worst <= 0.6 else YELLOW if worst <= 1 else RED

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#0c0f14"))
        if self.image is not None:
            size = self.image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
            area = QRectF((self.width() - size.width()) / 2, (self.height() - size.height()) / 2,
                          size.width(), size.height())
            p.save()
            if self.mirror:
                p.translate(2 * area.center().x(), 0)
                p.scale(-1, 1)
            p.drawImage(area, self.image)
            if self.points is not None:
                at = lambda i: QPointF(area.x() + self.points[i, 0] * area.width(),
                                       area.y() + self.points[i, 1] * area.height())
                for (a, b), names in BONES:
                    seen = min(self.points[a, 3], self.points[b, 3]) >= MIN_VISIBILITY
                    width = max(4.0, area.height() / 90)
                    p.setPen(QPen(QColor(self._color(names, seen)), width,
                                  Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                    p.drawLine(at(a), at(b))
            p.restore()
            if self.ring > 0:
                box = QRectF(area.right() - 84, area.top() + 14, 68, 68)
                p.setPen(QPen(QColor(GREEN), 10, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawArc(box, 90 * 16, int(-360 * 16 * self.ring))
            if self.compass:
                self._paint_compass(p, QPointF(area.left() + 62, area.bottom() - 62))
        p.setPen(QColor("white"))
        p.setFont(QFont(self.font().family(), 13, QFont.Weight.Bold))
        p.fillRect(QRectF(8, 8, p.fontMetrics().horizontalAdvance(self.title) + 20, 30), QColor(0, 0, 0, 160))
        p.drawText(18, 29, self.title)
        if self.message:
            p.setFont(QFont(self.font().family(), 18, QFont.Weight.Bold))
            p.fillRect(QRectF(0, self.height() / 2 - 50, self.width(), 100), QColor(0, 0, 0, 190))
            p.drawText(self.rect().adjusted(20, 0, -20, 0),
                       Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.message)


    def _paint_compass(self, p, middle):
        """Seen from above: up is the front of the kata, left is your left."""
        wanted, facing = self.compass
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 170))
        p.drawEllipse(middle, 50, 50)
        tip = lambda angle, r: middle + QPointF(-r * sin(radians(angle)), -r * cos(radians(angle)))
        near = facing is not None and abs(wrap(facing - wanted)) <= PASS_FACING
        for angle, color, reach in ((wanted, "white", 44), (facing, GREEN if near else RED, 32)):
            if angle is None:
                continue
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color))
            p.drawPolygon([tip(angle, reach), middle + (tip(angle + 90, 11) - middle),
                           middle + (tip(angle - 90, 11) - middle)])
        p.setBrush(Qt.BrushStyle.NoBrush)


class LearnWindow(QWidget):
    def __init__(self, kata, source):
        super().__init__()
        self.kata = kata
        self.session = LearnSession(kata.steps)
        self.paused_at = None
        self.last_seen = 0.0
        self.cue_until = 0.0
        self.checked_camera = False
        self.times = []
        self.setWindowTitle(f"Sensei-K: learn {kata.title}")
        self.resize(1400, 820)
        self.setStyleSheet(
            "QWidget{background:#151a22;color:#f2f4f7;font-size:15px}"
            "QPushButton{background:#273142;border:0;border-radius:8px;padding:10px 16px}"
            "QPushButton:hover{background:#34425a}"
            "QProgressBar{background:#273142;border:0;border-radius:8px;height:22px;text-align:center}"
            "QProgressBar::chunk{border-radius:8px;background:#35d07f}")

        self.teacher, self.you = Picture("Teacher"), Picture("You")
        self.step_label, self.cue_label = QLabel(), QLabel()
        self.step_label.setStyleSheet("font-size:32px;font-weight:700")
        self.cue_label.setStyleSheet("font-size:26px;color:#ffd23f")
        self.cue_label.setMinimumHeight(40)
        self.cue_label.setWordWrap(True)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setFormat("Match %v%")
        self.speed_label = QLabel()
        self.speed_label.setStyleSheet("color:#8a8f98")

        pictures = QHBoxLayout()
        pictures.addWidget(self.teacher, 1)
        pictures.addWidget(self.you, 1)
        buttons = QHBoxLayout()
        self.buttons = {}
        for name, text, key, action in (
                ("back", "Back (B)", "B", self.back), ("pause", "Pause (Space)", "Space", self.toggle_pause),
                ("skip", "Skip (N)", "N", self.skip), ("restart", "Start again (R)", "R", self.restart),
                ("mirror", "", "M", self.toggle_mirror), ("voice", "", "V", self.toggle_voice),
                ("level", "", "L", self.toggle_level)):
            button = QPushButton(text)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(action)
            QShortcut(QKeySequence(key), self, activated=action)
            buttons.addWidget(button)
            self.buttons[name] = button
        buttons.addStretch(1)
        buttons.addWidget(self.speed_label)
        QShortcut(QKeySequence("Esc"), self, activated=self.close)
        layout = QVBoxLayout(self)
        layout.addLayout(pictures, 1)
        for item in (self.step_label, self.bar, self.cue_label):
            layout.addWidget(item)
        layout.addLayout(buttons)

        self.voice = Voice(self)
        self.player = None
        if kata.video:
            self.player = ClipPlayer(kata.video, self)
            self.player.frame.connect(self._show_teacher)
            self.player.start()
        else:
            self.teacher.message = "The teacher's video was not found. You can still practise from the step names."
        self.tracker = Tracker(source, self)
        self.tracker.tracked.connect(self._tracked)
        self.tracker.failed.connect(self._failed)
        self.you.message = "Starting the camera..."
        self._labels()
        self._show_step()
        self.tracker.start()

    # What happens on screen -------------------------------------------------

    def _labels(self):
        self.buttons["mirror"].setText(f"Teacher mirrored: {'on' if self.teacher.mirror else 'off'} (M)")
        self.buttons["voice"].setText(f"Voice: {'on' if self.voice.on else 'off'} (V)")
        self.buttons["level"].setText(f"Level: {self.session.level} (L)")
        self.buttons["pause"].setText("Continue (Space)" if self.paused_at else "Pause (Space)")

    def _show_step(self):
        self.bar.setValue(0)
        self.bar.setVisible(not self.session.finished)
        self.you.ring = 0.0
        self.you.compass = None
        self.cue_until = 0.0
        if self.session.finished:
            self._show_result()
            return
        step = self.kata.steps[self.session.index]
        japanese = f"  ({step.japanese})" if step.japanese else ""
        self.step_label.setText(f"{step.number} of {len(self.kata.steps)}   {step.name}{japanese}"
                                f"   |   Face {step.facing}")
        self.cue_label.setText("")
        if self.player:
            self.player.show_clip(*step.clip_ms)
        before = self.kata.steps[self.session.index - 1].facing if self.session.index else ""
        turn = f" Face {step.facing}." if step.facing != before else ""
        self.voice.say(f"{step.name}.{turn}")

    def _show_result(self):
        done = len(self.kata.steps) - len(self.session.skipped)
        self.step_label.setText(f"{self.kata.title} complete: {done} of {len(self.kata.steps)} steps passed")
        weakest = sorted((s, i) for i, s in self.session.best.items() if i not in self.session.skipped)[:3]
        names = ", ".join(f"{self.kata.steps[i].number} {self.kata.steps[i].name.lower()} ({s:.0f}%)"
                          for s, i in weakest)
        self.cue_label.setText(f"Lowest scores: {names}" if names else "")
        self.voice.say("Kata complete. Well done." if done == len(self.kata.steps) else "End of the kata.")

    def _show_teacher(self, rgb, holding):
        self.teacher.title = "Teacher: hold this" if holding else "Teacher"
        self.teacher.show_image(rgb)

    def _tracked(self, rgb, image, world, now):
        self.tracker.free.set()
        self.times = [t for t in self.times if now - t < 2] + [now]
        if len(self.times) > 2:
            self.speed_label.setText(f"{(len(self.times) - 1) / (self.times[-1] - self.times[0]):.0f} FPS")
        if self.paused_at or self.session.finished:
            self.you.message = "Paused" if self.paused_at else ""
            self.you.show_image(rgb, image)
            return
        state = self.session.update(world, now)
        if state.visible:
            self.last_seen = now
        # Turning can hide you for a moment, so wait before asking you to move.
        hidden = now - self.last_seen > 1.5
        self.you.message = "Step back until I can see your whole body" if hidden else ""
        self.you.ring = state.hold
        self.you.tolerance = state.tolerance
        step = self.kata.steps[self.session.index - (state.event in ("advance", "finished"))]
        self.you.compass = None if self.session.front is None else (
            step.degrees, None if state.off is None else step.degrees + state.off)
        self.you.show_image(rgb, image, state.errors)
        if state.event in ("advance", "finished"):
            chime([(880, 90), (1320, 140)])
            self._show_step()
            if not self.checked_camera:
                self.checked_camera = True
                if not self.session.camera_is_diagonal:
                    self._note(CAMERA_TIP, now + 10)
            return
        self.bar.setValue(round(state.score))
        if now >= self.cue_until:  # changing every frame would be unreadable
            cues = state.cues + ["Legs judged loosely, they point at the camera"] * state.legs_unclear
            self.cue_label.setText("   |   ".join(cues))
            self.cue_until = now + CUE_S
        if state.event == "stuck":
            self.voice.say(state.cues[0] if state.cues else
                           self.kata.steps[self.session.index].name)

    def _note(self, text, until):
        self.cue_label.setText(text)
        self.cue_until = until

    def _failed(self, message):
        self.you.message = message
        self.you.update()

    # Buttons and keys -------------------------------------------------------

    def _now(self):
        return time.perf_counter()

    def toggle_pause(self):
        if self.paused_at:
            self.session.resume(self._now(), self._now() - self.paused_at)
            self.paused_at = None
        else:
            self.paused_at = self._now()
            self.voice.stop()
        if self.player:
            self.player.pause(bool(self.paused_at))
        self._labels()

    def skip(self):
        if not self.session.finished:
            self.session.skip(self._now())
            self._show_step()

    def back(self):
        self.session.back(self._now())
        self._show_step()

    def restart(self):
        self.session = LearnSession(self.kata.steps, self.session.level)
        self.session.go_to(0, self._now())
        self.checked_camera = False
        self._show_step()

    def toggle_mirror(self):
        self.teacher.mirror = not self.teacher.mirror
        self.teacher.update()
        self._labels()

    def toggle_voice(self):
        self.voice.on = not self.voice.on
        self.voice.stop()
        self._labels()

    def toggle_level(self):
        names = list(LEVELS)
        self.session.level = names[(names.index(self.session.level) + 1) % len(names)]
        self._labels()

    def closeEvent(self, event):
        self.voice.stop()
        self.tracker.stop()
        if self.player:
            self.player.stop()
        event.accept()
