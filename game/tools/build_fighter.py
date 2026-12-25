"""Makes godot/fighter.glb: a karateka with a gi, belt, hair, mask and headband.

python build_fighter.py path/to/makehuman/makehuman/data

Only needed to change the model. The body comes from MakeHuman's CC0 base
mesh. The clothes are cut from its CC0 "tights" helper or made here.
Lengths are in decimetres until the end; y is up, z is forward, x is the
body's own left.
"""
import json
import struct
import sys
from pathlib import Path

import numpy as np
from scipy.spatial import ConvexHull, cKDTree

from mh import BONES, Human

SHAPES = {"macrodetails/asian-male-young": .5, "macrodetails/caucasian-male-young": .5,
          "macrodetails/universal-male-young-averagemuscle-averageweight": .5,
          "macrodetails/universal-male-young-maxmuscle-averageweight": .5}
BELT_Y, BELT_HIGH = 1.15, 0.42
NECK_Y = 5.95


def normals(v, tris):
    n = np.zeros_like(v)
    f = np.cross(v[tris[:, 1]] - v[tris[:, 0]], v[tris[:, 2]] - v[tris[:, 0]])
    for k in range(3):
        np.add.at(n, tris[:, k], f)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)


def split(quads):
    t = np.concatenate([quads[:, :3], quads[:, [0, 2, 3]]])
    return t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]


class Part:
    def __init__(self, v, tris, w, color=None):
        used, inverse = np.unique(tris, return_inverse=True)
        self.v, self.w = v[used], w[used]
        self.tris = inverse.reshape(-1, 3)
        self.color = np.ones((len(used), 3)) if color is None else color[used]

    def smooth(self, times, keep_edges=True):
        edges = np.concatenate([self.tris[:, [0, 1]], self.tris[:, [1, 2]], self.tris[:, [2, 0]]])
        both, count = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)
        rim = np.zeros(len(self.v), bool)
        rim[both[count == 1].ravel()] = True
        for _ in range(times):
            total, number = np.zeros_like(self.v), np.zeros(len(self.v))
            for a, b in ((0, 1), (1, 0)):
                np.add.at(total, both[:, a], self.v[both[:, b]])
                np.add.at(number, both[:, a], 1)
            new = self.v + 0.5 * (total / number[:, None] - self.v)
            if keep_edges:
                new[rim] = self.v[rim]
            self.v = new
        return self


def join(parts):
    start, tris = 0, []
    for p in parts:
        tris.append(p.tris + start)
        start += len(p.v)
    out = Part.__new__(Part)
    out.v = np.concatenate([p.v for p in parts])
    out.w = np.concatenate([p.w for p in parts])
    out.color = np.concatenate([p.color for p in parts])
    out.tris = np.concatenate(tris)
    return out


def ring(points, y, reach, grow, count=56):
    """An even loop around a body part at one height."""
    near = points[np.abs(points[:, 1] - y) < reach][:, [0, 2]]
    hull = near[ConvexHull(near).vertices]
    middle = hull.mean(axis=0)
    angle = np.arange(count) * 2 * np.pi / count
    ways = np.stack([np.sin(angle), np.cos(angle)], axis=1)   # starts at the front
    # Where a ray from the middle leaves the hull.
    out = np.full(count, np.inf)
    for a, b in zip(hull, np.roll(hull, -1, axis=0)):
        n = np.array([b[1] - a[1], a[0] - b[0]])
        n = n / max(np.linalg.norm(n), 1e-9)
        if n @ (a - middle) < 0:
            n = -n
        along = ways @ n
        out = np.where(along > 1e-6, np.minimum(out, (n @ (a - middle)) / np.maximum(along, 1e-6)), out)
    for _ in range(3):
        out = (np.roll(out, 1) + 2 * out + np.roll(out, -1)) / 4
    xz = middle + ways * (out + grow)[:, None]
    return np.stack([xz[:, 0], np.full(count, y), xz[:, 1]], axis=1)


