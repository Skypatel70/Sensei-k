"""Turns recordings of real people into motion for the enemy.

    python tools/recorded.py FOLDER_WITH_THE_BVH_FILES

The recordings come from mocap.cs.cmu.edu ("free for use in research and
commercial projects worldwide"), in the BVH version by Bruce Hahne. The
database was created with funding from NSF EIA-0196217. Writes
motions/recorded.json: for every picture the way each part of the body
points, in the fighter's own space (+x right, +y up, -z ahead).
"""
import json
import sys
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

FPS = 120
# name: file, first and last picture, the picture that lands, the part that shows where it goes
# ("way" is the way the whole body travels; None is the way it faces at the start)
CLIPS = {
    "kick": ("135_04", 720, 910, 811, "RightFoot"),
    "punch": ("135_09", 676, 850, 759, "RightHand"),
    "round": ("135_07", 36, 210, 121, "RightFoot"),
    "side": ("135_11", 520, 700, 609, "RightFoot"),
    "fall": ("90_18", 84, 260, 138, None),
    "slip": ("90_17", 362, 560, 432, None),
    "flip": ("90_12", 473, 700, 566, None),
    "cartwheel": ("90_02", 285, 540, 500, "way"),
    "flying_kick": ("90_05", 140, 390, 330, "way"),
    "handspring": ("90_14", 440, 670, 576, "way"),
    "side_flip": ("90_08", 204, 300, 240, "way"),
    "walk": ("90_22", 250, 610, 600, "way"),
    "box": ("144_05", 660, 700, 680, "stance"),
    "knife": ("135_10", 300, 360, 330, "stance"),
}
LIMBS = {"upperarm_L": ("LeftArm", "LeftForeArm"), "forearm_L": ("LeftForeArm", "LeftHand"),
         "upperarm_R": ("RightArm", "RightForeArm"), "forearm_R": ("RightForeArm", "RightHand"),
         "thigh_L": ("LeftUpLeg", "LeftLeg"), "shin_L": ("LeftLeg", "LeftFoot"), "foot_L": ("LeftFoot", "LeftToeBase"),
         "thigh_R": ("RightUpLeg", "RightLeg"), "shin_R": ("RightLeg", "RightFoot"), "foot_R": ("RightFoot", "RightToeBase")}
TURNS = {"hips": "Hips", "chest": "Spine1", "head": "Head"}
LEG_M = 0.80              # from hip to ankle of the fighter
KICK_AT_M = -0.06         # a kick at the belt: the foot ends this far above the hip


def load(path):
    """Joint names, places (picture, joint, xyz) and turns (picture, joint, 3, 3)."""
    head, motion = path.read_text().split("MOTION")
    names, parents, offsets, channels, stack, now, new = [], [], [], [], [], -1, -1
    for line in head.splitlines():
        w = line.split()
        if not w:
            continue
        if w[0] in ("ROOT", "JOINT", "End"):
            names.append(w[1] if w[0] != "End" else names[now] + "_end")
            parents.append(now)
            offsets.append(np.zeros(3))
            channels.append([])
            new = len(names) - 1
        elif w[0] == "{":
            stack.append(now)
            now = new
        elif w[0] == "}":
            now = stack.pop()
        elif w[0] == "OFFSET":
            offsets[now] = np.array(w[1:4], float)
        elif w[0] == "CHANNELS":
            channels[now] = w[2:]
    numbers = motion[motion.index("Frame Time"):].split("\n", 1)[1]
    data = np.array(numbers.split(), float).reshape(-1, sum(map(len, channels)))
    places, turns, column = [], [], 0
    for joint, parent in enumerate(parents):
        turn = np.tile(np.eye(3), (len(data), 1, 1))
        place = np.tile(offsets[joint], (len(data), 1))
        if len(channels[joint]) == 6:
            place = np.zeros((len(data), 3))
        for channel in channels[joint]:
            axis = "XYZ".index(channel[0])
            if channel.endswith("position"):
                place[:, axis] = data[:, column]
            else:
                turn = turn @ about(axis, np.radians(data[:, column]))
            column += 1
        if parent >= 0:
            place = places[parent] + np.einsum("nij,nj->ni", turns[parent], place)
            turn = turns[parent] @ turn
        places.append(place)
        turns.append(turn)
    return names, np.stack(places, 1), np.stack(turns, 1)


