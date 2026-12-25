"""Animate Heian Shodan from the rules of the form, the way an animator would.

    python tools/animate.py            (from the game folder)

A tracked video gives poses that are almost right: stances of every width, hips that
are not quite square, feet that point away. So nothing here is copied from a video.
Every pose is set up from what Shotokan asks for:
  - front stance: two shoulders long and hips wide, front knee over the foot, back leg
    straight, back foot turned out 35 degrees. Back stance: heels on one line, the
    weight over the bent back leg;
  - hips half turned away in the blocks, square in the punches, and always level;
  - every block starts from its crossed arms, every punch from the hip, and the
    technique ends just after the foot is down;
  - the stepping foot passes close to the standing one.
Between the poses a standing foot stays in one place, the legs are solved from the hips
and feet (inverse kinematics), and speed and acceleration never jump.
Writes motions/heian_shodan_moves.json for Godot and .npz for matching the player.

The rules compare the player with these poses as a webcam sees them, which is not quite
how they are: a punch at the camera looks short, a hip half hidden looks turned. So their
targets lie halfway between this fighter as tracked through a virtual webcam
(motions/camera_poses.json) and the filmed teacher, tracked in the same way.
"""
import json
import sys
from pathlib import Path

import numpy as np

GAME = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(GAME), str(GAME.parent / "app")]
from sensei_fight.motion import build, directions  # noqa: E402
from sensei_k.biomechanics import turn as turn_body  # noqa: E402

FPS = 60
# The fighter's own measures in metres (godot/fighter.glb). Here x is the
# fighter's right, y is up and -z is the front of the kata, as in Godot.
THIGH, SHIN, ANKLE, HIP_SIDE = 0.4144, 0.4148, 0.0692, 0.1058
UPPER, FORE, SHOULDER_SIDE, SHOULDER_UP = 0.246, 0.254, 0.182, 0.449
FLIP = np.array([-1.0, -1.0, 1.0])          # to and from the tracker's axes
UP = np.array([0.0, 1.0, 0.0])
FLAT = np.array([1.0, 0.0, 1.0])

LONG, WIDE, LOW = 0.94, 0.24, 0.655          # front stance, and how high the hips are in it
BACK_LONG, BACK_LOW, BACK_PART = 0.80, 0.665, 0.32      # back stance: the hips are this far from the back foot
READY_WIDE, READY_HIGH = 0.32, 0.865
TURNED = 42                                  # half turned away, in the blocks
AHEAD = 0.12                                 # the hips are at most this far before the middle of a front stance

# step, the foot that moves, which way (degrees to the left of the front, never wrapping),
# the technique, and how the foot gets there: seconds, the way the hips face, for every
# moment it is in the air; then the seconds to landing, and to the end of the technique.
STEPS = [
    (2, "L", 90, "down", [(0.30, 30), (0.24, 70)], 0.24, 0.26),
    (3, "R", 90, "punch", [(0.28, 80)], 0.24, 0.24),
    (4, "R", -90, "down", [(0.28, 50), (0.24, -35)], 0.26, 0.26),
    (5, "R", -90, "hammer", [(0.28, -35), (0.24, -45)], 0.24, 0.24),
    (6, "L", -90, "punch", [(0.28, -80)], 0.24, 0.24),
    (7, "L", 0, "down", [(0.30, -50)], 0.26, 0.26),
    (8, "R", 0, "rise", [(0.32, -10)], 0.27, 0.27),
    (9, "L", 0, "rise", [(0.30, 10)], 0.26, 0.26),
    (10, "R", 0, "rise", [(0.30, -10)], 0.26, 0.26),
    (11, "L", 270, "down", [(0.32, 85), (0.30, 185)], 0.28, 0.26),
    (12, "R", 270, "punch", [(0.28, 260)], 0.24, 0.24),
    (13, "R", 90, "down", [(0.28, 230), (0.24, 145)], 0.26, 0.26),
    (14, "L", 90, "punch", [(0.28, 100)], 0.24, 0.24),
    (15, "L", 180, "down", [(0.30, 130)], 0.26, 0.26),
    (16, "R", 180, "punch", [(0.28, 170)], 0.24, 0.24),
    (17, "L", 180, "punch", [(0.28, 190)], 0.24, 0.24),
    (18, "R", 180, "punch", [(0.28, 170)], 0.24, 0.24),
    (19, "L", 450, "knife", [(0.34, 265), (0.34, 365)], 0.32, 0.27),
    (20, "R", 405, "knife", [(0.30, 420)], 0.26, 0.26),
    (21, "R", 270, "knife", [(0.30, 350)], 0.28, 0.27),
    (22, "L", 315, "knife", [(0.30, 295)], 0.26, 0.26),
]
FIRST = 330                    # the first picture of the video that was tracked
# An arm behind the body is only guessed. The same arm shows well in another move,
# or the other arm does in the mirrored one: (step, arm): (step, arm to take).
OTHER_VIEW = {(3, "L"): (17, "R"), (6, "R"): (17, "R"), (7, "R"): (2, "R"), (9, "L"): (8, "R"), (9, "R"): (8, "L"),
              (10, "R"): (8, "R"), (10, "L"): (8, "L"), (12, "L"): (17, "R"), (14, "R"): (17, "R"), (16, "L"): (17, "R"),
              (18, "L"): (17, "R"), (20, "L"): (21, "L"), (22, "R"): (19, "R")}
