"""Is this the move the game waits for? Judged by what a webcam can see.

Learn mode compares you with the teacher joint by joint. In a fight that is too
strict: a higher stance than the teacher's is still the right move, and side-on
to the camera one shoulder or a foot is easily hidden. So here five things are
asked one by one, each with room that depends on the level, and progress is
measured from your own last pose, not from the teacher's.
"""
from dataclasses import dataclass, field

import numpy as np

from sensei_k.biomechanics import (HEAD_ON_EXTRA, LEGS, MIN_VISIBILITY, TOLERANCE, _feet, compare, features,
                                   head_on, moved_from, turn, turn_between, wrap)
from sensei_k.coaching import corrections, turn_cue

MIN_COVERAGE = 0.45       # share of the teacher's joints that must show on you
SHOULDERS, HIPS = (11, 12), (23, 24)
ARMS = {side: {n: TOLERANCE[n] for n in TOLERANCE if n.startswith(side) and n.split("_", 1)[1] in ("elbow", "upper_arm", "forearm")}
        for side in ("left", "right")}


@dataclass(frozen=True)
class Ease:
    legs: float        # how much more room than in Learn mode
    arms: float
    match: float       # needed likeness, in %
    moved: float       # how far you must have come from your last pose, 0 to 1
    arm: float         # the same, for the arm that does the move
    stance: float      # how long your stance must be, as a part of the teacher's
    facing: float      # degrees


EASE = {"Beginner": Ease(1.8, 1.4, 75, 0.30, 0.42, 0.15, 42),
        "Normal": Ease(1.25, 1.15, 80, 0.45, 0.42, 0.35, 35),
        "Master": Ease(1.0, 1.0, 85, 0.50, 0.45, 0.45, 35)}


@dataclass
class Verdict:
    good: bool = False
    near: bool = False          # the right move, but not good enough yet
    seen: bool = False
    score: float = 0.0
    moved: float = 0.0
    arm: float = 0.0
    stance: float | None = None     # None when the feet cannot be seen
    off: float | None = None
    checks: list = field(default_factory=list)     # (what, whether it is right), in the order to fix them
    fix: str = ""               # the one thing to do next
    match: object = None


def whole_trunk(landmarks):
    """Side-on, the far shoulder or hip is hidden behind you. The tracker still
    knows where it is, because a trunk is stiff, so one of each is enough."""
    if landmarks is None or not np.isfinite(landmarks).all():
        return None
    if min(landmarks[SHOULDERS, 3].max(), landmarks[HIPS, 3].max()) < MIN_VISIBILITY:
        return landmarks
    fixed = landmarks.copy()
    for pair in (SHOULDERS, HIPS):
        fixed[pair, 3] = np.maximum(fixed[pair, 3], MIN_VISIBILITY)
    return fixed


def see(landmarks):
    """The features of a tracked body, or None."""
    fixed = whole_trunk(landmarks)
    return None if fixed is None else features(fixed)


def front_foot(target):
    """Which foot the teacher has in front."""
    across = target.bones[8] + target.bones[9]
    chest = np.array([across[2], -across[0]])
    return "left" if _feet(target.bones) @ chest > 0 else "right"


def stance(you, target, view):
    """How long your stance is along the teacher's: 1 is the same, below 0 has
    the other foot in front. None when a leg is hidden."""
    if not you.bones_seen[4:8].all():
        return None
    way = _feet(turn(target.bones, view))
    return float(_feet(you.bones) @ way / max(way @ way, 1e-9))


