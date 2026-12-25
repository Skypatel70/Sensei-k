"""Run with: python -m pytest"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import pytest

GAME = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(GAME), str(GAME.parent / "app")]

from sensei_fight.body import Feet, Refine  # noqa: E402
from sensei_fight.fight import (HOLD_S, MISSES, STILL_S, Fight, plan_moves)  # noqa: E402
from sensei_fight.judge import see  # noqa: E402
from sensei_k import kata as kata_module  # noqa: E402
from sensei_k.biomechanics import turn  # noqa: E402

FOLDER = GAME.parent / "app" / "katas" / "heian_shodan"


@pytest.fixture(scope="module")
def kata():
    return kata_module.load(FOLDER)


@pytest.fixture(scope="module")
def poses(kata):
    world = np.load(FOLDER / "heian_shodan.landmarks.npz")["world"]
    frames = [round(s.clip_ms[1] * 30 / 1000) - 330 for s in kata.steps[:6]]
    return [np.median(world[f - 2:f + 3], axis=0) for f in frames]


class Player:
    def __init__(self, kata, difficulty):
        self.fight = Fight(kata.steps[0], plan_moves(kata, [[1, 2], [3, 4]]), difficulty)
        self.now, self.log = 0.0, []

    def do(self, pose, seconds, shake=0.0):
        """Hold a pose. Returns the names of what happened."""
        new, end = [], self.now + seconds
        while self.now < end:
            p = pose
            if shake and pose is not None:   # sway, as living people do
                p = turned(pose, shake * np.sin(self.now * 3))
            self.state = self.fight.update(p, self.now)
            new += self.fight.take_events()
            self.now += 1 / 30
        self.log += new
        return [e["name"] for e in new if e["name"] != "reset"]


def turned(pose, degrees):
    pose = pose.copy()
    pose[:, :3] = turn(pose[:, :3], degrees)
    return pose


def weaker(pose, ready):
    """The same move, stopped on the way there: too high, arms not finished."""
    pose = pose.copy()
    pose[:, :3] = 0.5 * pose[:, :3] + 0.5 * ready[:, :3]
    return pose


@pytest.mark.parametrize("difficulty", ["Beginner", "Normal", "Master"])
@pytest.mark.parametrize("camera", [0, 45])
def test_the_right_moves_win(kata, poses, difficulty, camera):
    p = Player(kata, difficulty)
    assert p.do(turned(poses[0], camera), 1) == ["enemy"]
    assert p.do(turned(poses[1], camera), 1) == ["land"]
    assert p.do(turned(poses[2], camera), 1) == ["land", "enemy"]
    assert p.do(turned(poses[3], camera), 1) == ["land"]
    assert p.do(turned(poses[4], camera), 1) == ["land", "won"]
    assert p.state["health"] == 100
    lands = [e for e in p.log if e["name"] == "land"]
    assert [e["kind"] for e in lands] == ["block", "strike", "block", "strike"]
    assert [e["ko"] for e in lands] == [False, True, False, True]


@pytest.fixture(scope="module")
def shown():
    """The end of every step, as a camera sees it."""
    return np.load(GAME / "motions" / "heian_shodan_moves.npz")["shown"].astype(float)


@pytest.fixture(scope="module")
def whole(kata, shown):
    fights = json.loads((GAME / "fights.json").read_text(encoding="utf-8"))["heian_shodan"]
    return plan_moves(kata, [e["steps"] for e in fights], shown)


def test_the_whole_kata_in_its_order(whole):
    assert [m.step.number for m in whole] == list(range(2, 23))
    assert [m.kind for m in whole if m.last] == ["strike"] * 8
    first = [m for i, m in enumerate(whole) if i == 0 or whole[i - 1].last]
    assert [m.step.degrees for m in first] == [90, -90, 0, -90, 90, 180, 90, -90]
    assert {m.kind for m in first} == {"block"}


@pytest.mark.parametrize("difficulty", ["Beginner", "Normal", "Master"])
@pytest.mark.parametrize("camera", [0, 45])
def test_the_whole_kata_wins(kata, whole, shown, difficulty, camera):
    p = Player(kata, difficulty)
    p.fight = Fight(kata.steps[0], whole, difficulty)
    assert p.do(turned(shown[0], camera), 1) == ["enemy"]
    for i, move in enumerate(whole):
        want = ["land"] + (["won"] if i == 20 else ["enemy"] if move.last else [])
        assert p.do(turned(shown[move.step.number - 1], camera), 1) == want, move.step.name
    assert p.state["health"] == 100


@pytest.mark.parametrize("difficulty", ["Beginner", "Normal", "Master"])
def test_the_move_before_or_after_never_counts(kata, whole, shown, difficulty):
    """Standing on in the last move, or doing the next one early, is not this move."""
    for i, move in enumerate(whole):
        for other in (i, i + 2):         # in shown, move i is at i + 1
            p = Player(kata, difficulty)
            p.fight = Fight(kata.steps[0], whole, difficulty)
            p.do(shown[0], 1)
            p.fight.index, p.fight.arrive = i, 0
            p.fight.own = see(shown[i])
            assert "land" not in p.do(shown[other], 1), (move.step.name, other)


def test_a_fallen_enemy_gives_breath_back(kata, poses):
    p = Player(kata, "Normal")
    p.do(poses[0], 1)
    p.fight.health = 50
    p.do(poses[1], 1)
    p.do(poses[2], 1)
    assert p.state["health"] == 60


def test_doing_nothing_on_beginner_waits_and_costs_nothing(kata, poses):
    p = Player(kata, "Beginner")
    p.do(poses[0], 1)
    assert p.do(poses[0], 25) == []
    assert p.state["health"] == 100 and p.fight.index == 0


def test_too_slow_is_hit_and_the_same_move_starts_again(kata, poses):
    p = Player(kata, "Normal")
    p.do(poses[0], 1)
    assert p.do(poses[0], 12, shake=12) == ["struck"]
    assert p.state["health"] == 85 and p.fight.index == 0 and p.state["attack"] is None
    assert p.do(poses[1], 1) == ["land"]


def test_a_late_block_during_the_attack_still_works(kata, poses):
    p = Player(kata, "Normal")
    p.do(poses[0], 1)
    p.do(poses[0], 10.3, shake=12)
    assert p.state["attack"] > 0.3
    assert p.do(poses[1], HOLD_S + 0.1) == ["land"] and p.state["health"] == 100


def test_weak_posture_keeps_the_enemy_up_and_names_one_fix(kata, poses):
    p = Player(kata, "Normal")
    p.do(poses[0], 3)
    assert p.do(weaker(poses[1], poses[0]), 1.5) == ["weak"], p.state
    assert p.log[-1]["fix"] and p.fight.index == 0 and p.state["health"] == 100
    assert p.do(poses[1], 1) == ["land"]


@pytest.mark.parametrize("difficulty", ["Beginner", "Normal", "Master"])
def test_no_other_pose_passes_for_the_move(kata, poses, difficulty):
    for number in range(1, 5):
        for other in range(5):
            if other == number:
                continue
            p = Player(kata, difficulty)
            for pose in poses[:number]:
                p.do(pose, 1)
            assert p.fight.index == number - 1
            assert "land" not in p.do(poses[other], 1.5) + p.do(poses[number - 1], 0.5) + p.do(poses[other], 1.5), (number, other)


def legs_from(pose, other):
    pose = pose.copy()
    middle = pose[[23, 24], :3].mean(axis=0) - other[[23, 24], :3].mean(axis=0)
    pose[25:, :3] = other[25:, :3] + middle
    return pose


def test_a_punch_needs_both_the_fist_and_the_step(kata, poses):
    p = Player(kata, "Beginner")
    p.do(poses[0], 1), p.do(poses[1], 1)
    assert p.do(legs_from(poses[2], poses[1]), 1.6) == ["weak"]       # the fist without the step
    assert p.log[-1]["fix"] == "Step your right foot further forward" and p.fight.index == 1
    p = Player(kata, "Beginner")
    p.do(poses[0], 1), p.do(poses[1], 1)
    assert p.do(legs_from(poses[1], poses[2]), 1.6) == []             # the step without the fist
    assert p.fight.index == 1 and p.state["cue"]


def test_a_hidden_shoulder_or_hip_does_not_hide_you(kata, poses):
    """Side-on, the far side of the trunk is behind you."""
    for hidden in (11, 23):
        p = Player(kata, "Beginner")
        p.do(poses[0], 1), p.do(poses[1], 1)
        punch = poses[2].copy()
        punch[hidden, 3] = 0.1
        assert p.do(punch, 0.6)[0] == "land"


def test_a_high_stance_is_enough_for_a_beginner(kata, poses):
    ready, block, punch = poses[:3]
    high = [p + 0.0 for p in (block, punch)]
    for pose in high:                      # knees half as bent, feet half as far apart
        hips = pose[[23, 24], :3].mean(axis=0)
        for hip, knee, ankle in ((23, 25, 27), (24, 26, 28)):
            thigh, shin = pose[knee, :3] - pose[hip, :3], pose[ankle, :3] - pose[knee, :3]
            down = np.array([0, 1.0, 0])
            pose[knee, :3] = pose[hip, :3] + 0.6 * thigh + 0.4 * down * np.linalg.norm(thigh)
            pose[ankle, :3] = pose[knee, :3] + 0.6 * shin + 0.4 * down * np.linalg.norm(shin)
    p = Player(kata, "Beginner")
    p.do(ready, 1)
    assert p.do(high[0], 1) == ["land"] and p.do(high[1], 1)[0] == "land"


def test_the_game_says_what_the_camera_cannot_see():
    from sensei_fight.judge import view_problem
    image = np.ones((33, 4))
    image[:, 0], image[:, 1] = 0.5, 0.5
    image[0, 1] = 0.2
    assert view_problem(image) == ""
    low = image.copy()
    low[[27, 28], 1] = 1.05
    assert "feet" in view_problem(low)
    out = image.copy()
    out[[11, 0, 15], 0] = 1.1                # your left is on the left of the mirror picture
    assert "on the left" in view_problem(out)
    assert view_problem(None)


def test_wrong_direction_points_the_way_and_gives_time(kata, poses):
    p = Player(kata, "Normal")
    p.do(poses[0], 3)
    before = p.fight.arrive
    assert p.do(turned(poses[1], -90), 0.8) == ["turn"]
    assert p.log[-1]["say"] == "Make a quarter turn to your left"
    assert p.fight.arrive > before and p.state["misses"] == 0 and p.fight.index == 0
    assert p.do(turned(poses[1], 180), 8, shake=5).count("turn") >= 1 and p.fight.index == 0


def test_three_misses_bring_the_teacher_then_patience(kata, poses):
    p = Player(kata, "Normal")
    p.do(poses[0], 1)
    names = p.do(poses[0], 35, shake=12)
    assert names.count("struck") == MISSES and names[-1] == "teach"
    health = p.state["health"]
    while p.state["phase"] == "teach":
        p.do(poses[0], 0.1)
    assert p.do(poses[0], 20, shake=12) == [] and p.state["health"] == health
    assert p.do(poses[1], 1) == ["land"]


def test_losing_all_health_ends_it_and_the_ready_stance_restarts(kata, poses):
    p = Player(kata, "Master")
    p.do(poses[0], 1)
    p.fight.health = 25
    assert "lost" in p.do(poses[0], 5, shake=12)
    assert p.do(poses[0], 7) == ["enemy"] and p.state["health"] == 100


def test_out_of_view_pauses_until_the_ready_stance(kata, poses):
    p = Player(kata, "Normal")
    p.do(poses[0], 1)
    p.do(poses[1], 1)
    assert p.do(None, 30) == ["pause"] and p.state["reason"] == "hidden"
    assert p.state["health"] == 100
    assert p.do(poses[2], 3) == []                        # not the ready stance
    assert p.do(turned(poses[0], 30), 1) == ["resume"]    # and this sets the front again
    assert p.do(turned(poses[2], 30), 1) == ["land", "enemy"]


def test_no_movement_pauses(kata, poses):
    p = Player(kata, "Normal")
    p.do(poses[0], 1)
    names = p.do(poses[0].copy(), STILL_S + 1)
    assert names[-1] == "pause" and p.state["reason"] == "still"
    assert p.do(poses[0], 20) == []                       # still not moving
    assert p.do(poses[1], 0.5) == [] and p.do(poses[0], 1) == ["resume"]


def test_the_skip_key_moves_on(kata, poses):
    p = Player(kata, "Normal")
    p.do(poses[0], 1)
    p.fight.skip(p.now)
    assert p.do(poses[0], 0.1) == ["land"] and p.fight.index == 1


def test_the_standing_foot_is_told_from_the_stepping_one():
    image = np.zeros((33, 4))
    image[[11, 12], 1], image[[23, 24], 1] = 0.3, 0.5
    image[[28, 30, 32], 0] = 0.6
    feet, seen = Feet(), []
    for i in range(30):
        image[[27, 29, 31], 0] = 0.4 + 0.01 * max(0, i - 15)   # the left foot steps
        seen.append(list(feet.update(image.copy(), i / 30)))
    assert seen[10] == [True, True] and seen[-1] == [False, True]


def test_a_hidden_arm_goes_to_the_hip_and_seen_ones_stay(poses):
    body = poses[2].copy()                 # the punch: the left arm is hidden
    assert body[15, 3] < 0.15
    drawn = Refine().update(body, None, 1.0, 0.0)
    assert np.linalg.norm(drawn[15, :3] - drawn[23, :3]) < 0.36 < np.linalg.norm(body[15, :3] - body[23, :3])
    assert np.allclose(drawn[[14, 16], :3], body[[14, 16], :3])


def test_limbs_point_where_the_picture_shows_them(poses):
    body = poses[1].copy()
    body[:, 3] = 1
    image = body.copy()
    image[27, 0] += 0.1                     # the picture has the left foot further out
    drawn = Refine().update(body, image, 1.0, 0.0)
    shin, shown = drawn[27, :2] - drawn[25, :2], image[27, :2] - image[25, :2]
    assert abs(np.cross([*shin, 0], [*shown, 0])[2]) < 1e-6
    assert np.linalg.norm(drawn[27, :3] - drawn[25, :3]) == pytest.approx(np.linalg.norm(body[27, :3] - body[25, :3]))


def test_a_recording_has_the_film_the_joints_and_the_reasons(kata, poses, tmp_path):
    import json

    import cv2
    from sensei_fight import recorder

    fight = Fight(kata.steps[0], plan_moves(kata, [[1, 2], [3, 4]]), "Normal")
    tape = recorder.Recorder(tmp_path / "recordings")
    picture = np.full((90, 160, 3), (200, 0, 0), np.uint8)
    for i in range(700):                     # 23 s: the film goes on in a second piece
        pose = poses[0] if i < 60 else poses[1]
        state = fight.update(pose, 5 + i / 30)
        for event in fight.take_events():
            tape.event(5 + i / 30, event)
        assert tape.frame(5 + i / 30, picture, pose, pose, state, fight.why)
        if i % 10 == 0:
            while tape.waiting.qsize() > 5:
                time.sleep(0.01)
    tape.close()
    lines = [json.loads(line) for line in open(tape.folder / "log.jsonl", encoding="utf-8")]
    frames = [line for line in lines if "world" in line]
    assert "land" in [line["event"]["name"] for line in lines if "event" in line]
    assert frames[80]["why"]["waits_for"] and "needs" in frames[65]["why"]
    films = sorted(tape.folder.glob("film_*.mp4"))
    assert len(films) == 2
    shown = 0
    for film in films:
        video = cv2.VideoCapture(str(film))
        while True:
            ok, seen = video.read()
            if not ok:
                break
            shown += 1
            assert seen[45, 80, 2] > 150 > seen[45, 80, 0]        # red stayed red
    assert shown == sum(line["picture"] is not None for line in frames)


def test_a_recording_stops_by_itself(poses, tmp_path, monkeypatch):
    from sensei_fight import recorder
    tape = recorder.Recorder(tmp_path / "recordings")
    assert tape.frame(1.0, None, None, poses[0], {}, {})
    assert not tape.frame(2.0 + recorder.LONGEST_S, None, None, poses[0], {}, {})
    monkeypatch.setattr(recorder, "MOST_BYTES", 10)
    with pytest.raises(OSError):
        recorder.Recorder(tmp_path / "recordings")


def test_legs_that_change_names_are_changed_back(motion_file=GAME / "motions" / "heian_shodan_moves.npz"):
    """Seen from the side, the tracking may call the left leg right a moment after the step."""
    from sensei_fight.body import Legs
    body = np.load(motion_file)["body"].astype(float)[118]
    wrong = body.copy()
    wrong[Legs.LEGS] = body[Legs.OTHERS]
    legs = Legs()
    for i in range(6):
        assert legs.update(None, body, 1, 1.0, i / 30)[1] is body
    assert np.allclose(legs.update(None, body, 1, 0.0, 0.21)[1], body)          # halfway from one name to the other
    assert np.allclose(legs.update(None, wrong, 1, -1.0, 0.3)[1], body)
    # Who never stood in the right stance has the wrong foot in front.
    assert legs.update(None, wrong, 2, -1.0, 0.4)[1] is wrong