HELD_S = 0.12                  # shortest stop in a held key
LEAD_S = {"hips": 0.035, "chest": 0.015, "arms": -0.015}
REACH = 0.985                  # a leg this straight looks straight; the last bit snaps the knee
STRAIGHT = 172                 # an elbow is never locked
LIFT = 0.035                   # a karate step skims the floor


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def toward(degrees):
    a = np.radians(degrees)
    return np.stack([-np.sin(a), 0 * a, -np.cos(a)], axis=-1)


def axes(left, up):
    """Rows right, up, back."""
    right = unit(-left)
    back = unit(np.cross(right, up))
    return np.stack([right, np.cross(back, right), back], axis=-2)


def spline(knots, values):
    """The smoothest curve of fifth powers through all values, at rest at both ends."""
    knots, values = np.asarray(knots, float), np.asarray(values, float)
    n, wide = len(knots) - 1, np.diff(knots)

    def row(i, u, order):          # the `order`th derivative of piece i, at u from 0 to 1
        out = np.zeros(6 * n)
        for power in range(order, 6):
            factor = np.prod(np.arange(power - order + 1, power + 1)) if order else 1
            out[6 * i + power] = factor * u ** (power - order) / wide[i] ** order
        return out

    rows, right = [], []
    for i in range(n):             # each piece starts and ends at its values
        rows += [row(i, 0.0, 0), row(i, 1.0, 0)]
        right += [values[i], values[i + 1]]
    none = np.zeros(values.shape[1:])
    for i in range(n - 1):         # nothing jumps where two pieces meet
        rows += [row(i, 1.0, order) - row(i + 1, 0.0, order) for order in range(1, 5)]
        right += [none] * 4
    rows += [row(i, u, order) for i, u in ((0, 0.0), (n - 1, 1.0)) for order in (1, 2)]
    right += [none] * 4
    rows, right = np.array(rows), np.array(right).reshape(6 * n, -1)
    size = np.abs(rows).max(axis=1, keepdims=True)
    parts = np.linalg.solve(rows / size, right / size).reshape(n, 6, -1)

    def curve_at(t):
        i = np.clip(np.searchsorted(knots, t, side="right") - 1, 0, n - 1)
        u = (t - knots[i]) / wide[i]
        return np.einsum("tp,tpv->tv", u[:, None] ** np.arange(6), parts[i]).reshape((len(t),) + values.shape[1:])
    return curve_at


def soft(x, sigma):
    """Each value with its neighbours, `sigma` pictures wide."""
    wide = int(4 * sigma + 0.5)
    bell = np.exp(-0.5 * (np.arange(-wide, wide + 1) / sigma) ** 2)
    x = np.pad(x, [(wide, wide)] + [(0, 0)] * (x.ndim - 1), mode="edge")
    return np.apply_along_axis(np.convolve, 0, x, bell / bell.sum(), mode="valid")


def soft_floor(x, reach, sigma):
    """Never above the lowest value within `reach` pictures, and smooth."""
    return soft(np.lib.stride_tricks.sliding_window_view(np.pad(x, reach, mode="edge"), 2 * reach + 1).min(axis=1), sigma)