def judge(you, move, ease, view, own, ready):
    """view: the way you faced in the ready stance. own, ready: your features when
    your last move counted, and in your ready stance (None if not known)."""
    v = Verdict()
    if you is None:
        return v
    target = move.step.target
    view = view or 0.0
    room = 1 + HEAD_ON_EXTRA * head_on(turn(target.bones, view))
    tolerance = {n: t * (ease.legs * room if n in LEGS else ease.arms) for n, t in TOLERANCE.items()}
    v.match = compare(you, target, tolerance)
    v.score = v.match.score
    v.seen = v.match.coverage >= MIN_COVERAGE
    turned = turn_between(target, you)
    v.off = None if turned is None else wrap(turned - view)
    v.stance = stance(you, target, view)
    arm = ARMS[move.limb]
    arm_seen = f"{move.limb}_forearm" in v.match.errors
    both = {**ARMS["left"], **ARMS["right"]}
    v.moved = moved_from(you, own or move.before, target)
    if arm_seen:
        v.arm = min(moved_from(you, own or move.before, target, both),
                    moved_from(you, ready, target, both) if ready else 1.0)
        # A fist that is where it belongs has arrived, however little it had to move.
        if v.arm > 0 and max(v.match.errors.get(n, 0) / tolerance[n] for n in arm) > 1.15:
            v.arm = min(v.arm, 0.9 * ease.arm)

    facing = v.off is not None and abs(v.off) <= ease.facing
    arm_done = v.arm >= ease.arm
    stance_done = v.stance is None and ease.legs > 1 or v.stance is not None and v.stance >= ease.stance
    enough = v.score >= ease.match and v.moved >= ease.moved
    foot = front_foot(target)
    v.checks = [("I see you", v.seen and v.off is not None), ("Direction", facing),
                (f"{move.limb.capitalize()} arm", arm_done), (f"{foot.capitalize()} foot in front", stance_done),
                ("Form", enough)]
    v.checks = [(what, bool(done)) for what, done in v.checks]
    v.good = all(done for _, done in v.checks)
    v.near = v.seen and v.arm >= 0.7 * ease.arm and v.moved >= 0.7 * ease.moved and v.score >= ease.match - 15
    if not v.good:
        fixes = corrections(you, target, v.match, tolerance, limit=4)
        arm_fix = next((f for f in fixes if move.limb in f and any(w in f for w in ("arm", "elbow", "hand"))), None)
        if v.off is not None and not facing:         # turning may bring a hidden arm into view
            v.fix = turn_cue(-v.off)
        elif not v.checks[0][1]:
            v.fix = ""
        elif not arm_seen:
            v.fix = f"I can't see your {move.limb} arm"
        elif not arm_done:
            v.fix = arm_fix or (f"Punch with your {move.limb} hand" if move.kind == "strike" else f"Block with your {move.limb} arm")
        elif not stance_done:
            v.fix = f"Step your {foot} foot further forward"
        else:
            v.fix = next(iter(fixes), "Sink lower and finish the move")
    return v


def view_problem(image):
    """What of you is outside the camera picture, or "" . image: 33 points, 0 to 1."""
    if image is None or not np.isfinite(image).all():
        return "I can't see you. Step in front of the camera"
    x, y, seen = image[:, 0], image[:, 1], image[:, 3]
    trunk = [0, *SHOULDERS, *HIPS]
    # The picture on the screen is a mirror, so its left is where x is large.
    ends = [*trunk, 15, 16, 27, 28]
    if (x[trunk] > 0.97).any() or (x[ends] > 1.0).sum() >= 2:
        return "You are leaving the picture on the left. Step back to the middle"
    if (x[trunk] < 0.03).any() or (x[ends] < 0.0).sum() >= 2:
        return "You are leaving the picture on the right. Step back to the middle"
    if y[0] < 0.01:
        return "I can't see your head. Step back"
    if (y[[27, 28]] > 0.99).any() or (seen[[27, 28]] < 0.3).all():
        return "I can't see your feet. Step back"
    return ""


def room_to_step(image, aspect):
    """Whether a long step to either side still fits in the picture."""
    if image is None or not np.isfinite(image).all():
        return True
    tall = image[[27, 28], 1].max() - image[0, 1]
    middle = image[[23, 24], 0].mean()
    return min(middle, 1 - middle) > 1.15 * tall / aspect
