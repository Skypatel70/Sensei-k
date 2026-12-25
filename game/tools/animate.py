"""Animate the kata moves from key poses, the way an animator would.

    python tools/animate.py            (from the game folder)

Filtering a camera's guesses can only make them less shaky. Here the teacher's
recording gives a handful of key poses, and everything between them is made:
  - a standing foot has one exact place on the floor, a stepping foot flies an arc;
  - the hips travel on their own curve, and the legs are solved from the hips and
    feet (inverse kinematics);
  - speed and acceleration never jump, and the hips lead, then chest, then arms;
  - the timing is that of a brisk kata, not of the slow lesson.
Writes motions/<kata>_moves.json for Godot and .npz for matching the player.
"""
import json
import sys
from pathlib import Path

import numpy as np

GAME = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(GAME), str(GAME.parent / "app")]
from sensei_fight.motion import BONES, build, directions  # noqa: E402
from sensei_k.biomechanics import turn as turn_body  # noqa: E402

FPS = 60
# The fighter's own measures in metres (godot/fighter.glb). Here x is the
# fighter's right, y is up and -z is the front of the kata, as in Godot.
THIGH, SHIN, ANKLE, HIP_SIDE = 0.4144, 0.4148, 0.0692, 0.1058
FLIP = np.array([-1.0, -1.0, 1.0])          # to and from the tracker's axes
UP = np.array([0.0, 1.0, 0.0])