def curve(times, values, held, at):
    """Through every key. It rests in the held ones and flows through the others."""
    times, values = np.asarray(times, float), np.asarray(values, float)
    out = np.empty((len(at),) + values.shape[1:])
    stops = [i for i, h in enumerate(held) if h]
    out[at <= times[0]] = values[0]
    for a, b in zip(stops, stops[1:]):
        t0, t1 = times[a] + (HELD_S if a else 0), times[b]
        knots = np.r_[t0, times[a + 1:b + 1]]
        s = spline(knots, values[a:b + 1])
        now = (at > times[a]) & (at <= t1)
        out[now] = s(np.maximum(at[now], t0))
    out[at > times[stops[-1]]] = values[stops[-1]]
    return out


def leg(hip, ankle, knee):
    """The two bones from hip to ankle, bending toward `knee`."""
    way = ankle - hip
    far = np.clip(np.linalg.norm(way, axis=-1, keepdims=True), 0.2, (THIGH + SHIN) * 0.9995)
    way = unit(way)
    knee = unit(knee - way * (knee * way).sum(-1, keepdims=True))
    along = (THIGH ** 2 - SHIN ** 2 + far ** 2) / (2 * far)
    out = np.sqrt(np.maximum(THIGH ** 2 - along ** 2, 0))
    return unit(way * along + knee * out), unit(way * (far - along) - knee * out)


OTHER = {"L": "R", "R": "L"}
LEFT = {"L": 1, "R": -1}


def bend(way, opening, elbow):
    """The two bones of an arm that points along `way` and is open this much, the elbow toward `elbow`."""
    far = np.sqrt(UPPER ** 2 + FORE ** 2 - 2 * UPPER * FORE * np.cos(np.radians(opening)))[..., None]
    way = unit(way)
    elbow = unit(elbow - way * (elbow * way).sum(-1, keepdims=True))
    along = (UPPER ** 2 - FORE ** 2 + far ** 2) / (2 * far)
    out = np.sqrt(np.maximum(UPPER ** 2 - along ** 2, 0))
    return unit(way * along + elbow * out), unit(way * (far - along) - elbow * out)


def arm(s, chest, way, forward, out, up, elbow):
    """Where the fist is: forward, out to the arm's own side and up from the middle of the hips, seen
    along `way`. elbow: forward, out, up. Returns, as the chest has them, the line from shoulder to fist,
    the way to the elbow, and how far the elbow is open in degrees."""
    f, side = toward(way), toward(way + 90) * LEFT[s]
    own = axes(toward(chest + 90.0), UP)
    line = own @ (f * forward + side * out + UP * up) - [-LEFT[s] * SHOULDER_SIDE, SHOULDER_UP, 0.0]
    far = np.linalg.norm(line)
    opening = np.degrees(np.arccos(np.clip((UPPER ** 2 + FORE ** 2 - far ** 2) / (2 * UPPER * FORE), -1, 1)))
    opening = min(opening, STRAIGHT)
    far = np.sqrt(UPPER ** 2 + FORE ** 2 - 2 * UPPER * FORE * np.cos(np.radians(opening)))
    return dict(line=unit(line) * far, elbow=own @ unit(f * elbow[0] + side * elbow[1] + UP * elbow[2]), opening=opening)


