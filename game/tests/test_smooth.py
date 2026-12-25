"""No flicker: no joint of either fighter may jump from one picture to the next.

Plays recorded fights in the real 3D program, without a window or a camera,
and looks at where every bone was in every picture.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

GAME = Path(__file__).resolve().parents[1]
ENGINE = os.environ.get("GODOT") or next((str(p) for p in GAME.glob("engine/godot*") if p.suffix in ("", ".exe")), None) \
    or shutil.which("godot")
PROJECT = Path(os.environ.get("GODOT_PROJECT", GAME / "godot"))

THERE_AND_BACK = 10    # degrees a joint may leave its path for one picture
ALONE_TURN = 25        # degrees in one picture, when the pictures around it are calm
ALONE_MOVE = 20        # the same, in centimetres
CALM = 2.2             # "calm" means the step is this many times the ones around it


def degrees(a, b):
    return np.degrees(2 * np.arccos(np.clip(np.abs((a * b).sum(-1)), 0, 1)))


def jumps(place, turn):
    """(picture, bone, what, size) of every jump. Shapes: pictures x bones x 3 or 4."""
    before, after = degrees(turn[1:-1], turn[:-2]), degrees(turn[1:-1], turn[2:])
    off = np.minimum(before, after) - 0.6 * degrees(turn[2:], turn[:-2])
    found = [(i + 1, j, "there and back", off[i, j]) for i, j in zip(*np.where(off > THERE_AND_BACK))]
    for what, step, most in (("turn", degrees(turn[1:], turn[:-1]), ALONE_TURN),
                             ("move", 100 * np.linalg.norm(np.diff(place, axis=0), axis=2), ALONE_MOVE)):
        around = np.max([step[:-4], step[1:-3], step[3:-1], step[4:]], axis=0)
        alone = (step[2:-2] > most) & (step[2:-2] > CALM * around)
        found += [(i + 3, j, what, step[i + 2, j]) for i, j in zip(*np.where(alone))]
    return found


def runs(numbers):
    """Pictures in a row: a fighter who left and came back starts a new row."""
    return np.split(np.arange(len(numbers)), np.where(np.diff(numbers) > 1)[0] + 1)


def test_the_check_sees_a_jump():
    place, turn = np.zeros((20, 1, 3)), np.tile([0.0, 0, 0, 1], (20, 1, 1))
    assert not jumps(place, turn)
    turn[10, 0] = [0, np.sin(np.radians(10)), 0, np.cos(np.radians(10))]      # 20 degrees, for one picture
    assert [j[2] for j in jumps(place, turn)] == ["there and back"]
    place[10:] = 0.3
    assert "move" in [j[2] for j in jumps(place, turn)]


@pytest.mark.skipif(not ENGINE, reason="the 3D engine is not here yet; play.bat gets it")
@pytest.mark.parametrize("story, entry, attack, stance, fall", [
    ("demo", "shadow,wheel", "kick", "karate", "fall,kneel"),
    ("demo", "leaper,tiger", "punch", "box", "slip,spin"),
    ("demo", "spider,shadow", "round", "knife", "flip,kneel"),
    ("demo", "wheel,leaper", "side", "box,knife", "fall,spin"),
    ("demo", "tiger,spider", "side,kick", "knife,karate", "flip,spin"),
    ("win", "shadow,tiger", "round,punch", "box", "slip"),
    ("win", "spider,leaper", "kick,side", "knife", "flip"),
    ("slow", "wheel", "kick,punch,round,side", "karate", "fall"),
    ("slow", "leaper", "side,round,punch,kick", "knife", "fall"),
    ("weak", "spider", "punch,side", "box", "fall"),
    ("weak", "tiger", "round,kick", "karate", "fall"),
    ("wrong", "shadow", "side", "box", "fall"),
    ("win Master", "spider,shadow", "round,side", "karate", "slip,spin"),
    ("win Master", "shadow,tiger", "kick,punch", "box", "flip,kneel"),
    ("slow Master", "tiger,wheel", "side,round", "knife", "fall")])
def test_nobody_flickers(story, entry, attack, stance, fall, tmp_path, until=1400):
    said, traced = tmp_path / "said.jsonl", tmp_path / "trace.jsonl"
    subprocess.run([sys.executable, str(GAME / "tests" / "record.py"), str(said), *story.split()], check=True, capture_output=True)
    # An empty project folder cache is filled first, or the models are missing.
    if not (PROJECT / ".godot" / "imported").exists():
        subprocess.run([ENGINE, "--headless", "--path", str(PROJECT), "--import"], capture_output=True, timeout=300)
    done = subprocess.run([ENGINE, "--headless", "--audio-driver", "Dummy", "--path", str(PROJECT), "--fixed-fps", "60",
                           "res://replay.tscn", "--", f"--file={said}", f"--trace={traced}", "--slow=1" if story == "demo" else "--slow=2", f"--until={until}",
                           f"--entry={entry}", f"--attack={attack}", f"--stance={stance}", f"--fall={fall}"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert "SCRIPT ERROR" not in done.stdout + done.stderr, (done.stdout + done.stderr)[-2000:]
    pictures = [json.loads(line) for line in traced.read_text(encoding="utf-8").splitlines()]
    assert len(pictures) > until - 100
    fighters = {k for p in pictures for k in p if k == "player" or k.startswith("enemy")}
    assert "player" in fighters and len(fighters) > 1

    found = []
    for who in sorted(fighters):
        seen = [p for p in pictures if who in p]
        names = list(seen[0][who]["bones"])
        bones = np.array([[p[who]["bones"][n] for n in names] for p in seen])
        numbers = np.array([p["frame"] for p in seen])
        for row in runs(numbers):
            if len(row) > 5:
                found += [f"{who}, picture {numbers[row[i]]}: {names[j]} {what} {size:.0f}"
                          for i, j, what, size in jumps(bones[row][..., :3], bones[row][..., 3:])]
    assert not found, "\n".join(found[:20])


@pytest.mark.skipif(not ENGINE, reason="the 3D engine is not here yet; play.bat gets it")
@pytest.mark.parametrize("attack, stance", [("kick,punch", "karate,box"), ("round,side", "knife,karate")])
def test_the_whole_kata_without_a_flicker(attack, stance, tmp_path):
    test_nobody_flickers("demo", "shadow,wheel,leaper,tiger,spider", attack, stance, "fall,kneel,slip,spin,flip", tmp_path, 4900)


@pytest.mark.skipif(not ENGINE, reason="the 3D engine is not here yet; play.bat gets it")
@pytest.mark.parametrize("attack", ["kick", "punch", "round", "side"])
def test_an_attack_that_lands_stops_at_the_body(attack, tmp_path):
    said = tmp_path / "said.jsonl"
    subprocess.run([sys.executable, str(GAME / "tests" / "record.py"), str(said), "slow", "Master"], check=True, capture_output=True)
    done = subprocess.run([ENGINE, "--headless", "--audio-driver", "Dummy", "--path", str(PROJECT), "--fixed-fps", "60",
                           "res://replay.tscn", "--", f"--file={said}", "--measure", "--slow=2", "--until=300", f"--attack={attack}"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    gaps = [float(line.split()[4]) for line in done.stdout.splitlines() if line.startswith("GAP") and " landed " in line]
    assert gaps and 0.05 < min(gaps) < 0.20, gaps       # metres in front of the middle of the hips