# Every key: is it held, which picture shows it, seconds since the key before it,
# where the head looks (degrees to the left), and which foot moved to get here:
# "fly" is in the air, "land" is down in the place it has in the next held key.
KEYS = [
    (1, True, 240, 0.0, 0, {}),
    # Left down block: look, cross the arms, step, sweep down.
    (2, False, 289, 0.24, 70, {"L": "fly"}), (2, True, 308, 0.26, 85, {"L": "land"}),
    (2, False, 332, 0.27, 85, {"L": "land"}), (2, False, 362, 0.14, 85, {}), (2, True, 418, 0.24, 85, {}),
    # Right lunge punch: the feet pass, the foot lands, the hips turn, the fist arrives.
    (3, False, 455, 0.28, 85, {"R": "fly"}), (3, False, 472, 0.23, 85, {"R": "land"}),
    (3, False, 499, 0.12, 85, {}), (3, True, 566, 0.22, 85, {}),
    # Turn right all the way round: right down block.
    (4, False, 623, 0.24, 70, {"R": "fly"}), (4, False, 634, 0.20, -30, {"R": "fly"}),
    (4, True, 655, 0.28, -85, {"R": "land"}), (4, False, 686, 0.27, -85, {"R": "land"}),
    (4, False, 716, 0.14, -85, {}), (4, True, 768, 0.24, -85, {}),
    # Right hammer fist: pull in, swing over the head, strike.
    (5, False, 816, 0.26, -85, {"R": "land"}), (5, False, 834, 0.16, -85, {}), (5, False, 848, 0.18, -85, {}),
    (5, False, 865, 0.18, -85, {"R": "fly"}), (5, True, 905, 0.26, -85, {"R": "land"}),
    # Left lunge punch.
    (6, False, 957, 0.28, -85, {"L": "fly"}), (6, False, 984, 0.23, -85, {"L": "land"}),
    (6, False, 993, 0.12, -85, {}), (6, True, 1074, 0.22, -85, {}),
    # Turn left to the front: left down block, then three rising blocks forward.
    (7, False, 1138, 0.28, -20, {"L": "fly"}), (7, False, 1163, 0.22, 0, {"L": "land"}),
    (7, False, 1200, 0.16, 0, {}), (7, True, 1287, 0.24, 0, {}),
    (8, False, 1349, 0.32, 0, {"R": "fly"}), (8, False, 1387, 0.27, 0, {"R": "land"}),
    (8, False, 1436, 0.18, 0, {}), (8, True, 1511, 0.26, 0, {}),
    (9, False, 1557, 0.28, 0, {"L": "fly"}), (9, False, 1602, 0.24, 0, {"L": "land"}),
    (9, False, 1636, 0.17, 0, {}), (9, True, 1693, 0.24, 0, {}),
    (10, False, 1729, 0.28, 0, {"R": "fly"}), (10, False, 1775, 0.24, 0, {"R": "land"}),
    (10, False, 1811, 0.17, 0, {}), (10, True, 1839, 0.24, 0, {}),
    # Three quarters round to the left: left down block, right lunge punch.
    (11, False, 1861, 0.30, 75, {"L": "fly"}), (11, False, 1884, 0.29, 220, {"L": "fly"}),
    (11, False, 1917, 0.28, 270, {"L": "land"}), (11, False, 1940, 0.16, 270, {}), (11, True, 2008, 0.24, 270, {}),
    (12, False, 2052, 0.28, 270, {"R": "fly"}), (12, False, 2083, 0.23, 270, {"R": "land"}),
    (12, False, 2104, 0.12, 270, {}), (12, True, 2176, 0.22, 270, {}),
    # Turn right all the way round: right down block, left lunge punch.
    (13, False, 2206, 0.26, 250, {"R": "fly"}), (13, False, 2222, 0.24, 150, {"R": "fly"}),
    (13, False, 2249, 0.28, 95, {"R": "land"}), (13, False, 2281, 0.17, 90, {}), (13, True, 2346, 0.25, 90, {}),
    (14, False, 2399, 0.28, 90, {"L": "fly"}), (14, False, 2433, 0.23, 90, {"L": "land"}),
    (14, False, 2448, 0.12, 90, {}), (14, True, 2537, 0.22, 90, {}),
    # Turn left to the back: left down block, then three lunge punches.
    (15, False, 2578, 0.28, 150, {"L": "fly"}), (15, False, 2613, 0.22, 180, {"L": "land"}),
    (15, False, 2647, 0.16, 180, {}), (15, True, 2717, 0.24, 180, {}),
    (16, False, 2764, 0.28, 180, {"R": "fly"}), (16, False, 2792, 0.23, 180, {"R": "land"}),
    (16, False, 2811, 0.12, 180, {}), (16, True, 2876, 0.22, 180, {}),
    (17, False, 2910, 0.28, 180, {"L": "fly"}), (17, False, 2946, 0.23, 180, {"L": "land"}),
    (17, False, 2973, 0.12, 180, {}), (17, True, 3018, 0.22, 180, {}),
    (18, False, 3060, 0.28, 180, {"R": "fly"}), (18, False, 3087, 0.23, 180, {"R": "land"}),
    (18, False, 3094, 0.12, 180, {}), (18, True, 3136, 0.22, 180, {}),
    # Three quarters round to the left: four knife-hand blocks in back stance.
    (19, False, 3173, 0.32, 270, {"L": "fly"}), (19, False, 3193, 0.36, 410, {"L": "fly"}),
    (19, False, 3223, 0.34, 450, {"L": "land"}), (19, False, 3248, 0.16, 450, {}), (19, True, 3303, 0.24, 450, {}),
    (20, False, 3372, 0.28, 420, {"R": "fly"}), (20, False, 3397, 0.24, 405, {"R": "land"}),
    (20, False, 3409, 0.14, 405, {}), (20, True, 3472, 0.24, 405, {}),
    (21, False, 3526, 0.26, 330, {"R": "fly"}), (21, False, 3557, 0.22, 275, {"R": "land"}),
    (21, False, 3583, 0.16, 270, {}), (21, True, 3663, 0.24, 270, {}),
    (22, False, 3703, 0.28, 300, {"L": "fly"}), (22, False, 3726, 0.24, 315, {"L": "land"}),
    (22, False, 3734, 0.14, 315, {}), (22, True, 3795, 0.24, 315, {}),
    # Finish: the front foot comes back, the ready stance again.
    (23, False, 3835, 0.34, 345, {"L": "fly"}), (23, False, 3860, 0.34, 360, {"L": "land"}), (23, True, 3925, 0.40, 360, {}),
]
# The video cuts from camera to camera. Its first picture, and the seconds of the cuts:
FIRST, CUTS_S = 330, (53.6, 72.53, 96.9, 116.4)
# An arm behind the body is only guessed. The same arm shows well in another move,
# or the other arm does in the mirrored one: (step, arm): (step, arm to take).
OTHER_VIEW = {(3, "L"): (17, "R"), (6, "R"): (17, "R"), (7, "R"): (2, "R"), (9, "L"): (8, "R"), (9, "R"): (8, "L"),
              (10, "R"): (8, "R"), (10, "L"): (8, "L"), (12, "L"): (17, "R"), (14, "R"): (17, "R"), (16, "L"): (17, "R"),
              (18, "L"): (17, "R"), (20, "L"): (21, "L"), (22, "R"): (19, "R")}
