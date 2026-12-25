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
from scipy.interpolate import make_interp_spline
from scipy.ndimage import gaussian_filter1d, minimum_filter1d

GAME = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(GAME), str(GAME.parent / "app")]
from sensei_fight.motion import BONES, build, directions  # noqa: E402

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
]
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


def curve(times, values, held, at):
    """Through every key. It rests in the held ones and flows through the others."""
    times, values = np.asarray(times, float), np.asarray(values, float)
    out = np.empty((len(at),) + values.shape[1:])
    stops = [i for i, h in enumerate(held) if h]
    out[at <= times[0]] = values[0]
    rest = np.zeros(values.shape[1:])
    for a, b in zip(stops, stops[1:]):
        t0, t1 = times[a] + (HELD_S if a else 0), times[b]
        knots = np.r_[t0, times[a + 1:b + 1]]
        still = [(1, rest), (2, rest)]
        s = make_interp_spline(knots, values[a:b + 1], k=5, bc_type=(still, still))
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


def key_poses(body):
    """Hips, feet and part directions for every key, all in one room."""
    ways = [unit(directions(body[f - 2:f + 3]).mean(axis=0)) * FLIP for _, _, f, *_ in KEYS]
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


def animate(body):
    keys = key_poses(body)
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
            rest = [(1, np.zeros(3)), (2, np.zeros(3))]
            flight = make_interp_spline(np.r_[t0, times[i + 1:j + 1]], path, k=5, bc_type=(rest, rest))
            now = (at > t0) & (at < times[j])
            feet[s][now] = flight(at[now])
            if j == i + 1:                    # no key in the air: lift it halfway
                part = (at[now] - t0) / (times[j] - t0)
                feet[s][now, 1] += LIFT * 0.6 * (4 * part * (1 - part)) ** 3
            feet[s][now, 1] = np.maximum(feet[s][now, 1], ANKLE)
            feet[s][at >= times[j]] = path[-1]
            floor[s][now] = False
            i = j

    # Turns as angles that never wrap, so the body turns the short way through the front.
    angle = lambda v: np.degrees(np.unwrap(np.radians([bearing(q) for q in v])))
    turn = lambda angles, part: curve(times, angles, held, at + LEAD_S[part])
    hip_line = turn(angle([k["w"][0] for k in keys]), "hips")
    chest_turn = turn(angle([k["w"][1] for k in keys]), "chest")
    look = turn([float(k["look"]) for k in keys], "hips")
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
    hips[:, 1] = gaussian_filter1d(minimum_filter1d(low, 13, mode="nearest"), 4.5, mode="nearest")
    for s, i in (("L", 6), ("R", 8)):
        knee = get(lambda k: k["w"][i] - k["w"][i + 1] + 0.25 * unit(k["w"][10 + (s == "R")] * [1, 0, 1]))
        w[:, i], w[:, i + 1] = leg(hips + joint[s], feet[s], knee)
        toes = turn(angle([k["w"][10 + (s == "R")] for k in keys]), "hips")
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
    w, hips, feet, floor, spans = animate(body)
    (GAME / "motions" / f"{kata}_moves.json").write_text(json.dumps({
        "fps": FPS, "ways": w.round(4).reshape(len(w), -1).tolist(), "hips": hips.round(4).tolist(),
        "feet": np.concatenate([feet["L"], feet["R"]], axis=1).round(4).tolist()}, separators=(",", ":")))
    np.savez_compressed(GAME / "motions" / f"{kata}_moves.npz", body=build(w * FLIP).astype(np.float32),
                        feet=np.array([floor["L"], floor["R"]]).T, fps=FPS,
                        steps=list(spans), spans=list(spans.values()))
    print(f"{len(w) / FPS:.1f} s, {spans}")
    return w, hips, feet, floor


if __name__ == "__main__":
    main(*sys.argv[1:])