def tube(rings, w, closed=True):
    """Stack loops into a surface; w is a function of the vertices."""
    n, v = len(rings[0]), np.concatenate(rings)
    quads = []
    for r in range(len(rings) - 1):
        for i in range(n if closed else n - 1):
            j = (i + 1) % n
            quads.append([r * n + i, r * n + j, (r + 1) * n + j, (r + 1) * n + i])
    return Part(v, split(np.array(quads)[:, ::-1]), w(v))


def fist(human, s):
    """Close a hand, with the thumb across the fingers."""
    at = lambda bone: human.head(f"{bone}.{s}")
    unit = lambda x: x / np.linalg.norm(x)
    along = unit(at("finger3-1") - at("wrist"))
    thumb_side = at("finger2-1") - at("finger5-1")
    thumb_side = unit(thumb_side - thumb_side @ along * along)
    palm = np.cross(along, thumb_side) * (1 if s == "L" else -1)
    for n in (2, 3, 4, 5):
        human.aim([f"finger{n}-{k}.{s}" for k in (1, 2, 3)],
                  [along * .15 + palm, -along + palm * .1, -along * .35 - palm])
    human.aim([f"finger1-{k}.{s}" for k in (1, 2, 3)],
              [along * .9 + palm * .75 + thumb_side * .25, along * .45 + palm * .55 - thumb_side * .75,
               -thumb_side - along * .15 + palm * .05])