FLUNG = {2222: "R", 3193: "R"}  # in a spin an arm can be flung out; the animation goes straight on to the next pose
GUESSED = 0.4                  # an arm seen less than this in a key between two poses is not used
HELD_S = 0.12                  # shortest stop in a held key
LEAD_S = {"hips": 0.035, "chest": 0.015, "arms": -0.015}
REACH = 0.985                  # a leg this straight looks straight; the last bit snaps the knee
LIFT = 0.055                   # a karate step skims the floor


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def bearing(v):
    """Degrees to the left of the front."""
    return np.degrees(np.arctan2(-v[..., 0], -v[..., 2]))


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


def soft_floor(x, reach, sigma):
    """Never above the lowest value within `reach` pictures, and smooth."""
    near = np.lib.stride_tricks.sliding_window_view(np.pad(x, reach, mode="edge"), 2 * reach + 1).min(axis=1)
    wide = int(4 * sigma + 0.5)
    bell = np.exp(-0.5 * (np.arange(-wide, wide + 1) / sigma) ** 2)
    return np.convolve(np.pad(near, wide, mode="edge"), bell / bell.sum(), mode="valid")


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


def one_room(body, plan):
    """Turn every picture so that the front of the kata is ahead, whichever camera took it."""
    body = body.copy()
    held = [(round(s["keyframe_ms"] * plan["fps"] / 1000) - FIRST, s["camera_degrees"]) for s in plan["steps"]]
    cuts = [0] + [round(c * plan["fps"]) - FIRST for c in CUTS_S] + [len(body)]
    for a, b in zip(cuts, cuts[1:]):
        degrees = next(d for f, d in held if a <= f < b)
        for pose in body[a:b]:
            pose[:, :3] = turn_body(pose[:, :3], -degrees)
    return body


def fill_arms(ways, seen):
    """Put the arms the camera could not see where another picture shows them."""
    arms = {"L": (2, 3), "R": (4, 5)}
    chest = [axes(w[1], w[12]) for w in ways]
    local = {s: np.array([(c @ w[list(i)].T).T for c, w in zip(chest, ways)]) for s, i in arms.items()}
    held = {step: i for i, (step, stays, *_) in enumerate(KEYS) if stays}
    good = {s: [(seen[i][s] >= GUESSED or KEYS[i][0] < 6) and FLUNG.get(KEYS[i][2]) != s for i in range(len(KEYS))] for s in arms}
    source = {s: v.copy() for s, v in local.items()}
    for (step, s), (other, t) in OTHER_VIEW.items():
        local[s][held[step]] = source[t][held[other]] * ([1, 1, 1] if s == t else [-1, 1, 1])
        good[s][held[step]] = True
    for s, parts in arms.items():
        sure = np.flatnonzero(good[s])
        for i, (w, c) in enumerate(zip(ways, chest)):
            if not good[s][i]:
                a, b = sure[sure < i].max(), sure[sure > i].min()
                part = sum(k[3] for k in KEYS[a + 1:i + 1]) / sum(k[3] for k in KEYS[a + 1:b + 1])
                local[s][i] = unit(local[s][a] * (1 - part) + local[s][b] * part)
            w[list(parts)] = local[s][i] @ c


def shown_poses(points, plan):
    """What a camera sees of every held pose, for the rules: the teacher as tracked,
    front ahead, with the arms that were hidden taken from the other views."""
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


