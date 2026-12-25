"""Learn mode: wait for each pose, then move on. No Qt here."""
from dataclasses import dataclass, field

import numpy as np

from .biomechanics import (MIN_COVERAGE, compare, features, head_on, heading,
                           moved_from, tolerances, turn, turn_between, wrap)
from .coaching import corrections, turn_cue

LEVELS = {"Normal": 85.0, "Easy": 70.0}
PASS_MOVED = 0.5    # how far you must have left the previous pose
PASS_FACING = 35.0  # degrees; the closest two directions in the kata are 45 apart
CLOSE_SCORE = 60.0
HOLD_S = 0.5
DROPOUT_S = 0.2     # a flicker this short does not restart the hold
STUCK_S = 20.0
REPEAT_CUE_S = 8.0


@dataclass
class State:
    index: int
    score: float = 0.0
    hold: float = 0.0           # 0 to 1
    visible: bool = False
    cues: list = field(default_factory=list)
    errors: dict = field(default_factory=dict)
    tolerance: dict = field(default_factory=dict)
    off: float | None = None    # degrees you are turned too far to your left
    legs_unclear: bool = False  # the stance points at the camera
    event: str = ""             # "", "advance", "finished" or "stuck"


class LearnSession:
    def __init__(self, steps, level="Normal"):
        self.steps = steps
        self.level = level
        self.best = {}           # step index -> best score while it was active
        self.skipped = set()
        self.front = None        # which way you call "front", as the camera sees it
        self.turns = []
        self.go_to(0, None)

    def go_to(self, index, now):
        self.index = max(0, min(index, len(self.steps)))
        self.holding_since = self.last_good = None
        self.turns = []
        if self.index == 0:
            self.front = None    # the ready stance sets it again
        self.next_cue = None if now is None else now + STUCK_S

    @property
    def finished(self):
        return self.index >= len(self.steps)

    @property
    def camera_is_diagonal(self):
        """Whether every straight step is seen well. None before the first pose."""
        if self.front is None:
            return None
        return abs(self.front % 90 - 45) <= 20

    def skip(self, now):
        if not self.finished:
            self.skipped.add(self.index)
            self.go_to(self.index + 1, now)

    def back(self, now):
        self.go_to(self.index - 1, now)
        self.skipped.discard(self.index)

    def resume(self, now, paused_for):
        """Do not count a pause as being stuck."""
        if self.next_cue is not None:
            self.next_cue += paused_for
        self.holding_since = self.last_good = None

    def update(self, landmarks, now):
        if self.finished:
            return State(self.index)
        if self.next_cue is None:  # start the clock with the first frame
            self.next_cue = now + STUCK_S
        you = features(landmarks) if landmarks is not None else None
        target = self.steps[self.index].target
        tolerance = tolerances(target, self.front)
        match = compare(you, target, tolerance) if you else None
        if match is None or match.coverage < MIN_COVERAGE:
            self.holding_since = self.last_good = None
            return State(self.index)

        moved = 1.0
        if self.index:
            moved = moved_from(you, self.steps[self.index - 1].target, target, tolerance)
        turned = turn_between(target, you)
        off = None if None in (turned, self.front) else wrap(turned - self.front)
        # The first pose you pass decides where the front is.
        faces = turned is not None if self.front is None else (
            off is not None and abs(off) <= PASS_FACING)
        good = match.score >= LEVELS[self.level] and moved >= PASS_MOVED and faces
        if good:
            self.turns.append(turned)
            self.best[self.index] = max(self.best.get(self.index, 0), match.score)
            self.last_good = now
            if self.holding_since is None:
                self.holding_since = now
        elif self.last_good is None or now - self.last_good > DROPOUT_S:
            self.holding_since = self.last_good = None
            self.turns = []
        held = now - self.holding_since if self.holding_since is not None else 0.0

        # Still in the old pose: the overall score would be misleadingly high.
        shown = match.score if moved >= PASS_MOVED else match.score * moved / PASS_MOVED
        # Lining up two different poses says little about direction, so until
        # yours is close, go by the way your stance or chest points.
        if off is not None and shown < CLOSE_SCORE:
            way = heading(you)
            off = None if way is None else wrap(way - self.front - self.steps[self.index].degrees)
        state = State(self.index, shown, min(1.0, held / HOLD_S), True,
                      corrections(you, target, match, tolerance), match.errors, tolerance, off,
                      self.front is not None and head_on(turn(target.bones, self.front)) > 0.3)
        if off is not None and abs(off) > PASS_FACING:
            state.cues = [turn_cue(-off)] + state.cues[:1]
        if good and held >= HOLD_S:
            state.hold = 1.0
            if self.front is None:
                around = np.radians(self.turns)
                self.front = float(np.degrees(np.arctan2(np.sin(around).mean(), np.cos(around).mean())))
            self.go_to(self.index + 1, now)
            state.event = "finished" if self.finished else "advance"
        elif now >= self.next_cue:
            self.next_cue = now + REPEAT_CUE_S
            state.event = "stuck"
        return state
