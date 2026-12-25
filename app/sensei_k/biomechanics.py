"""Compare two body poses, whatever the body size or camera position.

A pose is MediaPipe's 33 world landmarks as an array of (x, y, z, visibility).
It becomes 16 features: eight joint angles, and the direction of eight limbs
measured from the torso. No Qt here, so everything can be tested on its own.
"""
from dataclasses import dataclass

import numpy as np

MIN_VISIBILITY = 0.5
MIN_COVERAGE = 0.6  # share of the teacher's features that must be visible on you

# name: (landmarks, degrees off at which it counts as wrong, weight)
ANGLES = {
    "left_elbow": ((11, 13, 15), 40, 1.0), "right_elbow": ((12, 14, 16), 40, 1.0),
    "left_shoulder": ((13, 11, 23), 25, 1.0), "right_shoulder": ((14, 12, 24), 25, 1.0),
    "left_hip": ((11, 23, 25), 20, 1.0), "right_hip": ((12, 24, 26), 20, 1.0),
    "left_knee": ((23, 25, 27), 25, 1.5), "right_knee": ((24, 26, 28), 25, 1.5),
}
LIMBS = {
    "left_upper_arm": ((11, 13), 35, 1.0), "right_upper_arm": ((12, 14), 35, 1.0),
    "left_forearm": ((13, 15), 45, 1.0), "right_forearm": ((14, 16), 45, 1.0),
    "left_thigh": ((23, 25), 30, 1.0), "right_thigh": ((24, 26), 30, 1.0),
    "left_shin": ((25, 27), 30, 1.0), "right_shin": ((26, 28), 30, 1.0),
}
TOLERANCE = {n: v[1] for n, v in {**ANGLES, **LIMBS}.items()}
WEIGHT = {n: v[2] for n, v in {**ANGLES, **LIMBS}.items()}
TORSO = (11, 12, 23, 24)
LEGS = ("left_hip", "right_hip", "left_knee", "right_knee",
        "left_thigh", "right_thigh", "left_shin", "right_shin")
# What shows which way a body is turned: the limbs, the shoulders and the hips.
BONES = [ends for ends, _, _ in LIMBS.values()] + [(12, 11), (24, 23)]
BONE_WEIGHT = np.array([1, 1, 1, 1, 1.5, 1.5, 1, 1, 2, 2])
WIDE_STANCE = 0.8       # feet this many thigh lengths apart make a long stance
HEAD_ON_EXTRA = 0.6     # leg tolerance grows this much for a stance aimed at the camera


@dataclass
class Features:
    angles: dict   # name -> degrees, or None when hidden
    limbs: dict    # name -> unit vector (to your left, up, forward), or None
    bones: np.ndarray      # unit vectors as the camera sees them, one per BONES row
    bones_seen: np.ndarray


@dataclass
class Match:
    score: float        # 0 to 100
    coverage: float     # share of the teacher's features seen on you
    errors: dict        # name -> degrees off, only for compared features


def _unit(v):
    return v / max(float(np.linalg.norm(v)), 1e-9)


def _between(u, v):
    return float(np.degrees(np.arccos(np.clip(_unit(u) @ _unit(v), -1, 1))))


def torso_axes(points):
    """Rows: toward the left side, up the spine, out of the chest."""
    up = _unit((points[11] + points[12] - points[23] - points[24]) / 2)
    left = points[11] - points[12] + points[23] - points[24]
    left = _unit(left - (left @ up) * up)
    # MediaPipe's y runs down and z away from the camera, a right-handed set,
    # so left x up points out of the chest.
    return np.array([left, up, np.cross(left, up)])


def features(landmarks):
    points, visible = landmarks[:, :3], landmarks[:, 3] >= MIN_VISIBILITY
    if not np.isfinite(points).all():
        return None
    angles, limbs = {}, {}
    for name, ((a, b, c), _, _) in ANGLES.items():
        seen = visible[[a, b, c]].all()
        angles[name] = _between(points[a] - points[b], points[c] - points[b]) if seen else None
    axes = torso_axes(points) if visible[list(TORSO)].all() else None
    for name, ((a, b), _, _) in LIMBS.items():
        seen = axes is not None and visible[[a, b]].all()
        limbs[name] = axes @ _unit(points[b] - points[a]) if seen else None
    ends = np.array(BONES)
    bones = points[ends[:, 1]] - points[ends[:, 0]]
    bones = bones / np.maximum(np.linalg.norm(bones, axis=1, keepdims=True), 1e-9)
    return Features(angles, limbs, bones, visible[ends].all(axis=1))


def wrap(degrees):
    """The same angle between -180 and 180."""
    return (degrees + 180) % 360 - 180