def key_poses(body, seen):
    """Hips, feet and part directions for every key, all in one room.
    seen: how well the camera saw every point in every picture."""
    ways = [unit(directions(body[f - 2:f + 3]).mean(axis=0)) * FLIP for _, _, f, *_ in KEYS]
    fill_arms(ways, [{s: seen[f - 2:f + 3][:, joints].mean(axis=0).min() for s, joints in (("L", [13, 15]), ("R", [14, 16]))}
                     for _, _, f, *_ in KEYS])
    keys, spots = [], {}
    for (step, held, _, _, look, moves), w in zip(KEYS, ways):
        right = unit(-w[0] * [1, 0, 1])
        reach = {s: side * HIP_SIDE * right + THIGH * w[t] + SHIN * w[t + 1] for s, side, t in (("L", -1, 6), ("R", 1, 8))}
        keys.append(dict(step=step, held=held, w=w, right=right, reach=reach, moves=moves, look=look))
    flat = np.array([1.0, 0, 1.0])
    for i, k in enumerate(keys):
        if not spots:
            spots = {s: k["reach"][s] * flat for s in "LR"}
        for s, how in k["moves"].items():
            other = "R" if s == "L" else "L"
            shown = k if how == "fly" else next(q for q in keys[i:] if q["held"])
            spots[s] = spots[other] + (shown["reach"][s] - shown["reach"][other]) * flat
        on_floor = [s for s in "LR" if k["moves"].get(s) != "fly"]
        k["feet"] = {s: spots[s] + UP * (ANKLE + (LIFT if s not in on_floor else 0)) for s in "LR"}
        k["hips"] = np.mean([spots[s] - k["reach"][s] * flat for s in on_floor], axis=0)
        k["hips"][1] = ANKLE - np.mean([k["reach"][s][1] for s in on_floor])
    # The hips stay level in kata: flown-through keys follow the held ones around them.
    stops = [i for i, k in enumerate(keys) if k["held"]]
    for i, k in enumerate(keys):
        if not k["held"]:
            a, b = max(j for j in stops if j < i), min(j for j in stops if j > i)
            level = np.interp(i, [a, b], [keys[a]["hips"][1], keys[b]["hips"][1]])
            k["hips"][1] = level + 0.3 * (k["hips"][1] - level)
            # The weight goes with the step, or the leg would reach its full
            # length before the body arrives, and the knee would snap.
            middle = (k["feet"]["L"] + k["feet"]["R"]) / 2 * flat + UP * k["hips"][1]
            joint = {s: side * HIP_SIDE * k["right"] for s, side in (("L", -1), ("R", 1))}
            for _ in range(20):
                if max(np.linalg.norm(k["feet"][s] - k["hips"] - joint[s]) for s in "LR") < 0.90 * (THIGH + SHIN):
                    break
                k["hips"] += 0.1 * (middle - k["hips"])
    return keys


