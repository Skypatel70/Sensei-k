"""Is this the move the game waits for? Judged by what a webcam can see.

Learn mode compares you with the teacher joint by joint. In a fight that is too
strict: a higher stance than the teacher's is still the right move, and side-on
to the camera one shoulder or a foot is easily hidden. So here five things are
asked one by one, each with room that depends on the level, and progress is
measured from your own last pose, not from the teacher's.
"""
from dataclasses import dataclass, field, replace

import numpy as np

from sensei_k.biomechanics import (HEAD_ON_EXTRA, LEGS, MIN_VISIBILITY, TOLERANCE, _feet, compare, difference, features,
                                   head_on, heading, moved_from, turn, turn_between, wrap)
from sensei_k.coaching import corrections, turn_cue

MIN_COVERAGE = 0.45       # share of the teacher's joints that must show on you
AWAY, SIDEWAYS = 130, 100    # degrees from the camera: past AWAY it sees your back, past SIDEWAYS perhaps one arm
HALF_SEEN = 0.3         # an elbow seen this much counts when its fist is seen well
STILL = 0.40              # with your back to the camera: this much unlike the last move, or you have not moved
RIVAL = 0.5               # an arm this much nearer to another move of the kata does that one
THERE = 0.65              # an arm whose every part is this near has arrived
BEHIND_STANCE = 0.12      # from behind, a camera sees little of how long a stance is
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
    fixed = landmarks.copy()
    # In a punch to the side the chest hides the elbow a little; the fist still shows where the arm is.
    for elbow, wrist in ((13, 15), (14, 16)):
        if fixed[wrist, 3] >= MIN_VISIBILITY and fixed[elbow, 3] >= HALF_SEEN:
            fixed[elbow, 3] = max(fixed[elbow, 3], MIN_VISIBILITY)
    if min(landmarks[SHOULDERS, 3].max(), landmarks[HIPS, 3].max()) < MIN_VISIBILITY:
        return fixed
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


def arm_off(you, target, side):
    """How far the elbow, upper arm and forearm are from the target's, in tolerances. None when hidden."""
    off = [difference(you, target, n) for n in ARMS[side]]
    return None if None in off else np.array(off) / list(ARMS[side].values())


def far_from(you, target, side):
    off = arm_off(you, target, side)
    return off is not None and off.max() > THERE


def rivals(steps, targets, index, side):
    """The moves of the kata in which this arm does something clearly different."""
    name = lambda i: steps[i].name.lower().partition(" with ")[0]
    out = []
    for i, target in enumerate(targets):
        off = arm_off(target, targets[index], side)
        if name(i) != name(index) and off is not None and off.max() > 0.85:
            out.append(target)
    return tuple(out)


def trunk_turn(target, you):
    """Degrees between the way two trunks face."""
    across = [(f.bones[8] + f.bones[9])[[0, 2]] for f in (target, you)]
    a, b = (np.degrees(np.arctan2(z, x)) for x, z in across)
    return float(wrap(b - a))


def away(target, view):
    """How far from the camera a body faces that does this move: 0 to 180 degrees."""
    way = heading(replace(target, bones=turn(target.bones, view), bones_seen=np.ones(len(target.bones), bool)))
    return abs(wrap(way))


def judge(you, move, ease, view, own, ready):
    """you: from see(). view: the way you faced in the ready stance. own, ready: your features when
    your last move counted, and in your ready stance (None if not known)."""
    v = Verdict()
    if you is None:
        return v
    target = move.step.target
    view = view or 0.0
    room = 1 + HEAD_ON_EXTRA * head_on(turn(target.bones, view))
    # With your back to the camera your body hides your arms, and often a knee. Then
    # count what is left: the way you face, and which foot is in front of the other.
    arm = ARMS[move.limb]
    arm_seen = you.limbs[f"{move.limb}_forearm"] is not None
    behind = away(target, view) > (AWAY if arm_seen else SIDEWAYS)
    tolerance = {n: t * (ease.legs * room if n in LEGS else ease.arms * (2 if behind else 1)) for n, t in TOLERANCE.items()}
    v.match = compare(you, target, tolerance)
    v.score = v.match.score
    v.seen = v.match.coverage >= MIN_COVERAGE
    turned = turn_between(target, you)
    if turned is not None:
        # The whole pose tells the way best, but halfway through a step the other foot
        # is still in front and pulls it round. Then the trunk knows better.
        v.off = min(wrap(turned - view), wrap(trunk_turn(target, you) - view), key=abs)
    v.stance = stance(replace(you, bones_seen=np.ones(len(you.bones), bool)) if behind else you, target, view)
    both = {**ARMS["left"], **ARMS["right"]}
    v.moved = moved_from(you, own or move.before, target)
    if arm_seen:
        def came(before, alone):
            whole = moved_from(you, before, target, both)
            return max(whole, moved_from(you, before, target, arm)) if alone else whole
        # The other arm counts too, but it is often hidden: this one alone will do if it had far to go.
        before = own or move.before
        v.arm = min(came(before, far_from(before, target, move.limb)), came(ready, True) if ready else 1.0)
        # A fist that is where it belongs has arrived, however little it had to move.
        if v.arm > 0 and max(v.match.errors.get(n, 0) / tolerance[n] for n in arm) > 1.15:
            v.arm = min(v.arm, 0.9 * ease.arm)
        # On the easy level there is much room, but doing another move is not doing this one.
        mine = arm_off(you, target, move.limb)
        if mine is not None:
            if any(arm_off(you, other, move.limb).mean() < RIVAL * mine.mean() for other in move.rivals):
                v.arm = min(v.arm, 0.9 * ease.arm)
            elif mine.max() < THERE and ready and far_from(ready, target, move.limb):
                v.arm = max(v.arm, ease.arm)

    need = ease.stance
    facing = v.off is not None and abs(v.off) <= ease.facing
    if behind and facing:
        v.seen, arm_seen, need = True, True, BEHIND_STANCE
        v.arm = max(v.arm, ease.arm)
        if own is None or float(np.linalg.norm(you.bones - own.bones, axis=1).mean()) > STILL:
            v.moved = max(v.moved, ease.moved)
    arm_done = v.arm >= ease.arm
    stance_done = v.stance is None and ease.legs > 1 or v.stance is not None and v.stance >= need
    enough = v.score >= ease.match and max(v.moved, v.arm - 0.2) >= ease.moved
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
            v.fix = arm_fix or (f"Punch with your {move.limb} hand" if "punch" in move.step.name.lower() else
                                f"Strike with your {move.limb} arm" if "block" not in move.step.name.lower() else f"Block with your {move.limb} arm")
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
