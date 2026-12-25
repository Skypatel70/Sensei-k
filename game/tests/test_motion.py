"""The fighter plays animated moves, timed by the player."""
import sys
from pathlib import Path

import numpy as np
import pytest

GAME = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(GAME), str(GAME.parent / "app")]

from sensei_fight.motion import Guide, Motion, angles, build, directions  # noqa: E402
from sensei_k import kata as kata_module  # noqa: E402
from sensei_k.biomechanics import compare, features, tolerances  # noqa: E402

LEFT_ARM = [2, 3]


@pytest.fixture(scope="module")
def motion():
    return Motion(GAME / "motions" / "heian_shodan_moves.npz")


def play(motion, frames, step, change=lambda ways, n: ways, noise=0.0, fps=30):
    rng, guide, out = np.random.default_rng(1), Guide(motion), []
    for n, f in enumerate(frames):
        ways = change(directions(motion.body[int(f)]).copy(), n)
        ways = ways + rng.normal(0, noise, ways.shape)
        out.append(guide.update(build(ways / np.linalg.norm(ways, axis=1, keepdims=True)), step, n / fps))
    return np.array([o["at"] for o in out]), np.array([o["mix"] for o in out])


def test_every_move_ends_in_good_form(motion):
    kata = kata_module.load(GAME.parent / "app" / "katas" / "heian_shodan")
    for step in kata.steps:
        end, target = motion.spans[step.number][1], features(motion.shown[step.number - 1])
        assert compare(features(motion.as_seen(end)), target, tolerances(target, 0)).score > 99, step.name
        # The webcam sees it a little differently, but it is the same pose.
        assert compare(features(motion.body[end]), target, tolerances(target, 0)).score > 70, step.name


def test_the_teacher_shows_every_arm(motion):
    """Ten arms were hidden from the teacher's camera; other views fill them in."""
    for i, pose in enumerate(motion.shown):
        assert all(v is not None for v in features(pose).limbs.values()), i + 1


def test_the_body_never_twists_in_two(motion):
    hips, chest = motion.ways[:, 0] * [1, 0, 1], motion.ways[:, 1] * [1, 0, 1]
    twist = angles(hips / np.linalg.norm(hips, axis=1, keepdims=True), chest / np.linalg.norm(chest, axis=1, keepdims=True))
    assert np.degrees(twist).max() < 90


def test_nothing_jumps_between_two_pictures(motion):
    """Speed never changes at once: the second difference stays small."""
    turn = np.linalg.norm(np.diff(motion.ways, 2, axis=0), axis=2)
    assert np.degrees(turn).max() < 5
    moved = np.degrees(angles(motion.ways[1:], motion.ways[:-1]))
    assert moved.max() < 22


def test_held_pose_is_still_under_a_shaky_camera(motion):
    at, mix = play(motion, [motion.spans[3][1]] * 60, 3, noise=0.06)
    assert np.ptp(at[20:]) < 4 and mix[-1].min() > 0.9


@pytest.mark.parametrize("speed", [0.2, 1, 2.5])
def test_follows_slow_and_fast_players(motion, speed):
    first, last = motion.spans[2]
    frames = np.r_[np.arange(first, last, 2 * speed), [last] * 8]
    at, _ = play(motion, frames, 2)
    # At most 0.15 s behind, or in a pose that looks the same.
    late = frames[np.maximum(np.arange(len(frames)) - 4, 0)]
    assert all(a >= f - 4 or np.degrees(angles(motion.ways[int(a)], motion.ways[int(f)])).max() < 20
               for a, f in zip(at, late))
    assert np.degrees(angles(motion.ways[round(at[-1])], motion.ways[last])).max() < 7


def test_waits_for_a_player_who_stops_halfway(motion):
    at, _ = play(motion, list(range(0, 30, 2)) + [30] * 60, 2)
    assert at[-1] < 42


def test_a_wrong_arm_still_looks_wrong(motion):
    def arm_up(ways, n):
        ways[LEFT_ARM] = [0, -1, 0]
        return ways
    _, mix = play(motion, [motion.spans[3][1]] * 45, 3, arm_up)
    assert mix[-1, LEFT_ARM].max() < 0.1 and mix[-1, 4:6].min() > 0.9


def test_an_arm_lost_for_a_moment_does_not_jump(motion):
    def lost(ways, n):
        if 30 <= n < 35:
            ways[LEFT_ARM] = [0, -1, 0]
        return ways
    _, mix = play(motion, [motion.spans[3][1]] * 50, 3, lost)
    assert mix[28:, LEFT_ARM].min() > 0.9


@pytest.mark.parametrize("difficulty", ["Beginner", "Normal", "Master"])
def test_the_demo_wins_without_a_miss(difficulty):
    from sensei_fight.__main__ import Demo, Game

    class Link:
        def __init__(self):
            self.events = []

        def send(self, message):
            if message["t"] == "event":
                self.events.append(message["name"])
    link = Link()
    game = Game(GAME.parent / "app" / "katas" / "heian_shodan", link, difficulty)
    for i, at in enumerate(Demo(game).places()):
        game.on_frame(None, None, game.motion.as_seen(at), 50 + i / 60, at)
    assert link.events == (["reset"] + [e for n in (2, 3, 4, 2, 2, 4, 2, 2) for e in ["enemy"] + ["land"] * n] + ["won"])


def test_a_stuck_voice_never_holds_up_the_game():
    import time
    from sensei_fight.voice import Voice
    voice = Voice()
    voice.process.kill()
    voice.process.wait()
    begin = time.perf_counter()
    for i in range(2000):
        voice.say("x" * 1000)
    assert time.perf_counter() - begin < 0.5
    voice.close()


def test_every_blow_lands_while_the_fist_is_still_moving(motion):
    for step, limb in enumerate("left right right right left left right left right left right right left left right left right "
                                "left right right left".split(), 2):
        first, last = motion.spans[step]
        hit = motion.arrival(step, limb)
        assert first + 20 < hit < last, step
        wrist = motion.body[:, 15 if limb == "left" else 16, :3]
        assert np.linalg.norm(wrist[hit] - wrist[last]) <= 0.1


def test_a_block_meets_the_attack_before_its_sweep_ends(motion):
    from sensei_fight.motion import ARRIVED_M, SWEEP_M
    for step, limb in ((2, "left"), (4, "right")):
        assert motion.arrival(step, limb, SWEEP_M) <= motion.arrival(step, limb, ARRIVED_M)