def animate(body, seen):
    keys = key_poses(body, seen)
    times = np.cumsum([k[3] + (HELD_S if i and KEYS[i - 1][1] and i > 1 else 0) for i, k in enumerate(KEYS)])
    held = [k["held"] for k in keys]
    at = np.arange(0, times[-1] + HELD_S + 0.5 / FPS, 1 / FPS)
    get = lambda f, part=None: curve(times, [f(k) for k in keys], held, at + (LEAD_S[part] if part else 0))

    # Feet: exactly still on the floor, one smooth arc from place to place.
    feet, floor = {}, {}
    for s in "LR":
        feet[s] = np.repeat(keys[0]["feet"][s][None], len(at), axis=0)
        floor[s] = np.ones(len(at), bool)
        i = 0
        while i < len(keys) - 1:
            if s not in keys[i + 1]["moves"]:
                i += 1
                continue
            j = i + 1
            while keys[j]["moves"].get(s) == "fly":
                j += 1
            t0 = times[i] + (HELD_S if held[i] and i else 0)
            path = np.array([k["feet"][s] for k in keys[i:j + 1]])
            flight = spline(np.r_[t0, times[i + 1:j + 1]], path)
            now = (at > t0) & (at < times[j])
            feet[s][now] = flight(at[now])
            if j == i + 1:                    # no key in the air: lift it halfway
                part = (at[now] - t0) / (times[j] - t0)
                feet[s][now, 1] += LIFT * 0.6 * (4 * part * (1 - part)) ** 3
            feet[s][now, 1] = np.maximum(feet[s][now, 1], ANKLE)
            feet[s][at >= times[j]] = path[-1]
            floor[s][now] = False
            i = j

    # Turns as angles that never wrap. The hips go the way the head looks, and the
    # chest and feet go with the hips, or half a turn could twist the body in two.
    near = lambda to, v: to + (np.array([bearing(q) for q in v]) - to + 180) % 360 - 180
    looks = np.array([float(k["look"]) for k in keys])
    hip_lines = near(looks + 90, [k["w"][0] for k in keys])
    turn = lambda angles, part: curve(times, angles, held, at + LEAD_S[part])
    hip_line = turn(hip_lines, "hips")
    chest_turn = turn(near(hip_lines, [k["w"][1] for k in keys]), "chest")
    look = turn(looks, "hips")
    tilt = lambda i, part: get(lambda k: k["w"][i][1:2], part)
    spine = unit(get(lambda k: k["w"][12], "chest"))
    w = np.zeros((len(at), 14, 3))
    w[:, 0] = unit(toward(hip_line) + 0.5 * tilt(0, "hips") * UP)
    w[:, 1] = unit(toward(chest_turn) + tilt(1, "chest") * UP)
    w[:, 12], w[:, 13] = spine, toward(look)

    # Arms belong to the chest: their curves are drawn in its space.
    chest = axes(w[:, 1], spine)
    for i in range(2, 6):
        local = lambda k: axes(k["w"][1], k["w"][12]) @ k["w"][i]
        w[:, i] = np.einsum("nij,ni->nj", chest, unit(get(local, "arms")))

    # Hips on their own curve, as low as the legs need, and never in jumps.
    hips = get(lambda k: k["hips"], "hips")
    right = unit(-w[:, 0] * [1, 0, 1])
    joint = {s: side * HIP_SIDE * right for s, side in (("L", -1), ("R", 1))}
    long = (THIGH + SHIN) * REACH
    limit = np.full(len(at), 9.0)
    for s in "LR":
        gap = (feet[s] - hips - joint[s]) * [1, 0, 1]
        limit = np.minimum(limit, feet[s][:, 1] + np.sqrt(np.maximum(long ** 2 - (gap ** 2).sum(1), 0.01)))
    low = np.minimum(hips[:, 1], limit)
    hips[:, 1] = soft_floor(low, 6, 4.5)
    # Knees belong to the hips: in a wide turn a knee must go round with them.
    level = axes(unit(w[:, 0] * [1, 0, 1]), np.tile(UP, (len(at), 1)))
    for s, i in (("L", 6), ("R", 8)):
        local = lambda k: axes(unit(k["w"][0] * [1, 0, 1]), UP) @ (
            k["w"][i] - k["w"][i + 1] + 0.25 * unit(k["w"][10 + (s == "R")] * [1, 0, 1]))
        knee = np.einsum("nij,ni->nj", level, get(local))
        w[:, i], w[:, i + 1] = leg(hips + joint[s], feet[s], knee)
        toes = turn(near(hip_lines - 90, [k["w"][10 + (s == "R")] for k in keys]), "hips")
        w[:, 10 + (s == "R")] = toward(toes)

    spans, last = {}, 0
    for step in sorted({k["step"] for k in keys}):
        end = max(i for i, k in enumerate(keys) if k["step"] == step)
        stop = round((times[end] + HELD_S / 2) * FPS) if step > 1 else 0
        spans[step] = (last, stop)
        last = stop
    return w, hips, feet, floor, spans


def main(kata="heian_shodan"):
    body = np.load(GAME / "motions" / f"{kata}.npz")["body"].astype(float)
    folder = GAME.parent / "app" / "katas" / kata
    plan = json.loads((folder / f"{kata}.blueprint.json").read_text(encoding="utf-8"))
    world = np.load(folder / f"{kata}.landmarks.npz")["world"].astype(float)
    w, hips, feet, floor, spans = animate(one_room(body, plan), np.nan_to_num(world[:, :, 3]))
    (GAME / "motions" / f"{kata}_moves.json").write_text(json.dumps({
        "fps": FPS, "ways": w.round(4).reshape(len(w), -1).tolist(), "hips": hips.round(4).tolist(),
        "feet": np.concatenate([feet["L"], feet["R"]], axis=1).round(4).tolist()}, separators=(",", ":")))
    np.savez_compressed(GAME / "motions" / f"{kata}_moves.npz", body=build(w * FLIP).astype(np.float32),
                        feet=np.array([floor["L"], floor["R"]]).T, fps=FPS,
                        steps=list(spans), spans=list(spans.values()), shown=shown_poses(world, plan).astype(np.float32))
    print(f"{len(w) / FPS:.1f} s, {spans}")
    return w, hips, feet, floor


if __name__ == "__main__":
    main(*sys.argv[1:])
