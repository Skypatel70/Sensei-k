"""The rules of the fight. No camera, window or network here.

The kata never skips ahead: the enemy in front of you stays until you do the
right move. Feed `update` one tracked body per camera frame; it returns what
to draw, and `events` holds what just happened.
"""
from collections import deque
from dataclasses import asdict, dataclass, replace

import numpy as np

from sensei_k.biomechanics import LEGS, TOLERANCE, compare, features, turn_between
from sensei_k.coaching import corrections, turn_cue

from .judge import EASE, MIN_COVERAGE, judge, rivals, see


@dataclass(frozen=True)
class Difficulty:
    name: str
    patience: float | None  # seconds in guard before the enemy attacks; None waits for ever
    attack: float           # seconds the attack takes to land
    approach: float         # seconds a new enemy needs to make an entrance and reach you
    linger: float           # seconds to watch an enemy fall before the next one comes
    damage: int             # health lost per hit, out of 100


DIFFICULTIES = {d.name: d for d in (
    Difficulty("Beginner", None, 3.0, 3.0, 1.5, 0),
    Difficulty("Normal", 6.0, 3.0, 3.0, 1.5, 15),
    Difficulty("Master", 1.6, 0.9, 1.3, 0.4, 25))}

HOLD_S = 0.25          # the teacher's shortest stop at full speed is 0.47 s
WEAK_HOLD_S = 0.8
SETTLED_S = 0.25
WEAK_AGAIN_S = 3.0     # time to fix your posture before it counts again
WRONG_WAY_S = 0.5
TURN_TIME_S = 2.5      # extra time to turn, at most twice per attack
TURN_AGAIN_S = 4.0     # between two spoken turn hints
RECOVER_S = 1.8        # after a hit lands, the enemy steps back this long
MISSES = 3
BREATH = 10            # health you get back when an enemy falls; there are eight of them
HELPED_MATCH = 65      # once the teacher has shown the move
HELPED_ARM = 0.28      # for the camera angles that shorten a punch
HIDDEN_S = 3.0         # a step out of the picture and back is no reason to stop
UNSEEN_S = 0.4         # but say at once what the camera cannot see
STUCK_S = 1.0          # standing in a pose this long: say what is missing
STILL_S = 12.0
STILL_BEGINNER_S = 30.0
READY_LEVEL, READY_HOLD_S = 70, 0.6
ARRIVED = 0.75         # an arm this far has arrived; before that, hold the pose for a moment
READY_ROOM = 1.2       # any natural ready stance will do
DROPOUT_S = 0.15
SEEN_BEFORE = 0.75     # from the second fight on, enemies come this much faster
AGAIN_S = 5.0          # show the result this long before a ready stance restarts


@dataclass
class Move:
    step: object        # a sensei_k.kata.Step
    before: object      # the features of the step before it
    enemy: int
    last: bool          # this move finishes the enemy
    kind: str           # "block" or "strike"
    limb: str           # which hand does it, "left" or "right"
    seconds: float      # how long the teacher takes to show it
    rivals: tuple = ()  # the features of moves in which this arm does something else

    @property
    def meets(self):
        """How high the attack comes that this move answers."""
        name = self.step.name.lower()
        return "high" if "rising" in name else "middle" if "knife" in name else "low"


def plan_moves(kata, encounters, shown=None):
    """encounters: the steps that belong to every enemy. shown: how a camera sees each
    step, with the arms that the teacher's own camera could not see."""
    targets = [step.target if shown is None else features(shown[i]) for i, step in enumerate(kata.steps)]
    moves = []
    for number, steps in enumerate(encounters):
        for i, index in enumerate(steps):
            step, last = replace(kata.steps[index], target=targets[index]), i == len(steps) - 1
            # The move that ends an enemy strikes, whatever its name: a rising block
            # with a shout goes into the jaw, a knife hand into the neck.
            kind = "block" if "block" in step.name.lower() and not last else "strike"
            limb = "left" if step.name.lower().startswith("left") else "right"
            moves.append(Move(step, targets[index - 1], number, last, kind, limb,
                              (step.clip_ms[1] - step.clip_ms[0]) / 1000, rivals(kata.steps, targets, index, limb)))
    return moves