# Where the arms are, by name. `c` is the way the chest faces and `r` the way of the move.
ARMS = {
    "ready": lambda s, c, r: arm(s, c, c, 0.17, 0.10, -0.01, (-0.5, 1, 0)),
    # At the hip: the elbow straight back, the fist just over the belt.
    "hip": lambda s, c, r: arm(s, c, c, 0.06, 0.17, 0.215, (-1, 0.1, -0.2)),
    # A straight punch ends in the middle, at the height of the solar plexus.
    "punch": lambda s, c, r: arm(s, c, r, 0.60, 0.0, 0.33, (0, 0.4, -1)),
    # The other arm points at the enemy until the hips turn.
    "guide": lambda s, c, r: arm(s, c, r, 0.46, 0.02, 0.26, (0, 0.6, -1)),
    # Down block: from the other shoulder to a fist and a half over the front knee.
    "down_start": lambda s, c, r: arm(s, c, c, 0.17, -0.15, 0.50, (0.5, 0.6, -1)),
    "down": lambda s, c, r: arm(s, c, r, 0.40, 0.12, -0.02, (0.2, 0.5, -0.6)),
    "low_guide": lambda s, c, r: arm(s, c, c, 0.36, -0.06, 0.10, (0, 0.8, -0.6)),
    # Rising block: the arms cross before the chin; the forearm ends a fist before the forehead.
    "rise_guard": lambda s, c, r: arm(s, c, r, 0.34, -0.02, 0.66, (0, 1, -0.6)),
    "rise_start": lambda s, c, r: arm(s, c, c, 0.27, -0.03, 0.44, (0.1, 0.7, -1)),
    "rise_leave": lambda s, c, r: arm(s, c, c, 0.21, 0.0, 0.52, (0.1, 1, -0.6)),
    "rise": lambda s, c, r: arm(s, c, r, 0.29, -0.01, 0.745, (0.35, 1, -0.2)),
    # Hammer fist: in to the other hip, over the head, down on the enemy.
    "hammer_in": lambda s, c, r: arm(s, c, c, 0.20, -0.16, 0.24, (0.3, 1, -0.3)),
    "hammer_up": lambda s, c, r: arm(s, c, c, 0.12, -0.04, 0.84, (0.7, 0.8, 0.1)),
    "hammer": lambda s, c, r: arm(s, c, r, 0.55, 0.04, 0.42, (0, 0.6, -1)),
    # Knife hand: from the other ear; it ends as high as the shoulder, the elbow bent square.
    "knife_start": lambda s, c, r: arm(s, c, c, 0.14, -0.14, 0.60, (0.6, 0.6, -0.8)),
    "knife_guide": lambda s, c, r: arm(s, c, r, 0.42, 0.0, 0.30, (0, 0.8, -0.8)),
    "knife": lambda s, c, r: arm(s, c, r, 0.44, 0.10, 0.44, (0, 0.25, -1)),
    "knife_other": lambda s, c, r: arm(s, c, c, 0.16, 0.0, 0.27, (-0.6, 1, -0.5)),
}


def stance(kind, s, r, standing):
    """The front foot `s` one stance ahead of the standing one, and where the hips are."""
    if kind == "knife":
        front = standing + toward(r) * BACK_LONG
        return front, standing + toward(r) * BACK_LONG * BACK_PART, BACK_LOW
    front = standing + toward(r) * LONG + toward(r + 90) * LEFT[s] * WIDE
    return front, None, LOW


def hips_between(front, back, r, facing, s, low):
    """In a front stance: as far forward as the straight back leg lets them."""
    middle = (front + back) / 2
    joint = -toward(facing + 90) * LEFT[s] * HIP_SIDE
    for ahead in np.arange(AHEAD, -0.10, -0.002):
        hips = middle + toward(r) * ahead + UP * low
        if np.linalg.norm(hips + joint - back - UP * ANKLE) <= (THIGH + SHIN) * REACH:
            break
    return hips


