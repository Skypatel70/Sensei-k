"""Writes what the game would tell Godot, for replay.gd, without a camera.

python tests/record.py out.jsonl win|slow|weak|wrong|demo [difficulty]

"demo" is the animated player at 60 pictures a second, the others at 30.
"""
import json
import sys
from pathlib import Path

import numpy as np

GAME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GAME))

from sensei_fight.__main__ import APP, Demo, Game  # noqa: E402
from sensei_k.biomechanics import turn  # noqa: E402


class File:
    def __init__(self, path):
        self.out, self.frame = open(path, "w"), 0

    def send(self, message):
        self.out.write(json.dumps({"frame": self.frame, **message}, separators=(",", ":")) + "\n")


def story(name, world):
    """Frames to feed in, cut from the teacher's slow run."""
    ready, block = world[230:260], world[400:436]
    if name == "win":
        return world[170:1100]
    if name == "slow":        # never does anything
        return np.concatenate([ready] * 45)
    if name == "wrong":       # the block, but toward the right
        block = block.copy()
        for pose in block:
            pose[:, :3] = turn(pose[:, :3], -90)
        return np.concatenate([ready] * 4 + [block] * 5)
    half = block.copy()       # "weak": halfway into the block
    half[:, :, :3] = 0.56 * half[:, :, :3] + 0.44 * np.concatenate([ready, ready])[:36, :, :3]
    return np.concatenate([ready] * 4 + [half] * 8)


if __name__ == "__main__":
    path, name = sys.argv[1:3]
    link = File(path)
    game = Game(APP / "katas" / "heian_shodan", link, sys.argv[3] if len(sys.argv) > 3 else "Normal")
    game.hello()
    if name == "demo":
        for i, at in enumerate(Demo(game).places()):
            link.frame = i
            game.on_frame(None, None, game.motion.body[round(at)].copy(), i / 60, at)
        sys.exit()
    data = np.load(next((APP / "katas" / "heian_shodan").glob("*.npz")))
    image = data["image"]
    for i, pose in enumerate(story(name, data["world"])):
        link.frame = i
        send = link.send

        def tell(message):
            send(message)
            if message["t"] == "event":
                print(i, message["name"], message.get("say", ""))
        link.send = tell
        game.on_frame(None, image[170 + i] if name == "win" else None, pose, i / 30)
        link.send = send
