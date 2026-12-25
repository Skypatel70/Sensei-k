"""Start the game: python -m sensei_fight

Python watches your body and keeps the rules. Godot draws the fight.
"""
import argparse
import base64
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

GAME = Path(__file__).resolve().parents[1]
APP = GAME.parent / "app"        # Learn mode: tracking, scoring and the kata
sys.path.insert(0, str(APP))

from sensei_k import kata as kata_module  # noqa: E402
from sensei_k.biomechanics import LIMBS, turn  # noqa: E402

from .body import Feet, Legs, Refine, Smooth  # noqa: E402
from .fight import DIFFICULTIES, Fight, plan_moves  # noqa: E402
from .judge import room_to_step, see, stance, view_problem  # noqa: E402
from .link import Link  # noqa: E402
from .recorder import Recorder  # noqa: E402
from .motion import ARRIVED_M, SWEEP_M, Guide, Motion  # noqa: E402
from .voice import Voice  # noqa: E402

PREVIEW_S = 0.1
DRAWN = {**{name: ends for name, (ends, _, _) in LIMBS.items()}, "shoulders": (11, 12), "hips": (23, 24),
         "left_side": (11, 23), "right_side": (12, 24)}       # what the small picture shows of you


def points(world):
    """33 rounded points, or None if there is no body."""
    if world is None or not np.isfinite(world).all():
        return None
    return np.round(world, 3).ravel().tolist()


class Recorded(threading.Thread):
    """Plays tracked poses instead of a camera. Has what the game uses of Tracker."""

    def __init__(self, path, on_frame, on_failed, start=0, stop=None):
        super().__init__(daemon=True)
        data = np.load(path)
        self.world, self.fps = data["world"][start:stop], float(data["fps"])
        self.image = data["image"][start:stop] if "image" in data else [None] * len(self.world)
        self.on_frame, self.on_failed, self.stopping = on_frame, on_failed, threading.Event()

    def run(self):
        begin = time.perf_counter()
        for i, world in enumerate(self.world):
            if self.stopping.wait(max(0, begin + i / self.fps - time.perf_counter())):
                return
            self.on_frame(None, self.image[i], world if np.isfinite(world).all() else None, time.perf_counter())
        self.on_failed("The recording ended.")

    def stop(self):
        self.stopping.set()
        self.join(2)


class Demo(Recorded):
    """The animated moves play the game, again and again."""

    READY_S, HOLD_S, FALL_S, END_S = 1.5, 0.9, 0.6, 3.2

    def __init__(self, game):
        threading.Thread.__init__(self, daemon=True)
        self.game, self.stopping = game, threading.Event()

    def places(self):
        """Seconds, and the moment of the animation to show."""
        motion, moves = self.game.motion, self.game.moves
        walk = self.game.fight.difficulty.approach      # the enemy's way to you
        linger = self.game.fight.difficulty.linger
        plan = [(self.READY_S + walk, 0, 0)]
        for move in moves:
            first, last = motion.spans[move.step.number]
            plan.append(((last - first) / motion.fps, first, last))
            plan.append((self.END_S if move is moves[-1] else self.FALL_S + linger + walk if move.last else self.HOLD_S, last, last))
        first, last = motion.spans[max(motion.spans)]      # the ready stance again ends the kata
        plan[-1:] = [(1.8, *plan[-1][1:]), ((last - first) / motion.fps, first, last), (self.END_S - 1.8, last, last)]
        for seconds, first, last in plan:
            for i in range(round(seconds * 60)):
                yield first + (last - first) * i / round(seconds * 60)

    def run(self):
        begin, i = time.perf_counter(), 0
        while True:
            for at in self.places():
                if self.stopping.wait(max(0, begin + i / 60 - time.perf_counter())):
                    return
                i += 1
                # After a hiccup go on from here; rushing would skip the enemy's walk.
                begin = max(begin, time.perf_counter() - i / 60 - 0.05)
                self.game.on_frame(None, None, self.game.motion.as_seen(at), time.perf_counter(), at)