def key_poses():
    """Hips, feet, arms and turns for every key, all in one room."""
    feet = {"L": toward(90.0) * READY_WIDE / 2, "R": toward(-90.0) * READY_WIDE / 2}
    keys = []

    def key(step, seconds, held, hips, facing, look, toes, arms, r, air=None):
        ways = {s: ARMS[arms[s]](s, facing, r) for s in "LR"}
        keys.append(dict(step=step, seconds=seconds, held=held, hips=hips, facing=facing, look=look, toes=toes, arms=ways,
                         feet={s: feet[s] + UP * (ANKLE + (LIFT if s == air else 0)) for s in "LR"}, air=air))

    ready = {"L": "ready", "R": "ready"}
    key(1, 0.0, True, UP * READY_HIGH, 0, 0, {"L": 25, "R": -25}, ready, 0)
    before, looked, low = "ready", 0, READY_HIGH
    for step, s, r, what, path, land, end in STEPS:
        o, side = OTHER[s], LEFT[s]
        standing = feet[o].copy()
        front, over, high = stance(what, s, r, standing)
        out = 88 if what == "knife" else 35
        toes = {s: r, o: r - side * out}
        final = {"punch": r, "hammer": r - side * 25}.get(what, r - side * TURNED)
        coil = r - side * 25 if what == "punch" else r + side * (5 if what in ("rise", "hammer") else 12)
        was_out = keys[-1]["toes"][o]
        pulls = {"down": "down_start", "knife": "knife_start", "rise": "hip", "punch": "hip", "hammer": "hammer_in"}[what]
        # In the air: close to the standing foot, the hips over it.
        for i, (seconds, facing) in enumerate(path):
            part = (i + 1) / (len(path) + 1)
            feet[s] = standing + toward(facing + 90) * side * 0.17 + toward(facing) * 0.02
            hips = standing + toward(facing + 90) * side * 0.06 + UP * (low + (high - low) * part)
            arms = {s: pulls, o: {"down": "low_guide", "knife": "knife_guide", "rise": "rise_guard", "punch": "guide",
                                  "hammer": "hip"}[what]}
            if what == "hammer":
                feet[s] = standing + toward(r) * (0.42, 0.55)[i] + toward(r + 90) * side * WIDE * 0.6
                hips = (feet[s] + standing) / 2 + UP * (0.76, 0.78)[i]
                arms[s] = ("hammer_in", "hammer_up")[i]
            turning = {s: facing, o: was_out + (toes[o] - was_out) * min(1, part * 1.3)}
            key(step, seconds, False, hips, facing, looked + (r - looked) * min(1, 0.3 + part), turning, arms, facing, air=s)
        # The foot is down, the arms are still drawn: then hips and arms go together.
        feet[s] = front
        place = lambda facing: over + UP * high if over is not None else hips_between(front, standing, r, facing, s, high)
        arms = {"down": {s: "down_start", o: "low_guide"}, "knife": {s: "knife_start", o: "knife_guide"},
                "rise": {s: "rise_start", o: "rise_leave"}, "punch": {s: "hip", o: "guide"},
                "hammer": {s: "hammer_up", o: "hip"}}[what]
        key(step, land, False, place(coil) - toward(r) * 0.05, coil, r, toes, arms, r)
        arms = {"knife": {s: "knife", o: "knife_other"}}.get(what, {s: what, o: "hip"})
        key(step, end, True, place(final), final, r, toes, arms, r)
        looked, low = r, high
    # Finish: the front foot comes back, the ready stance again.
    r = 360
    standing = feet["R"].copy()
    feet["L"] = standing + toward(r + 60) * 0.30
    key(23, 0.36, False, (feet["L"] + standing) / 2 + UP * 0.80, 340, 350, {"L": 350, "R": 280}, {"L": "guide", "R": "knife_other"}, r, air="L")
    feet["L"] = standing + toward(r + 90) * READY_WIDE
    middle = (feet["L"] + standing) / 2
    key(23, 0.40, False, middle + UP * 0.85, r, r, {"L": r + 25, "R": r - 25}, ready, r)
    key(23, 0.40, True, middle + UP * READY_HIGH, r, r, {"L": r + 25, "R": r - 25}, ready, r)
    return keys


def animate():
    keys = key_poses()
    times = np.cumsum([k["seconds"] + (HELD_S if i > 1 and keys[i - 1]["held"] else 0) for i, k in enumerate(keys)])
    held = [k["held"] for k in keys]
    at = np.arange(0, times[-1] + HELD_S + 0.5 / FPS, 1 / FPS)
    get = lambda f, part: curve(times, [np.asarray(f(k), float) for k in keys], held, at + LEAD_S[part])

    # Feet: exactly still on the floor, one smooth arc from place to place.
    feet, floor = {}, {}
    for s in "LR":
        feet[s] = np.repeat(keys[0]["feet"][s][None], len(at), axis=0)
        floor[s] = np.ones(len(at), bool)
        i = 0
        while i < len(keys) - 1:
            if keys[i + 1]["air"] != s:
                i += 1
                continue
            j = i + 1
            while keys[j]["air"] == s:
                j += 1
            t0 = times[i] + (HELD_S if held[i] and i else 0)
            path = np.array([k["feet"][s] for k in keys[i:j + 1]])
            flight = spline(np.r_[t0, times[i + 1:j + 1]], path)
            now = (at > t0) & (at < times[j])
            feet[s][now] = flight(at[now])
            feet[s][now, 1] = np.maximum(feet[s][now, 1], ANKLE)
            feet[s][at >= times[j]] = path[-1]
            floor[s][now] = False
            i = j

    facing, chest_turn = get(lambda k: k["facing"], "hips"), get(lambda k: k["facing"], "chest")
    w = np.zeros((len(at), 14, 3))
    w[:, 0], w[:, 1] = toward(facing + 90), toward(chest_turn + 90)
    w[:, 12], w[:, 13] = UP, toward(get(lambda k: k["look"], "hips"))

    # Arms belong to the chest: the fists draw their lines in its space, and the elbows follow.
    chest = axes(w[:, 1], w[:, 12])
    for s, i in (("L", 2), ("R", 4)):
        line, elbow, opening = (get(lambda k: k["arms"][s][part], "arms") for part in ("line", "elbow", "opening"))
        for j, bone in enumerate(bend(line, opening, elbow)):
            w[:, i + j] = np.einsum("nij,ni->nj", chest, unit(soft(bone, 1.6)))

    # Hips on their own curve, as low as the legs need, and never in jumps.
    hips = get(lambda k: k["hips"], "hips")
    joint = {s: LEFT[s] * HIP_SIDE * w[:, 0] for s in "LR"}
    limit = np.full(len(at), 9.0)
    for s in "LR":
        gap = (feet[s] - hips - joint[s]) * FLAT
        limit = np.minimum(limit, feet[s][:, 1] + np.sqrt(np.maximum(((THIGH + SHIN) * REACH) ** 2 - (gap ** 2).sum(1), 0.01)))
    hips[:, 1] = soft_floor(np.minimum(hips[:, 1], limit), 6, 4.5)
    # A knee goes over its foot, and in a wide turn it goes round with the hips.
    for s, i in (("L", 6), ("R", 8)):
        toes = get(lambda k: k["toes"][s], "hips")
        w[:, 10 + (s == "R")] = toward(toes)
        w[:, i], w[:, i + 1] = leg(hips + joint[s], feet[s], toward(toes) + 0.25 * toward(facing))

    spans, last = {}, 0
    for step in sorted({k["step"] for k in keys}):
        end = max(i for i, k in enumerate(keys) if k["step"] == step)
        stop = round((times[end] + HELD_S / 2) * FPS) if step > 1 else 0
        spans[step] = (last, stop)
        last = stop
    return w, hips, feet, floor, spans