def about(axis, angle):
    angle = np.atleast_1d(angle)
    m = np.tile(np.eye(3), (len(angle), 1, 1))
    b, c = (axis + 1) % 3, (axis + 2) % 3
    m[:, b, b] = m[:, c, c] = np.cos(angle)
    m[:, b, c], m[:, c, b] = -np.sin(angle), np.sin(angle)
    return m


def quaternion(m):
    """x, y, z, w."""
    return Rotation.from_matrix(m).as_quat()


def convert(folder, name, first, last, hit, part):
    path = next(folder.rglob(name + ".bvh"))
    names, places, turns = load(path)
    at = {n: i for i, n in enumerate(names)}
    still = turns[0]                                     # the first picture is a T-pose
    places, turns = places[1:][first:last], turns[1:][first:last]
    hit -= first
    if part == "way":
        ahead = places[-1, at["Hips"]] - places[0, at["Hips"]]
    elif part == "stance":                               # the front foot points at the other one
        ahead = places[hit, at["LeftFoot"]] - places[hit, at["RightFoot"]]
    elif part:
        ahead = places[hit, at[part]] - places[hit, at["Hips"]]
    else:
        ahead = turns[0, at["Hips"]] @ still[at["Hips"]].T @ np.array([0, 0, 1.0])
    # Their forward becomes ours (-z).
    spin = about(1, np.pi - np.arctan2(ahead[0], ahead[2]))[0]
    places = places @ spin.T
    out = {}
    for limb, (a, b) in LIMBS.items():
        d = places[:, at[b]] - places[:, at[a]]
        out[limb] = d / np.linalg.norm(d, axis=1, keepdims=True)
    face = about(1, np.pi)[0]                             # their T-pose looks along +z
    for turn, joint in TURNS.items():
        out[turn] = np.array([quaternion(spin @ m @ still[at[joint]].T @ face.T) for m in turns[:, at[joint]]])
    leg = np.linalg.norm(places[:, at["RightLeg"]] - places[:, at["RightUpLeg"]], axis=1).mean() \
        + np.linalg.norm(places[:, at["RightFoot"]] - places[:, at["RightLeg"]], axis=1).mean()
    size = LEG_M / leg
    floor = places[:, :, 1].min()
    if part:                                             # standing: from the ankles, which are 8 cm up
        floor = min(places[:, at["LeftFoot"], 1].min(), places[:, at["RightFoot"], 1].min()) - 0.08 / size
    if part == "RightFoot":                               # bring the kick down to the belt
        reach = out["thigh_R"][hit] + out["shin_R"][hit]
        low = np.arctan2(reach[1], -reach[2]) - np.arcsin(KICK_AT_M / LEG_M)
        time = np.arange(last - first)
        much = np.clip((time - hit + 22) / 22, 0, 1) ** 2 * (1 - np.clip((time - hit - 8) / 25, 0, 1))
        for limb in ("thigh_R", "shin_R", "foot_R"):
            out[limb] = np.einsum("nij,nj->ni", about(0, -low * much), out[limb])
    height = (places[:, at["Hips"], 1] - floor) * size
    # How far the hips still have to go, in metres: ahead (-z) and to the right.
    left = (places[-1, at["Hips"]] - places[:, at["Hips"]]) * size
    return {"fps": FPS, "hit": hit, "from": name,
            "ahead": np.round(-left[:, 2], 4).tolist(), "aside": np.round(left[:, 0], 4).tolist(),
            "height": np.round(height, 4).tolist(),
            "parts": {k: np.round(v, 4).tolist() for k, v in out.items()}}


if __name__ == "__main__":
    clips = {name: convert(Path(sys.argv[1]), *how) for name, how in CLIPS.items()}
    target = Path(__file__).resolve().parent.parent / "motions" / "recorded.json"
    target.write_text(json.dumps(clips, separators=(",", ":")))
    for name, clip in clips.items():
        print(name, len(clip["height"]), "pictures, lands at", clip["hit"], "hips", min(clip["height"]), max(clip["height"]))