class Game:
    def __init__(self, folder, link, difficulty, voice=None, recorder=None):
        folder = Path(folder)
        self.kata = kata_module.load(folder)
        fights = json.loads((GAME / "fights.json").read_text(encoding="utf-8"))
        self.motion = Motion(GAME / "motions" / f"{folder.name}_moves.npz")
        self.moves = plan_moves(self.kata, [e["steps"] for e in fights[folder.name]], self.motion.shown)
        self.fight = Fight(self.kata.steps[0], self.moves, difficulty)
        self.link, self.voice, self.lock = link, voice, threading.Lock()
        self.recorder = recorder
        self.preview_at = 0.0
        self.began = time.perf_counter()
        self.smooth, self.legs, self.feet, self.refine = Smooth(), Legs(), Feet(), Refine()
        self.guide = Guide(self.motion)

    def hello(self):
        self.link.send({"t": "recording", "on": self.recorder is not None})
        self.link.send({"t": "hello", "title": self.kata.title, "difficulty": self.fight.difficulty.name,
                        "difficulties": list(DIFFICULTIES),
                        "moves": [{"name": m.step.name, "japanese": m.step.japanese, "degrees": m.step.degrees,
                                   "enemy": m.enemy, "kind": m.kind, "limb": m.limb, "meets": m.meets,
                                   "hit": self.motion.arrival(m.step.number, m.limb, SWEEP_M if m.kind == "block" else ARRIVED_M),
                                   "high": self.motion.ends_high(m.step.number, m.limb)} for m in self.moves]})

    def clip(self, step):
        """The teacher doing one step, 15 poses a second, with the front ahead."""
        first, last = self.motion.spans[step.number]
        return [points(p) for p in self.motion.body[first:last + 1:4]]

    def step_to_draw(self, state):
        """The step the player is on, or None when no move is expected."""
        if state["phase"] == "ready":
            return self.kata.steps[0].number
        if state["phase"] == "won":
            return self.kata.steps[-1].number       # back to the ready stance, which ends the kata
        if state["phase"] != "fight":
            return None
        return self.moves[min(state["move"], len(self.moves) - 1)].step.number

    def on_frame(self, rgb, image, world, now, at=None):
        view, aspect = "", 16 / 9
        if rgb is not None:
            aspect = rgb.shape[1] / rgb.shape[0]
            view = view_problem(image)
            if not view and self.fight.phase == "ready" and not room_to_step(image, aspect):
                view = "Step back, or to the middle. The moves need room to the sides"
        tracked = image, world          # a recording keeps what the tracking said
        you = see(world) if self.fight.phase == "fight" else None
        long = None if you is None else stance(you, self.fight.move.step.target, self.fight.front or 0.0)
        image, world = self.legs.update(image, world, self.fight.index, long, now)
        # The rules judge a steadied body; the fighter follows the quick one.
        with self.lock:
            state = self.fight.update(self.smooth.update(world, now), now, view)
            events = self.fight.take_events()
            front = self.fight.front
            why = dict(self.fight.why, front=front)
            wrong = self.fight.wrong
        if self.recorder and not self.recorder.frame(now, rgb, *tracked, state, why):
            self.recorder = None
            self.link.send({"t": "recording", "on": False})
            print("The recording is full and has stopped. The game goes on.", flush=True)
        for event in events:
            if event["name"] == "teach":
                event["clip"] = self.clip(self.moves[event["move"]].step)
            print(f"{time.perf_counter() - self.began:6.2f} s  {event['name']}  {event.get('say', '')}", flush=True)
            self.link.send({"t": "event", **event})
            if self.recorder:
                self.recorder.event(now, {k: v for k, v in event.items() if k != "clip"})
            if self.voice:
                self.voice.say(event.get("say", ""))
        clip = None
        if world is not None:
            world = self.refine.update(world, image, aspect, now).copy()
            world[:, :3] = turn(world[:, :3], -(front or 0))
            clip = self.guide.update(world, self.step_to_draw(state), now)
        feet = self.feet.update(image, now)
        if at is not None:
            clip, feet = {"at": at, "mix": [1] * 14}, self.motion.feet[round(at)].tolist()
        self.link.send({"t": "state", **state, "body": points(world), "feet": feet, "clip": clip})
        if rgb is not None and now - self.preview_at > PREVIEW_S:
            self.preview_at = now
            self.link.send({"t": "preview", "jpg": self._preview(rgb, image, wrong)})

    def _preview(self, rgb, image, wrong=()):
        """wrong: the parts to show in red."""
        import cv2
        h, w = rgb.shape[:2]
        small = cv2.flip(cv2.resize(rgb, (320, round(h * 320 / w))), 1)
        if image is not None:
            at = [(round((1 - x) * 320), round(y * small.shape[0])) for x, y in image[:, :2]]
            for name, (a, b) in DRAWN.items():
                if min(image[a, 3], image[b, 3]) >= 0.5:
                    cv2.line(small, at[a], at[b], (255, 70, 50) if name in wrong else (60, 220, 130), 3, cv2.LINE_AA)
        return base64.b64encode(cv2.imencode(".jpg", small[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, 65])[1]).decode()

    def on_command(self, message):
        with self.lock:
            if message.get("do") == "difficulty" and message.get("name") in DIFFICULTIES:
                self.fight.set_difficulty(message["name"])
            elif message.get("do") == "voice" and self.voice:
                self.voice.toggle()
            elif message.get("do") == "restart":
                self.fight.reset()
            elif message.get("do") == "skip":
                self.fight.skip(time.perf_counter())

    def failed(self, text):
        self.link.send({"t": "problem", "text": text})


