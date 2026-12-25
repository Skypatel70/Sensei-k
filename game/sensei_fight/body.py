"""Steady a tracked body, make it fit to draw, and tell which feet stand still."""
from collections import deque

import numpy as np

from sensei_k.biomechanics import torso_axes

SMOOTH_S = 0.08        # what Learn mode scores with
WINDOW_S = 0.1
STILL, MOVING = 0.35, 0.6   # foot speed in torso lengths (about half a metre) a second


class Smooth:
    def __init__(self):
        self.body, self.at = None, 0.0

    def update(self, world, now):
        if world is None:
            return None
        if self.body is not None and now - self.at < 0.5:
            keep = np.exp(-(now - self.at) / SMOOTH_S)
            world = keep * self.body + (1 - keep) * world
        self.body, self.at = world, now
        return world


class Feet:
    """Judged in the camera picture: there a standing foot stays put, while the
    3D points are measured from the hips and so always move."""

    def __init__(self, aspect=16 / 9):
        self.scale = np.array([aspect, 1.0])
        self.trail = deque()
        self.stand = [True, True]

    def update(self, image, now):
        if image is None or not np.isfinite(image).all():
            self.trail.clear()
            return self.stand
        points = image[:, :2] * self.scale
        feet = np.array([points[[27, 29, 31]].mean(axis=0), points[[28, 30, 32]].mean(axis=0)])
        torso = np.linalg.norm(points[[11, 12]].mean(axis=0) - points[[23, 24]].mean(axis=0))
        self.trail.append((now, feet))
        while now - self.trail[0][0] > WINDOW_S + 0.02:
            self.trail.popleft()
        past = now - self.trail[0][0]
        if past > 0.03 and torso > 0.02:
            speed = np.linalg.norm(feet - self.trail[0][1], axis=1) / past / torso
            self.stand = [bool(v < (MOVING if was else STILL)) for v, was in zip(speed, self.stand)]
        return self.stand


class Legs:
    """Seen from the side, the tracking sometimes takes one leg for the other: a moment after
    the step the standing feet change places. Whoever was seen in the right stance during this
    move, and then in exactly the opposite one, has not moved: the names are wrong."""

    SEEN_S = 0.13              # in the right stance for this long
    LONG = 0.35                # as a part of the stance that the move wants
    MIXED_S = 0.3              # the names change over a few pictures; until then the last good legs stay
    LEGS, OTHERS = [25, 26, 27, 28, 29, 30, 31, 32], [26, 25, 28, 27, 30, 29, 32, 31]

    def __init__(self):
        self.move, self.stood, self.at, self.kept = None, 0.0, 0.0, None

    def update(self, image, world, move, long, now):
        """move: which one is expected. long: the stance as tracked, below 0 with the other foot
        in front, None if not known. Returns image and world with the legs as they are."""
        past, self.at = min(now - self.at, 0.1), now
        if move != self.move:
            self.move, self.stood, self.kept = move, 0.0, None
        if long is None:
            return image, world
        if long > self.LONG:
            self.stood += past
            self.kept = now, [None if p is None else p[self.LEGS].copy() for p in (image, world)]
        elif self.stood >= self.SEEN_S and (long < -self.LONG or now - self.kept[0] < self.MIXED_S):
            bodies = [None if p is None else p.copy() for p in (image, world)]
            for body, legs in zip(bodies, self.kept[1]):
                if body is not None:
                    body[self.LEGS] = body[self.OTHERS] if long < -self.LONG else legs
            return bodies
        return image, world


# Parts that hang from each other, from the trunk outward.
CHAINS = [(11, 13), (13, 15), (12, 14), (14, 16), (23, 25), (25, 27), (24, 26), (26, 28)]
HANDS_AND_FEET = {15: (17, 19, 21), 16: (18, 20, 22), 27: (29, 31), 28: (30, 32)}
HIDDEN, SEEN = 0.15, 0.45
DEPTH_SMOOTH_S = 0.10