def shown_poses(points, plan):
    """Every held pose of the filmed teacher as tracked, front ahead, with the arms that were hidden taken from the other views."""
    poses = []
    for s in plan["steps"]:
        f = round(s["keyframe_ms"] * plan["fps"] / 1000) - FIRST
        pose = np.median(points[f - 2:f + 3], axis=0)
        pose[:, :3] = turn_body(pose[:, :3], -s["camera_degrees"])
        poses.append(pose)
    ends = {"L": (11, 13, 15), "R": (12, 14, 16)}
    chest = [axes(w[1], w[12]) for w in (unit(directions(p) * FLIP) for p in poses)]
    before = [p.copy() for p in poses]
    for (step, s), (other, t) in OTHER_VIEW.items():
        there, here = before[other - 1], poses[step - 1]
        for (a, b), (c, d) in zip(zip(ends[t], ends[t][1:]), zip(ends[s], ends[s][1:])):
            part = chest[other - 1] @ ((there[b, :3] - there[a, :3]) * FLIP) * ([1, 1, 1] if s == t else [-1, 1, 1])
            here[d, :3] = here[c, :3] + (part @ chest[step - 1]) * FLIP
            here[d, 3] = there[b, 3]
    return np.array(poses)


def targets(form, kata):
    """What a camera sees of every held pose, for the rules."""
    folder = GAME.parent / "app" / "katas" / kata
    plan = json.loads((folder / f"{kata}.blueprint.json").read_text(encoding="utf-8"))
    world = np.load(folder / f"{kata}.landmarks.npz")["world"].astype(float)
    seen = np.array(json.loads((GAME / "motions" / "camera_poses.json").read_text()))
    # Where the tracking was far off, it took one limb for the other.
    far = (seen * form).sum(axis=-1) < 0.5
    seen[far] = form[far]
    return build(unit(seen + directions(shown_poses(world, plan))))


def main(kata="heian_shodan"):
    w, hips, feet, floor, spans = animate()
    (GAME / "motions" / f"{kata}_moves.json").write_text(json.dumps({
        "fps": FPS, "ways": w.round(4).reshape(len(w), -1).tolist(), "hips": hips.round(4).tolist(),
        "feet": np.concatenate([feet["L"], feet["R"]], axis=1).round(4).tolist()}, separators=(",", ":")))
    body = build(w * FLIP).astype(np.float32)
    np.savez_compressed(GAME / "motions" / f"{kata}_moves.npz", body=body, feet=np.array([floor["L"], floor["R"]]).T, fps=FPS,
                        steps=list(spans), spans=list(spans.values()), shown=targets(w[[end for _, end in spans.values()]] * FLIP, kata).astype(np.float32))
    print(f"{len(w) / FPS:.1f} s, {spans}")
    return w, hips, feet, floor


if __name__ == "__main__":
    main(*sys.argv[1:])
