"""Run with: python -m pytest"""
import json
from pathlib import Path

import numpy as np
import pytest

from sensei_k import kata as kata_module
from sensei_k.biomechanics import compare, features, head_on, heading, turn, wrap, turn_between
from sensei_k.coaching import corrections, turn_cue
from sensei_k.practice import HOLD_S, STUCK_S, LearnSession

FOLDER = Path(__file__).resolve().parents[1] / "katas" / "heian_shodan"


@pytest.fixture(scope="module")
def kata():
    return kata_module.load(FOLDER)


@pytest.fixture(scope="module")
def poses(kata):
    data = np.load(FOLDER / "heian_shodan.landmarks.npz")
    frames = [round(s.clip_ms[1] * 30 / 1000) - 330 for s in kata.steps]
    found = [np.median(data["world"][f - 2:f + 3], axis=0) for f in frames]
    plan = json.loads((FOLDER / "heian_shodan.blueprint.json").read_text(encoding="utf-8"))
    # As if one camera had filmed it all, straight in front of the first pose.
    return [turned(p, -s["camera_degrees"]) for p, s in zip(found, plan["steps"])]


def turned(pose, degrees):
    pose = pose.copy()
    pose[:, :3] = turn(pose[:, :3], degrees)
    return pose


def hold(session, pose, start, seconds):
    events, now = [], start
    while now < start + seconds:
        events.append(session.update(pose, now).event)
        now += 1 / 30
    return [e for e in events if e], now


@pytest.mark.parametrize("camera", [0, 45, -45, 160])
def test_doing_every_pose_finishes_the_kata(kata, poses, camera):
    session, now = LearnSession(kata.steps), 0.0
    for i, pose in enumerate(turned(p, camera) for p in poses):
        events, now = hold(session, pose, now, HOLD_S + 0.2)
        assert events == ["finished" if i == len(poses) - 1 else "advance"], i + 1


def test_standing_still_never_passes_the_next_step(kata, poses):
    for i, pose in enumerate(poses[:-1]):
        session = LearnSession(kata.steps)
        session.go_to(i, 0.0)
        hold(session, pose, 0.0, 10)
        assert session.index == i + 1, f"kept going after step {i + 1}"


def test_a_brief_pass_through_does_not_count(kata, poses):
    session = LearnSession(kata.steps)
    hold(session, poses[0], 0.0, HOLD_S - 0.15)
    hold(session, poses[1], HOLD_S, 1.0)
    assert session.index == 0


def test_size_and_direction_do_not_matter(poses):
    turn = np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]])
    other = poses[2].copy()
    other[:, :3] = other[:, :3] @ turn.T * 0.8
    assert compare(features(other), features(poses[2])).score == pytest.approx(100)


def test_hidden_or_missing_body_never_passes(kata, poses):
    hidden = poses[0].copy()
    hidden[23:, 3] = 0.1
    for pose in (None, hidden, np.full((33, 4), np.nan)):
        session = LearnSession(kata.steps)
        assert hold(session, pose, 0.0, 5)[0] == []
        assert not session.update(pose, 6.0).visible


def test_corrections_name_the_right_side_and_way(poses):
    target = features(poses[1])  # left down block: left knee bent
    straight = poses[1].copy()
    straight[27, :3] = straight[25, :3] + (straight[25, :3] - straight[23, :3])
    you = features(straight)
    assert "Bend your left knee more" in corrections(you, target, compare(you, target), limit=4)
    lifted = poses[1].copy()  # right hand up in the air (y runs down)
    lifted[14, :3] = lifted[12, :3] + [0, -0.25, 0]
    lifted[16, :3] = lifted[14, :3] + [0, -0.25, 0]
    you = features(lifted)
    assert any(c.startswith("Lower your right") for c in
               corrections(you, target, compare(you, target), limit=4))


def test_help_comes_when_stuck_and_skip_works(kata, poses):
    session = LearnSession(kata.steps)
    session.go_to(1, 0.0)
    events, now = hold(session, poses[0], 0.0, STUCK_S + 1)
    assert events == ["stuck"]
    session.skip(now)
    assert session.index == 2 and session.skipped == {1}


def test_the_teacher_faces_the_way_the_steps_say(kata, poses):
    """Checks the direction labels against the tracked feet."""
    for step, pose in zip(kata.steps, poses):
        off = wrap(heading(features(pose)) - step.degrees)
        assert abs(off) < 30, (step.number, off)


@pytest.mark.parametrize("wrong", [45, -45, 90, -90, 180])
def test_facing_the_wrong_way_never_passes(kata, poses, wrong):
    for i in range(1, len(poses)):
        session, now = LearnSession(kata.steps), 0.0
        _, now = hold(session, poses[0], now, 1)
        session.go_to(i, now)
        hold(session, turned(poses[i], wrong), now, 3)
        assert session.index == i, i + 1
        cues = session.update(turned(poses[i], wrong), now + 4).cues
        assert cues[0] == turn_cue(-wrong)


def test_turn_cues_name_the_right_way():
    assert turn_cue(90) == "Make a quarter turn to your left"
    assert turn_cue(-45) == "Turn a little to your right"
    assert turn_cue(180) == "Turn around"


def test_direction_is_measured_right(poses):
    for angle in (-120, -30, 75):
        assert turn_between(features(poses[3]), features(turned(poses[3], angle))) == pytest.approx(angle)


def test_only_a_stance_aimed_at_the_camera_is_head_on(poses):
    lunge = features(poses[2]).bones                 # faces left, so it is side-on
    assert head_on(lunge) == 0 and head_on(turn(lunge, 45)) < 0.3
    assert head_on(turn(lunge, -90)) > 0.8
    assert head_on(features(poses[0]).bones) == 0    # standing has no long stance


def test_standing_to_the_front_you_are_told_to_turn(kata, poses):
    session, now = LearnSession(kata.steps), 0.0
    _, now = hold(session, turned(poses[0], 45), now, 1)
    state = session.update(turned(poses[0], 45), now)
    assert session.index == 1 and abs(state.off + 90) < 10
    assert state.cues[0] == "Make a quarter turn to your left"