class Held:
    """How long something has been true, forgiving a short flicker."""

    def __init__(self):
        self.since = self.last = None

    def update(self, true, now):
        if true:
            self.last = now
            if self.since is None:
                self.since = now
        elif self.last is None or now - self.last > DROPOUT_S:
            self.since = self.last = None
        return now - self.since if self.since is not None else 0.0


class Fight:
    def __init__(self, ready, moves, difficulty="Normal"):
        self.ready_step, self.moves = ready, moves
        self.difficulty = DIFFICULTIES[difficulty]
        self.events = []
        self.why = {}             # the numbers behind the last answer, for recordings
        self.wrong = set()        # the limbs that are not yet where the move wants them
        self.fights = 0           # how many have begun
        self.reset()

    # Commands ----------------------------------------------------------------

    def reset(self):
        self.phase = "ready"      # ready, fight, teach, paused, won, lost
        self.index = 0
        self.health = 100
        self.front = None
        self.scores, self.hits_taken, self.shown = [], 0, 0
        self.pause_reason = ""
        self.last_seen = None
        self.trail = deque()
        self.own = self.ready_own = self.last_pose = None      # your pose at the last move, and in the ready stance
        self.still_since = None
        self.frozen = None        # your pose when the game paused for no movement
        self._new_try(None)
        self.misses, self.helped = 0, False
        self._event("reset")

    def set_difficulty(self, name):
        self.difficulty = DIFFICULTIES[name]
        self.reset()

    def skip(self, now):
        """The way out when the camera cannot see a move."""
        if self.phase in ("fight", "teach"):
            self._land(now, None)

    # One frame ---------------------------------------------------------------

    def update(self, landmarks, now, view=""):
        """view: what the camera cannot see of you, in words, or ""."""
        you = see(landmarks)
        verdict = None
        if self._wants_ready():
            match = compare(you, self.ready_step.target, {n: t * READY_ROOM for n, t in TOLERANCE.items()}) if you else None
        else:
            verdict = judge(you, self.move, self.ease, self.front, self.own, self.ready_own)
            match = verdict.match
        seen = verdict.seen if verdict else match is not None and match.coverage >= MIN_COVERAGE
        if seen or self.last_seen is None:
            self.last_seen = now
        hidden = now - self.last_seen > HIDDEN_S
        self.why = {"waits_for": self.ready_step.name if self._wants_ready() else self.move.step.name,
                    "difficulty": self.difficulty.name}
        if match:
            self.why.update(match=match.score, coverage=match.coverage, needs_coverage=MIN_COVERAGE, hidden=hidden, view=view,
                            off=match.errors)
        self.wrong = set()
        if verdict:
            self.wrong = {n for n, e in match.errors.items() if e > TOLERANCE[n] * (self.ease.legs if n in LEGS else self.ease.arms)} if match else set()
            self.why.update(checks=verdict.checks, moved=verdict.moved, arm=verdict.arm, stance=verdict.stance,
                            turned=verdict.off, fix=verdict.fix, needs=asdict(self.ease))
        state = {"phase": self.phase, "seen": not hidden, "score": 0, "off": None, "cue": "",
                 "patience": None, "attack": None, "checks": []}
        unseen = now - self.last_seen > UNSEEN_S

        if self._wants_ready():
            self._ready(you if seen else None, match, state, now)
        elif self.phase == "teach":
            if now >= self.teach_until:
                self.phase, self.helped, self.misses = "fight", True, 0
                self.still_since = None       # watching the teacher is not standing about
                self._new_try(now + 0.5)
                self._event("continue", say=f"Your turn. {self.move.step.name}.")
        else:
            if hidden:
                self._pause("hidden", now, view)
            elif seen:
                self._judge(you, verdict, state, now)
            if self.phase == "fight" and not hidden:
                self._enemy(state, now)
        if unseen or view and not seen or view and not state["cue"] and self.phase != "teach":
            state["cue"] = view or "I can't see you well. Step back, with light on you"
        state.update(phase=self.phase, move=self.index, health=self.health, misses=self.misses,
                     reason=self.pause_reason, helped=self.helped)
        return state

    # Parts -------------------------------------------------------------------

    @property
    def move(self):
        return self.moves[min(self.index, len(self.moves) - 1)]

    @property
    def ease(self):
        """How strict to be now."""
        return replace(EASE["Beginner"], match=HELPED_MATCH, arm=HELPED_ARM) if self.helped else EASE[self.difficulty.name]

    @property
    def entrance(self):
        """Seconds from an enemy's first step until it stands in guard."""
        return self.difficulty.approach * (SEEN_BEFORE if self.fights > 1 else 1)

    def _wants_ready(self):
        return self.phase in ("ready", "paused", "won", "lost")

    def _event(self, name, **more):
        self.events.append({"name": name, **more})

    def take_events(self):
        events, self.events = self.events, []
        return events

    def _new_try(self, arrive):
        """The enemy reaches you at `arrive` and the move starts again."""
        self.arrive = arrive
        self.turns_given = 0
        self.passing, self.weak, self.wrong_way = Held(), Held(), Held()
        self.weak_after = self.turn_after = 0.0
        self.recent = deque()
        self.stuck = Held()

    def _ready(self, you, match, state, now):
        if self.phase in ("won", "lost") and now < self.again_at:
            return
        if you and self.frozen is not None:   # paused for not moving: move first
            if np.linalg.norm(you.bones - self.frozen, axis=1).mean() < 0.15:
                return
            self.frozen = None
        turned = turn_between(self.ready_step.target, you) if you else None
        good = turned is not None and match.score >= READY_LEVEL
        state["score"] = round(match.score) if you else 0
        held = self.passing.update(good, now)
        state["hold"] = min(1.0, held / READY_HOLD_S)
        if you and not good:
            state["cue"] = next(iter(corrections(you, self.ready_step.target, match, limit=1)), "")
        if not good or held < READY_HOLD_S:
            return
        if self.phase in ("won", "lost"):
            self.reset()
        resumed = self.phase == "paused"
        self.front = turned          # the way you face now is the front
        self.own = you               # also after a pause: your next move starts from here
        self.ready_own = you
        self.phase, self.pause_reason = "fight", ""
        self.still_since = None
        self.fights += not resumed
        self._new_try(now + (1.5 if resumed else self.entrance))
        if resumed:
            self._event("resume", say=self._call(new=False))
        else:
            self._event("enemy", index=self.move.enemy, seconds=self.entrance, linger=0, say=self._call(new=True))

    def _call(self, new):
        step = self.move.step
        where = {"front": "in front of you", "the back": "behind you"}.get(
            step.facing, f"on your {step.facing}" if step.facing in ("left", "right") else f"at {step.facing}")
        return (f"Enemy {where}! " if new else "") + f"{step.name}."

    def _judge(self, you, verdict, state, now):
        off = verdict.off
        state["score"] = round(verdict.score * min(1.0, verdict.arm / self.ease.arm))
        here = now >= self.arrive - 0.5              # before that, let the last move finish
        state["checks"] = verdict.checks
        faces = verdict.checks[1][1]
        state["off"] = off if verdict.near and here else None   # unlike poses give no direction
        self._watch_stillness(you, now)
        if self.phase != "fight":
            return
        settled = self._settled(you, now)

        # On the way into a move you may pass the loose limits; the end of it is what counts.
        good = verdict.good and (settled or verdict.arm >= ARRIVED)
        held = self.passing.update(good, now)
        self.why.update(good=good, settled=settled, held=held, enemy_here=here)
        if good:
            self.recent.append((verdict.score, verdict.moved))
            if held >= HOLD_S:
                self.last_pose = you
                self._land(now, *max(self.recent))
                return
        elif held == 0:
            self.recent.clear()

        # Whoever is still turning has not turned wrong, nor whoever still stands in the last move:
        # two moves can look the same but for the way they face.
        waits = self.own is not None and float(np.linalg.norm(you.bones - self.own.bones, axis=1).mean()) < 0.15
        turned_wrong = verdict.near and here and off is not None and not faces and settled and not waits
        if self.wrong_way.update(turned_wrong, now) >= WRONG_WAY_S:
            self.wrong_way = Held()
            if self.turns_given < 2:
                self.turns_given += 1
                self.arrive = max(self.arrive, now - (self.difficulty.patience or 0)) + TURN_TIME_S
            if now >= self.turn_after:
                self.turn_after = now + TURN_AGAIN_S
                self._event("turn", off=off, say=turn_cue(-off))
        weak = verdict.near and faces and settled and not verdict.good and now >= self.weak_after and now >= self.arrive
        if self.weak.update(weak, now) >= WEAK_HOLD_S:
            self.weak, self.weak_after = Held(), now + WEAK_AGAIN_S
            # Time to fix it, and the enemy's own attack starts over.
            self.arrive = now + 1.0
            self._event("weak", move=self.index, score=round(verdict.score), fix=verdict.fix, say=verdict.fix)
            self._miss(now)
        # Any pose you stand in that is not the move: say the one thing that is missing.
        stuck = self.stuck.update(settled and not verdict.good and now >= self.arrive, now) >= STUCK_S
        if here and (verdict.near and (settled or not faces) or stuck):
            state["cue"] = "" if verdict.good else verdict.fix

    def _settled(self, you, now):
        """Holding a pose, not passing through it."""
        past = next((bones for at, bones in reversed(self.trail) if now - at >= SETTLED_S), None)
        return past is not None and float(np.linalg.norm(you.bones - past, axis=1).mean()) < 0.15

    def _watch_stillness(self, you, now):
        self.trail.append((now, you.bones))
        while now - self.trail[0][0] > 1.0:
            self.trail.popleft()
        change = float(np.linalg.norm(you.bones - self.trail[0][1], axis=1).mean())
        if self.still_since is None or change > 0.12:
            self.still_since = now
        limit = STILL_BEGINNER_S if self.difficulty.patience is None else STILL_S
        if now - self.still_since > limit:
            self._pause("still", now)
            self.frozen = you.bones

    def _enemy(self, state, now):
        """The enemy's clock: come closer, wait in guard, then attack."""
        patience = None if self.helped else self.difficulty.patience
        if patience is None or now < self.arrive:
            return
        waited = now - self.arrive
        state["patience"] = max(0.0, 1 - waited / patience)
        if waited <= patience:
            return
        state["attack"] = min(1.0, (waited - patience) / self.difficulty.attack)
        if state["attack"] >= 1:
            self.health = max(0, self.health - self.difficulty.damage)
            self.hits_taken += 1
            self._event("struck", health=self.health)
            if self.health == 0:
                self.phase, self.again_at = "lost", now + AGAIN_S
                self.passing = Held()
                self._event("lost", say="You are down. Take the ready stance to try again.")
                return
            self._new_try(now + RECOVER_S)
            self._miss(now)

    def _miss(self, now):
        self.misses += 1
        if self.misses >= MISSES:
            self.phase, self.shown = "teach", self.shown + 1
            self.teach_until = now + 2 * (self.move.seconds + 1.0) + 0.5
            self._event("teach", move=self.index, say=f"Watch the teacher. {self.move.step.name}.")

    def _pause(self, reason, now, view=""):
        self.phase, self.pause_reason = "paused", reason
        self.passing = Held()
        self._event("pause", reason=reason, say="Paused. Move, then take the ready stance to go on."
                    if reason == "still" else f"{view or 'I can not see you. Step back'}. Then take the ready stance.")

    def _land(self, now, score, moved=1.0):
        """The move worked. score is None when it was skipped."""
        move = self.move
        self.phase = "fight"
        self.own = self.last_pose    # None after a skip: then the teacher's pose stands in
        self.last_pose = None
        if score is not None:
            self.scores.append(score)
        power = 0.3
        if score is not None:   # half for the match, half for finishing the move
            power = float(np.clip((score - self.ease.match) / (100 - self.ease.match), 0, 1)
                          + np.clip((moved - self.ease.moved) / 0.3, 0, 1)) / 2
        self.index += 1
        self.misses, self.helped, self.still_since = 0, False, None
        won = self.index >= len(self.moves)
        event = dict(move=self.index - 1, kind=move.kind, limb=move.limb, ko=move.last, power=power,
                     score=None if score is None else round(score))
        if won:
            self.phase, self.again_at = "won", now + AGAIN_S
            self.passing = Held()
            self._event("land", **event)
            self._event("won", form=round(float(np.mean(self.scores))) if self.scores else 0,
                        hits=self.hits_taken, shown=self.shown, say="Well done. All enemies are down.")
            return
        new = self.move.enemy != move.enemy
        if new:
            self.health = min(100, self.health + BREATH)
        self._new_try(now + (self.difficulty.linger + self.entrance if new else 0.6))
        self._event("land", **event, say="" if new else self._call(new=False))
        if new:
            self._event("enemy", index=self.move.enemy, seconds=self.entrance, linger=self.difficulty.linger, say=self._call(new=True))