class Refine:
    """Makes the tracked body fit to draw.

    The 3D points come from a guess that ignores the picture a little: limbs
    point 5 to 7 degrees away from where the picture shows them, and depth
    shakes three times more than the rest. An arm the camera cannot see, most
    often the one pulled back to the hip, is guessed in front of the body.
    """

    def __init__(self):
        self.depth, self.at = None, 0.0

    def update(self, world, image, aspect, now):
        if world is None or not np.isfinite(world).all():
            self.depth = None
            return world
        body = world.copy()
        z = world[:, 2]
        if self.depth is not None and now - self.at < 0.5:
            # Steady small changes of depth, let big ones through.
            change = np.abs(z - self.depth)
            time = DEPTH_SMOOTH_S * np.clip(1.4 - change / 0.10, 0.1, 1.0)
            z = self.depth + (z - self.depth) * (1 - np.exp(-(now - self.at) / time))
        self.depth, self.at = z, now
        steady = world.copy()
        steady[:, 2] = z
        body[:, 2] = z
        flat = None if image is None or not np.isfinite(image).all() else image[:, :2] * [aspect, 1.0]
        torso = 0 if flat is None else np.linalg.norm(flat[[11, 12]].mean(axis=0) - flat[[23, 24]].mean(axis=0))
        for a, b in CHAINS:
            part = steady[b, :3] - steady[a, :3]
            if torso > 0.02:
                shown = flat[b] - flat[a]
                long = np.linalg.norm(shown)
                trust = np.clip((long / torso - 0.15) / 0.25, 0, 1)   # a short one has no clear direction
                size = np.linalg.norm(part[:2])
                way = (1 - trust) * part[:2] + trust * size * shown / max(long, 1e-6)
                part[:2] = way * size / max(np.linalg.norm(way), 1e-6)
            body[b, :3] = body[a, :3] + part
        self._raised_arms(body)
        self._pulled_back_arms(body, steady)
        for joint, ends in HANDS_AND_FEET.items():
            for end in ends:
                body[end, :3] = body[joint, :3] + steady[end, :3] - steady[joint, :3]
        return body

    @staticmethod
    def _raised_arms(body):
        """An arm lifted across the face is often guessed behind the head, where
        it cannot bend. The picture is the same either way, so turn its depth round."""
        ahead = torso_axes(body[:, :3])[2]
        facing = np.clip((-ahead[2] - 0.3) / 0.3, 0, 1)
        for shoulder, elbow, wrist in ((11, 13, 15), (12, 14, 16)):
            upper, fore = body[elbow, :3] - body[shoulder, :3], body[wrist, :3] - body[elbow, :3]
            raised = np.clip((body[shoulder, 1] - body[wrist, 1] + 0.10) / 0.10, 0, 1)
            behind = np.clip((upper[2] + fore[2]) / 0.05, 0, 1)
            turn_round = facing * raised * behind
            for part in (upper, fore):
                part[2] += turn_round * (-abs(part[2]) - part[2])
            body[elbow, :3] = body[shoulder, :3] + upper
            body[wrist, :3] = body[elbow, :3] + fore

    @staticmethod
    def _pulled_back_arms(body, steady):
        """In kata a hidden arm is nearly always the fist waiting at the hip."""
        left, up, ahead = torso_axes(steady[:, :3])
        for shoulder, elbow, wrist, side in ((11, 13, 15, 1), (12, 14, 16, -1)):
            hidden = np.clip((SEEN - min(body[elbow, 3], body[wrist, 3])) / (SEEN - HIDDEN), 0, 1)
            if hidden == 0:
                continue
            upper = np.linalg.norm(steady[elbow, :3] - steady[shoulder, :3])
            lower = np.linalg.norm(steady[wrist, :3] - steady[elbow, :3])
            way = side * 0.12 * left - 0.72 * up - 0.68 * ahead
            fore = -side * 0.10 * left + 0.12 * up + 0.99 * ahead
            at_elbow = body[shoulder, :3] + max(upper, 0.2) * way / np.linalg.norm(way)
            at_wrist = at_elbow + max(lower, 0.18) * fore / np.linalg.norm(fore)
            body[elbow, :3] += hidden * (at_elbow - body[elbow, :3])
            body[wrist, :3] += hidden * (at_wrist - body[wrist, :3])
            body[[elbow, wrist], 3] = np.maximum(body[[elbow, wrist], 3], 0.5 * hidden)