def main():
    parser = argparse.ArgumentParser(description="Fight your way through a kata")
    parser.add_argument("--kata", default="heian_shodan")
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--you", type=Path, help="a video, or recorded poses (.npz), instead of the webcam")
    parser.add_argument("--demo", action="store_true", help="watch the moves play the game, without a camera")
    parser.add_argument("--difficulty", choices=list(DIFFICULTIES), default="Beginner")
    parser.add_argument("--record", action="store_true", help="save the webcam picture and the joints in recordings/")
    parser.add_argument("--godot", type=Path, default=GAME / "engine" / "godot.exe")
    parser.add_argument("--godot-args", default="", help="for tests")
    parser.add_argument("--check", type=int, metavar="SECONDS", help="save pictures and speed to check/, then close")
    args = parser.parse_args()
    if not args.godot.exists():
        sys.exit(f"The 3D engine is missing: {args.godot}. Start the game with play.bat.")

    folder = APP / "katas" / args.kata
    link = Link()
    recorder = None
    if args.record:
        try:
            recorder = Recorder(GAME / "recordings")
        except OSError as error:
            sys.exit(str(error))
        print(f"RECORDING the webcam picture, without sound, in {recorder.folder}", flush=True)
    voice = Voice()
    game = Game(folder, link, args.difficulty, voice, recorder)
    game_args = [f"--port={link.port}"]
    if args.check:
        (GAME / "check").mkdir(exist_ok=True)
        game_args.append(f"--check={GAME / 'check'}")
    window = subprocess.Popen([str(args.godot), "--path", str(GAME / "godot"), *args.godot_args.split(), "--", *game_args])
    source = None
    try:
        link.wait(60, game.on_command)
        game.hello()
        if args.demo:
            source = Demo(game)
        elif args.you and args.you.suffix == ".npz":
            source = Recorded(args.you, game.on_frame, game.failed)
        else:
            from PySide6.QtCore import Qt
            from sensei_k import tracker
            tracker.SMOOTH_S = 1e-4      # it would blur fast moves; Smooth does it for the rules
            source = tracker.Tracker(args.you or args.camera)

            def tracked(*frame):   # runs on the tracking thread
                try:
                    game.on_frame(*frame)
                finally:
                    source.free.set()
            source.tracked.connect(tracked, Qt.ConnectionType.DirectConnection)
            source.failed.connect(game.failed, Qt.ConnectionType.DirectConnection)
        source.start()
        try:
            return window.wait(args.check)
        except subprocess.TimeoutExpired:
            return 0
    finally:
        voice.close()
        if source:
            source.stop()
        if recorder:
            recorder.close()
            print(f"The recording is in {recorder.folder}", flush=True)
        if window.poll() is None:
            window.terminate()


if __name__ == "__main__":
    sys.exit(main())
