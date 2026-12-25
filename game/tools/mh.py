"""Reads the CC0 MakeHuman base mesh, body shapes and rig."""
import json
from pathlib import Path

import numpy as np

BONES = ["hips", "spine", "chest", "neck", "head",
         "shoulder.L", "upperarm.L", "forearm.L", "wrist.L", "hand.L",
         "shoulder.R", "upperarm.R", "forearm.R", "wrist.R", "hand.R",
         "thigh.L", "shin.L", "foot.L", "thigh.R", "shin.R", "foot.R"]


def our_bone(name):
    """Which of our 21 bones a MakeHuman bone belongs to."""
    base, dot, side = name.partition(".")
    side = dot + side
    for start, bone in (("root", "hips"), ("spine05", "hips"), ("pelvis", "hips"),
                        ("spine04", "spine"), ("spine03", "spine"), ("spine02", "chest"),
                        ("spine01", "chest"), ("breast", "chest"), ("neck", "neck")):
        if base.startswith(start):
            return bone
    for start, bone in (("clavicle", "shoulder"), ("shoulder01", "shoulder"), ("upperarm", "upperarm"),
                        ("lowerarm01", "forearm"), ("lowerarm02", "wrist"), ("wrist", "hand"),
                        ("finger", "hand"), ("metacarpal", "hand"), ("upperleg", "thigh"),
                        ("lowerleg", "shin"), ("foot", "foot"), ("toe", "foot")):
        if base.startswith(start):
            return bone + side
    return "head"


class Human:
    def __init__(self, data, shapes):
        data = Path(data)
        verts, faces, group = [], {}, None
        for line in open(data / "3dobjs/base.obj"):
            p = line.split()
            if not p:
                continue
            if p[0] == "v":
                verts.append([float(x) for x in p[1:4]])
            elif p[0] == "g":
                group = p[1]
            elif p[0] == "f":
                faces.setdefault(group, []).append([int(x.split("/")[0]) - 1 for x in p[1:]])
        self.v = np.array(verts)
        self.faces = {g: np.array([f if len(f) == 4 else f + [f[-1]] for f in fs]) for g, fs in faces.items()}
        for name, amount in shapes.items():
            for line in open(data / "targets" / f"{name}.target"):
                p = line.split()
                if len(p) == 4 and p[0].isdigit():
                    self.v[int(p[0])] += amount * np.array([float(x) for x in p[1:]])
        self.rig = json.load(open(data / "rigs/default.mhskel"))
        self.raw = json.load(open(data / "rigs/default_weights.mhw"))["weights"]

    def joint(self, key):
        return self.v[self.rig["joints"][key]].mean(axis=0)

    def head(self, bone):
        return self.joint(self.rig["bones"][bone]["head"])

    def tail(self, bone):
        return self.joint(self.rig["bones"][bone]["tail"])

    def weights(self):
        """Vertices x 21 bones."""
        w = np.zeros((len(self.v), len(BONES)))
        for name, pairs in self.raw.items():
            a = np.array(pairs)
            w[a[:, 0].astype(int), BONES.index(our_bone(name))] += a[:, 1]
        total = w.sum(axis=1, keepdims=True)
        return np.divide(w, total, out=w, where=total > 0)

    def aim(self, chain, ways):
        """Point a chain of bones in the given directions, first bone first."""
        moved = np.eye(4)
        out = self.v.copy()
        for bone, way in zip(chain, ways):
            at = self.head(bone)
            axis, degrees = between(self.tail(bone) - at, moved[:3, :3].T @ way)
            moved = moved @ rotation_about(at, axis, degrees)
            a = np.array(self.raw[bone])
            i, w = a[:, 0].astype(int), a[:, 1:2]
            there = self.v[i] @ moved[:3, :3].T + moved[:3, 3]
            out[i] += w * (there - self.v[i])
        self.v = out


def between(a, b):
    """The axis and angle that turn direction a into b."""
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    return np.cross(a, b) + 1e-9, np.degrees(np.arccos(np.clip(a @ b, -1, 1)))


def rotation_about(point, axis, degrees):
    a = axis / np.linalg.norm(axis)
    t = np.radians(degrees)
    k = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    r = np.eye(3) + np.sin(t) * k + (1 - np.cos(t)) * k @ k
    m = np.eye(4)
    m[:3, :3], m[:3, 3] = r, point - r @ point
    return m