def main():
    human = Human(sys.argv[1], SHAPES)
    for s in "LR":
        fist(human, s)
    weights, v = human.weights(), human.v
    main_bone = np.array(BONES)[weights.argmax(axis=1)]
    base = np.array([b.partition(".")[0] for b in main_bone])

    # How far along the lower arm and lower leg each vertex is.
    along_arm, along_leg = np.zeros(len(v)), np.zeros(len(v))
    for s, side in (("L", v[:, 0] > 0), ("R", v[:, 0] <= 0)):
        for out, a, b in ((along_arm, "lowerarm01", "wrist"), (along_leg, "lowerleg01", "foot")):
            p, q = human.head(f"{a}.{s}"), human.head(f"{b}.{s}")
            t = (v - p) @ (q - p) / ((q - p) @ (q - p))
            out[side] = t[side]
    arm = np.isin(base, ["upperarm", "forearm", "wrist"])
    leg = np.isin(base, ["thigh", "shin"])
    torso = np.isin(base, ["hips", "spine", "chest", "shoulder", "neck"])

    body, tights = human.faces["body"], human.faces["helper-tights"]
    every = lambda mask, faces: faces[mask[faces].all(axis=1)]
    some = lambda mask, faces: faces[mask[faces].any(axis=1)]

    # Skin that shows: head, neck, chest opening, lower arms, feet.
    face_z = v[:, 2]
    chest = torso & (v[:, 1] > 3.2) & (np.abs(v[:, 0]) < 1.0) & (face_z > 0.1)
    shows = ((v[:, 1] > NECK_Y - 0.45) & (np.hypot(v[:, 0], v[:, 2] + 0.05) < 0.74) & ~arm) | chest | np.isin(base, ["hand", "head"]) \
        | (np.isin(base, ["forearm", "wrist"]) & (along_arm > 0.35)) | (base == "foot") | ((base == "shin") & (along_leg > 0.7))
    skin_color = np.tile([0.82, 0.655, 0.545], (len(v), 1))
    eye = human.v[np.unique(human.faces["helper-l-eye"])]
    eye_at, eye_r = eye.mean(axis=0), np.ptp(eye[:, 0]) / 2
    brow_l = np.array([[-0.15, 0.185], [0.02, 0.24], [0.21, 0.18]]) + eye_at[:2]
    p = np.stack([np.abs(v[:, 0]), v[:, 1]], axis=1)
    d = np.full(len(v), 9.0)
    for a, b in zip(brow_l, brow_l[1:]):
        t = np.clip((p - a) @ (b - a) / ((b - a) @ (b - a)), 0, 1)[:, None]
        d = np.minimum(d, np.linalg.norm(p - a - t * (b - a), axis=1))
    dark = np.clip(1.3 - d / 0.035, 0, 1) * (base == "head") * (face_z > 0.8)
    skin_color = skin_color * (1 - 0.85 * dark[:, None])
    # Skin that only just reaches under the jacket is sunk, or it comes through when the shoulders move.
    edge = np.interp(v[:, 1], [3.5, 5.0, NECK_Y], [0.0, 0.50, 0.78]) - 0.22
    under = np.where(face_z > 0, np.abs(v[:, 0]) - edge, np.hypot(v[:, 0], v[:, 2] + 0.05) - 0.45)
    sink = 0.20 * np.clip(under / 0.2, 0, 1) * np.clip((NECK_Y + 0.25 - v[:, 1]) / 0.25, 0, 1) * torso
    skin = Part(v - normals(v, split(body)) * sink[:, None], split(some(shows, body)), weights, skin_color)

    # Jacket and trousers: the tights, pushed out and smoothed.
    # A clean hem: whatever reaches past it is pulled back to it.
    whole, cloth_v = v, v.copy()
    n = normals(v, split(tights))
    for limb, along, hem, a, b in ((arm, along_arm, 0.55, "lowerarm01", "wrist"), (leg, along_leg, 0.90, "lowerleg01", "foot")):
        for s, side in (("L", v[:, 0] > 0), ("R", v[:, 0] <= 0)):
            past = limb & side & (along > hem)
            cloth_v[past] -= (along[past] - hem)[:, None] * (human.head(f"{b}.{s}") - human.head(f"{a}.{s}"))
    v = cloth_v
    jacket_mask = (torso & (v[:, 1] > 0.75)) | (arm & (along_arm < 0.55))
    flare = np.where(arm, 0.17 + 0.33 * np.clip((along_arm + 0.6) / 1.2, 0, 1), 0.17)
    push = v + n * flare[:, None]
    opening = np.interp(v[:, 1], [3.5, 5.0, NECK_Y], [0.0, 0.50, 0.78])
    hole = (v[:, 1] > 3.5) & (np.abs(v[:, 0]) < opening) & (face_z > 0) & torso
    quads = every(jacket_mask | (arm & (along_arm < 0.9)), some(jacket_mask, tights))
    # Behind the neck it goes up under the collar, or a gap shows there.
    high = NECK_Y + np.where(face_z < 0, 0.25, 0.05)
    quads = quads[(v[quads][:, :, 1] < high[quads]).all(axis=1)]
    quads = quads[~hole[quads].any(axis=1)]
    jacket = Part(push, split(quads), weights).smooth(4)

    legs_mask = (leg & (along_leg < 0.90)) | ((base == "hips") & (v[:, 1] < 1.2))
    push = v + n * np.where(leg, 0.2 + 0.42 * np.clip((along_leg + 0.7) / 1.6, 0, 1), 0.12)[:, None]
    trousers = Part(push, split(every(legs_mask | (leg & (along_leg < 1.2)), some(legs_mask, tights))), weights).smooth(4)
    v = whole

    cloth = cKDTree(jacket.v)
    like_jacket = lambda at: jacket.w[cloth.query(at)[1]]
    hips, left, right = (BONES.index(b) for b in ("hips", "thigh.L", "thigh.R"))

    def like_skirt(at):
        w = np.zeros((len(at), len(BONES)))
        low = np.clip((BELT_Y - at[:, 1]) / 2.6, 0, 1) ** 0.8 * 0.8
        side = 1 / (1 + np.exp(-3.2 * at[:, 0]))
        w[:, left], w[:, right], w[:, hips] = low * side, low * (1 - side), 1 - low
        return w

    # The jacket below the belt.
    both = np.concatenate([trousers.v, jacket.v])
    heights = np.linspace(BELT_Y + 0.15, -1.25, 9)
    skirt = tube([ring(both, y, 0.35, 0.05 + 0.2 * k / 8) for k, y in enumerate(heights)], like_skirt)

    # Collar: from behind the neck, down the edge of the opening, to the belt.
    def on_front(x, y):
        near = np.argsort(np.hypot(jacket.v[:, 0] - x, jacket.v[:, 1] - y) + 9 * (jacket.v[:, 2] < 0))[:6]
        far = np.hypot(jacket.v[near, 0] - x, jacket.v[near, 1] - y) + 0.05
        return np.average(jacket.v[near, 2], weights=1 / far)

    def collar(side, bottom):
        path = [np.array([0.0, NECK_Y + 0.28, -0.72]), np.array([side * 0.42, NECK_Y + 0.27, -0.6]),
                np.array([side * 0.74, NECK_Y + 0.20, -0.18])]
        for y, x in ((5.72, .77), (5.35, .64), (4.9, .48), (4.4, .32), (3.9, .15), (3.5, 0.0)):
            path.append(np.array([side * x, y, on_front(side * x, y)]))
        if bottom:
            for y, x in ((2.9, -.17), (2.2, -.36), (1.5, -.52)):
                path.append(np.array([side * x, y, on_front(side * x, y)]))
        path = np.array(path)
        fine = np.linspace(0, len(path) - 1, 40)
        path = np.stack([np.interp(fine, np.arange(len(path)), path[:, k]) for k in range(3)], axis=1)
        for _ in range(4):
            path[1:-1] = (path[:-2] + 2 * path[1:-1] + path[2:]) / 4
        ahead = np.gradient(path, axis=0)
        out = np.stack([path[:, 0], np.zeros(len(path)), path[:, 2] + 0.1], axis=1)
        out /= np.linalg.norm(out, axis=1, keepdims=True)
        wide = np.cross(ahead, out)
        wide /= np.linalg.norm(wide, axis=1, keepdims=True)
        lift = 0.10 if bottom else 0.06
        # A flat band with thickness: four corners, closed into a tube.
        corners = [path + wide * a + out * b for a, b in
                   ((-.21, 0), (-.21, lift + .05), (.21, lift + .05), (.21, 0))]
        rows = [np.array([c[i] for c in corners]) for i in range(len(path))]
        return tube(rows, like_jacket)

    gi_top = join([jacket, skirt, collar(1, True), collar(-1, False)])

    # Belt, knot and ends.
    around = np.concatenate([both, skirt.v])
    rows = []
    for y, grow in ((-.5, .0), (-.5, .07), (-.2, .1), (.2, .1), (.5, .07), (.5, .0)):
        loop = ring(around, BELT_Y, 0.3, grow)
        loop[:, 1] = BELT_Y + y * BELT_HIGH
        rows.append(loop)
    belt = [tube(rows[::-1], like_skirt)]
    front = rows[2][0]

    def strap(points, wide, thick, w):
        points = np.array(points, float)
        ahead = np.gradient(points, axis=0)
        ahead /= np.linalg.norm(ahead, axis=1, keepdims=True)
        side = np.cross(ahead, [0, 0, 1.0])
        side /= np.linalg.norm(side, axis=1, keepdims=True)
        out = np.cross(side, ahead)
        rows = [np.array([p + s * a + o * b for a, b in ((-wide, -thick), (-wide, thick), (wide, thick), (wide, -thick))])
                for p, s, o in zip(points, side, out)]
        rows = [np.tile(rows[0].mean(axis=0), (4, 1))] + rows + [np.tile(rows[-1].mean(axis=0), (4, 1))]
        return tube(rows, w)

    belt.append(strap([front + [-.27, -.10, .06], front + [-.1, -.02, .15], front + [.1, .04, .15], front + [.27, .12, .06]],
                      .2, .06, like_skirt))
    for s in (-1, 1):
        belt.append(strap([front + [s * .08, -.02, .12], front + [s * .30, -.35, .16], front + [s * .48, -1.0, .15],
                           front + [s * .62, -1.75, .10], front + [s * .70, -2.3, .06]], .19, .035, like_skirt))

    # Hair, mask and headband lie on the head.
    head_v = np.isin(base, ["head", "neck"])
    n = normals(v, split(body))
    ear = human.head("head")
    y, z = v[:, 1] - eye_at[1], v[:, 2] - eye_at[2]          # from the eyes
    line = np.interp(z, [-2.2, -1.35, -1.15, -0.75, -0.45, 0.1], [-0.95, -0.75, 0.05, 0.10, 0.45, 0.72])
    scalp = head_v & (y > line)
    grow = np.clip((y - line) / 0.35, 0, 1)
    # As with the mask below: a clean edge, not teeth.
    cut = v + n * (0.015 + 0.13 * grow)[:, None]
    cut[:, 1] = np.maximum(cut[:, 1], eye_at[1] + line)
    hair = Part(cut, split(every(head_v & (y > line - 0.3), some(scalp, body))), weights).smooth(2)
    top = np.interp(z, [-1.3, -0.3, 0.35], [0.02, -0.17, -0.22])
    low_face = head_v & (y < top) & (v[:, 1] > 6.05)
    inside = np.linalg.norm((v - [0, eye_at[1] - .7, eye_at[2] - .6]) * [1, 1, 1], axis=1) < 0.42  # mouth cavity
    # Faces that cross the edge are kept and pulled back to it, so that it is a clean line and not teeth.
    cut = v + n * 0.075
    cut[:, 1] = np.clip(cut[:, 1], 6.05, eye_at[1] + top)
    near = head_v & ~inside & (y < top + 0.3) & (v[:, 1] > 5.75)
    mask = Part(cut, split(every(near, some(low_face & ~inside, body))), weights).smooth(3)
    skull = v[np.unique(body)]
    skull = skull[(skull[:, 1] > ear[1]) & (np.abs(skull[:, 0]) < 0.86)]
    at = eye_at[1] + 0.52
    only_head = lambda p: np.eye(len(BONES))[np.full(len(p), BONES.index("head"))]
    rows = []
    for dy, grow in ((-.16, .02), (-.15, .15), (.15, .15), (.16, .02)):
        loop = ring(skull, at + dy * 0.6, 0.12, grow)
        loop[:, 1] = at + dy - 0.18 * (loop[:, 2] < 0) * np.clip(-loop[:, 2], 0, 1)
        rows.append(loop)
    back = rows[1][len(rows[1]) // 2]
    headband = [tube(rows[::-1], only_head)] + [
        strap([back + [0, 0, 0], back + [s * .2, -.25, -.14], back + [s * .32, -.9, -.2], back + [s * .42, -1.5, -.16]],
              .11, .015, only_head) for s in (-1, 1)]

    eyes = []
    for s in (1, -1):
        a, b = np.meshgrid(np.linspace(0, np.pi * 0.7, 18), np.arange(20) * 2 * np.pi / 20, indexing="ij")
        ball = np.stack([np.sin(a) * np.cos(b), np.sin(a) * np.sin(b), np.cos(a)], axis=-1).reshape(18, 20, 3)
        part = tube(list(ball * eye_r + eye_at * [s, 1, 1]), only_head)
        off = np.degrees(np.arccos(np.clip((part.v - eye_at * [s, 1, 1])[:, 2] / eye_r, -1, 1)))
        part.color = np.where(off[:, None] < 11, [.02, .02, .02], np.where(off[:, None] < 27, [.22, .11, .05], [.9, .9, .88]))
        eyes.append(part)

    surfaces = {"skin": skin, "gi": gi_top, "trousers": trousers, "belt": join(belt), "hair": hair,
                "mask": mask, "headband": join(headband), "eyes": join(eyes)}
    heads = {"hips": "root", "spine": "spine04", "chest": "spine02", "neck": "neck01", "head": "head"}
    for s in "LR":
        heads |= {f"shoulder.{s}": f"clavicle.{s}", f"upperarm.{s}": f"upperarm01.{s}", f"forearm.{s}": f"lowerarm01.{s}",
                  f"wrist.{s}": f"lowerarm02.{s}", f"hand.{s}": f"wrist.{s}", f"thigh.{s}": f"upperleg01.{s}",
                  f"shin.{s}": f"lowerleg01.{s}", f"foot.{s}": f"foot.{s}"}
    joints = np.array([human.head(heads[b]) for b in BONES])
    joints[0] = (joints[BONES.index("thigh.L")] + joints[BONES.index("thigh.R")]) / 2
    floor = v[np.unique(body)][:, 1].min()
    out = Path(__file__).resolve().parents[1] / "godot" / "fighter.glb"
    write_glb(out, surfaces, joints, floor)
    print(out, {k: len(p.tris) for k, p in surfaces.items()}, "height", (v[:13380, 1].max() - floor) / 10)
    return surfaces, joints


PARENT = {"hips": None, "spine": "hips", "chest": "spine", "neck": "chest", "head": "neck"}
for _s in "LR":
    PARENT |= {f"shoulder.{_s}": "chest", f"upperarm.{_s}": f"shoulder.{_s}", f"forearm.{_s}": f"upperarm.{_s}",
               f"wrist.{_s}": f"forearm.{_s}", f"hand.{_s}": f"wrist.{_s}", f"thigh.{_s}": "hips",
               f"shin.{_s}": f"thigh.{_s}", f"foot.{_s}": f"shin.{_s}"}


def write_glb(path, surfaces, joints, floor):
    """Metres, floor at 0, facing -z as Godot does."""
    place = lambda p: (p - [0, floor, 0]) * [-0.1, 0.1, -0.1]
    blob, views, accessors, primitives, materials = bytearray(), [], [], [], []

    def add(a, kind, target=None, bounds=False):
        code = {"f": 5126, "u4": 5125, "u1": 5121}[a.dtype.str[1:] if a.dtype.kind == "u" else "f"]
        while len(blob) % 4:
            blob.append(0)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": a.nbytes} | ({"target": target} if target else {}))
        blob.extend(a.tobytes())
        acc = {"bufferView": len(views) - 1, "componentType": code, "count": len(a), "type": kind}
        if bounds:
            acc |= {"min": a.min(axis=0).tolist(), "max": a.max(axis=0).tolist()}
        accessors.append(acc)
        return len(accessors) - 1

    for name, p in surfaces.items():
        at = place(p.v).astype("<f4")
        top = np.argsort(-p.w, axis=1)[:, :4]
        w = np.take_along_axis(p.w, top, axis=1)
        w = (w / w.sum(axis=1, keepdims=True)).astype("<f4")
        top = np.where(w > 0, top, 0).astype("<u1")
        linear = np.clip(p.color, 0, 1) ** 2.2
        primitives.append({"attributes": {
            "POSITION": add(at, "VEC3", 34962, True),
            "NORMAL": add(normals(at.astype(float), p.tris).astype("<f4"), "VEC3", 34962),
            "COLOR_0": add(linear.astype("<f4"), "VEC3", 34962),
            "JOINTS_0": add(top, "VEC4", 34962), "WEIGHTS_0": add(w, "VEC4", 34962)},
            "indices": add(p.tris.astype("<u4").ravel(), "SCALAR", 34963), "material": len(materials)})
        materials.append({"name": name, "doubleSided": True})
    where = place(joints)
    nodes = []
    for i, b in enumerate(BONES):
        up = PARENT[b]
        at = where[i] - (where[BONES.index(up)] if up else 0)
        node = {"name": b.replace(".", "_"), "translation": at.tolist()}
        kids = [k for k, c in enumerate(BONES) if PARENT[c] == b]
        nodes.append(node | ({"children": kids} if kids else {}))
    inverse = np.tile(np.eye(4), (len(BONES), 1, 1))
    inverse[:, 3, :3] = -where                      # stored by column
    nodes.append({"name": "Fighter", "mesh": 0, "skin": 0})
    doc = {"asset": {"version": "2.0", "generator": "Sensei-K build_fighter.py"}, "scene": 0,
           "scenes": [{"nodes": [0, len(nodes) - 1]}], "nodes": nodes,
           "meshes": [{"name": "Fighter", "primitives": primitives}], "materials": materials,
           "skins": [{"joints": list(range(len(BONES))), "skeleton": 0,
                      "inverseBindMatrices": add(inverse.astype("<f4"), "MAT4")}],
           "bufferViews": views, "accessors": accessors}
    while len(blob) % 4:
        blob.append(0)
    doc["buffers"] = [{"byteLength": len(blob)}]
    text = json.dumps(doc).encode()
    text += b" " * (-len(text) % 4)
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(blob)) + struct.pack("<I4s", len(text), b"JSON")
                     + text + struct.pack("<I4s", len(blob), b"BIN\0") + bytes(blob))


if __name__ == "__main__":
    main()