def turn(bones, degrees):
    """Turn a body about the vertical. Positive is toward its own left."""
    c, s = np.cos(np.radians(degrees)), np.sin(np.radians(degrees))
    x, y, z = bones.T
    return np.array([c * x - s * z, y, s * x + c * z]).T


def turn_between(teacher, you):
    """Degrees the teacher must turn to line up with you, or None if unclear.

    This fits the whole body, so one badly tracked arm does not upset it.
    """
    seen = teacher.bones_seen & you.bones_seen
    if seen.sum() < 5:
        return None
    a, b, w = teacher.bones[seen], you.bones[seen], BONE_WEIGHT[seen]
    sine = (w * (a[:, 0] * b[:, 2] - a[:, 2] * b[:, 0])).sum()
    cosine = (w * (a[:, 0] * b[:, 0] + a[:, 2] * b[:, 2])).sum()
    return float(np.degrees(np.arctan2(sine, cosine)))


def heading(you):
    """The way you face on your own terms, whatever the move: along a long
    stance toward the front foot, or else straight out of the chest. In
    degrees, 0 toward the camera and 90 to the left of it. None if hidden."""
    if not you.bones_seen[8:].all():
        return None
    across = you.bones[8] + you.bones[9]                # right side to left side
    chest = np.array([across[2], -across[0]])           # x and z, out of the chest
    way = chest
    if you.bones_seen[4:8].all():
        feet = _feet(you.bones)
        if np.hypot(*feet) >= WIDE_STANCE:
            way = feet if feet @ chest > 0 else -feet
    return float(np.degrees(np.arctan2(way[0], -way[1])))


def _feet(bones):
    """From the right foot to the left on the floor, in thigh lengths."""
    return (bones[4] + bones[6] - bones[5] - bones[7])[[0, 2]]


def head_on(bones):
    """How much a long stance points along the camera's view: 0 (45 degrees or
    more away from it) to 1 (straight at the camera, or straight away)."""
    across, depth = _feet(bones)
    length = float(np.hypot(across, depth))
    if length < WIDE_STANCE:
        return 0.0
    return float(np.clip((abs(depth) / length - 0.707) / 0.293, 0, 1))


def tolerances(teacher, view):
    """Tolerance per feature. The camera sees only about half the length of a
    stance that points at it, so the legs get more room there."""
    if view is None:
        return TOLERANCE
    extra = 1 + HEAD_ON_EXTRA * head_on(turn(teacher.bones, view))
    return {n: t * extra if n in LEGS else t for n, t in TOLERANCE.items()}


def compare(you, teacher, tolerance=TOLERANCE):
    """Score your features against the teacher's."""
    errors, wanted, weight_seen, points = {}, 0.0, 0.0, 0.0
    for name in TOLERANCE:
        group_t = teacher.angles if name in ANGLES else teacher.limbs
        group_y = you.angles if name in ANGLES else you.limbs
        target, value = group_t[name], group_y[name]
        if target is None:
            continue
        wanted += WEIGHT[name]
        if value is None:
            continue
        error = abs(value - target) if name in ANGLES else _between(value, target)
        errors[name] = error
        weight_seen += WEIGHT[name]
        points += WEIGHT[name] * credit(error, tolerance[name])
    coverage = weight_seen / wanted if wanted else 0.0
    score = 100 * points / weight_seen if weight_seen else 0.0
    return Match(score, coverage, errors)


def credit(error, tolerance):
    """Full marks up to half the tolerance, falling to none at 1.5 times it."""
    return float(np.clip(1.5 - error / tolerance, 0, 1))


def difference(a, b, name):
    """Degrees between two poses for one feature, or None if hidden in either."""
    group_a, group_b = (a.angles, b.angles) if name in ANGLES else (a.limbs, b.limbs)
    if group_a[name] is None or group_b[name] is None:
        return None
    if name in ANGLES:
        return abs(group_a[name] - group_b[name])
    return _between(group_a[name], group_b[name])


def moved_from(you, before, target, tolerance=TOLERANCE):
    """How far you have moved from one of the teacher's poses to the next.

    0 means you are still in the old pose, 1 means you are in the new one.
    Two karate moves can share the same stance, so a good overall score does
    not prove you did the new move. This looks only at what has to change.
    """
    near, far = 0.0, 0.0
    for name in tolerance:
        change = difference(before, target, name)
        to_new = difference(you, target, name)
        to_old = difference(you, before, name)
        if None in (change, to_new, to_old) or change < 0.5 * tolerance[name]:
            continue
        # Larger changes are easier to tell apart from tracking noise.
        weight = change / tolerance[name]
        near += weight * to_new / tolerance[name]
        far += weight * to_old / tolerance[name]
    return far / (near + far) if near + far else 1.0
