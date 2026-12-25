"""Animated moves (tools/animate.py), timed by the player.

Copying a camera's guesses onto a fighter looks shaky, however well they are
smoothed. So the fighter plays an animated move, as far along as the player's own
body is. Where a limb is clearly somewhere else, the fighter shows the player's
limb, so a wrong pose still looks wrong. Scoring never uses this.
"""
import numpy as np

# Parts of the body as (from, to) points, from the hips outward.
BONES = [(24, 23), (12, 11), (11, 13), (13, 15), (12, 14), (14, 16),
         (23, 25), (25, 27), (24, 26), (26, 28), (29, 31), (30, 32)]
LENGTHS = [0.22, 0.34, 0.27, 0.25, 0.27, 0.25, 0.40, 0.40, 0.40, 0.40, 0.18, 0.18]
SPINE, FACE = len(BONES), len(BONES) + 1
MATTERS = np.array([1.5, 1.0, 1.2, 1.2, 1.2, 1.2, 1, 0.7, 1, 0.7, 0.2, 0.2, 0.5, 0.3])

SAME, OTHER = np.radians(35), np.radians(65)     # a limb this close is the move; this far is not
AHEAD_S = 3.0          # how far along the moves to look for the player
FOLLOW = 60.0          # how quickly the animation catches up with the player, per second
BLEND_S = 0.12
GUESS = 0.4            # a joint seen less than this is only guessed
DOUBT_S = 0.25         # a limb must be elsewhere this long; the camera loses fast arms for a moment


def directions(body):
    """The way each part points: BONES, then spine and face. Works on many bodies at once."""
    p = body[..., :3]
    ways = [p[..., b, :] - p[..., a, :] for a, b in BONES]
    ways.append((p[..., 11, :] + p[..., 12, :] - p[..., 23, :] - p[..., 24, :]) / 2)
    ways.append(p[..., 0, :] - (p[..., 7, :] + p[..., 8, :]) / 2)
    ways = np.stack(ways, axis=-2)
    return ways / np.maximum(np.linalg.norm(ways, axis=-1, keepdims=True), 1e-6)


def build(ways):
    """33 points (the ones the fighter needs) from the way each part points."""
    out = np.zeros(ways.shape[:-2] + (33, 4))
    out[..., 3] = 1.0
    p = out[..., :3]
    way = lambda i: ways[..., i, :]
    p[..., 23, :], p[..., 24, :] = way(0) * LENGTHS[0] / 2, -way(0) * LENGTHS[0] / 2
    chest = way(SPINE) * 0.48
    p[..., 11, :], p[..., 12, :] = chest + way(1) * LENGTHS[1] / 2, chest - way(1) * LENGTHS[1] / 2
    for i, (a, b) in enumerate(BONES[2:10], 2):
        p[..., b, :] = p[..., a, :] + way(i) * LENGTHS[i]
    for i, ankle in ((10, 27), (11, 28)):
        heel, toe = BONES[i]
        p[..., heel, :] = p[..., ankle, :] - way(i) * 0.05 + [0, 0.05, 0]
        p[..., toe, :] = p[..., heel, :] + way(i) * LENGTHS[i]
    head = chest + way(SPINE) * 0.20
    side = np.cross(way(FACE), [0, 1.0, 0])
    side /= np.maximum(np.linalg.norm(side, axis=-1, keepdims=True), 1e-6)
    p[..., 7, :], p[..., 8, :] = head + side * 0.07, head - side * 0.07
    p[..., 0, :] = head + way(FACE) * 0.10
    return out


def angles(a, b):
    return np.arccos(np.clip((a * b).sum(axis=-1), -1, 1))


HEAD_M = 0.48         # a fist this far above the hips strikes the head
SWEEP_M = 0.13        # a block meets the attack a little earlier, and carries it the rest of the way
ARRIVED_M = 0.10      # this close to its end, a fist has met its target


class Motion:
    """The animated moves of one kata, with its front ahead. spans: step -> (first, last)."""

    def __init__(self, path):
        data = np.load(path)
        self.fps = float(data["fps"])
        self.spans = {int(step): (int(a), int(b)) for step, (a, b) in zip(data["steps"], data["spans"])}
        self.body = data["body"].astype(float)
        self.feet = data["feet"]
        self.shown = data["shown"].astype(float)      # how a camera sees the end of every step
        self.ways = directions(self.body)

    def as_seen(self, at):
        """The body in this picture as a camera would track it: off by as much as the ends of the steps are."""
        ends = [last for _, last in self.spans.values()]
        off = directions(self.shown) - self.ways[ends]
        i = int(np.clip(np.searchsorted(ends, at), 1, len(ends) - 1))
        part = np.clip((at - ends[i - 1]) / max(ends[i] - ends[i - 1], 1), 0, 1)
        part = part * part * (3 - 2 * part)
        ways = self.ways[round(at)] + off[i - 1] * (1 - part) + off[i] * part
        return build(ways / np.linalg.norm(ways, axis=1, keepdims=True))

    def arrival(self, step, limb, early=ARRIVED_M):
        """The picture in which the fist of this move meets its target."""
        first, last = self.spans[step]
        wrist = self.body[first:last + 1, 15 if limb == "left" else 16, :3]
        away = np.linalg.norm(wrist - wrist[-1], axis=1) > early
        return first + int(np.flatnonzero(away)[-1]) + 1

    def ends_high(self, step, limb):
        """Whether this move strikes the head, and not the body."""
        body = self.body[self.spans[step][1], :, :3]
        hips = (body[23, 1] + body[24, 1]) / 2
        return bool(hips - body[15 if limb == "left" else 16, 1] > HEAD_M)


class Guide:
    def __init__(self, motion):
        self.motion = motion
        self.place = self.pace = 0.0
        self.mix = self.away = None
        self.at = self.back = 0.0

    def update(self, body, step, now):
        """body: the tracked body with the front ahead. step: the move to expect,
        or None. Returns where the animation is, and how much each part takes from it."""
        if body is None or not np.isfinite(body).all():
            self.mix = None
            return None
        mine = directions(body)
        past = min(now - self.at, 0.1)
        self.at = now
        expected = step in self.motion.spans
        if not expected and self.mix is None:
            return None
        first, last = self.motion.spans[step] if expected else (0, int(self.place))
        # A new move goes on from wherever the last one was.
        if self.mix is None or self.place > last + 1:
            self.place, self.pace = float(first), 0.0
            self.mix, self.away = np.zeros(len(mine)), np.zeros(len(mine))
        # Where in the move is the player?
        fps = self.motion.fps
        a = int(max(min(first, self.place), self.place - 0.3 * fps))
        b = int(max(a, min(last, max(self.place, first) + AHEAD_S * fps)))
        some = np.arange(a, b + 1)
        off = angles(self.motion.ways[a:b + 1], mine)
        hidden = np.zeros(len(mine), bool)
        for i in range(2, 10):
            hidden[i] = body[BONES[i], 3].min() < GUESS
        weight = MATTERS * np.where(hidden, 0.2, 1)
        cost = (np.minimum(off, 1.6) ** 2 * weight).sum(axis=1) / weight.sum()
        cost = cost + 0.01 * ((some - self.place) / fps) ** 2
        best = int(np.argmin(cost))
        here = int(np.clip(round(self.place) - a, 0, len(some) - 1))
        # Camera noise alone is no reason to move.
        aim = self.place if cost[here] - cost[best] < 0.002 else float(some[best])
        # Moves run forward. Go back only for a player who really went back.
        self.back = self.back + past if aim < self.place - 1 else 0.0
        if 0 < self.back < DOUBT_S:
            aim = self.place
        # Glide there; the fighter smooths it again on every picture it draws.
        k = FOLLOW
        gap = self.place - aim
        push = self.pace + k * gap
        fade = np.exp(-k * past)
        self.place = float(np.clip(aim + (gap + push * past) * fade, a, last))
        self.pace = (self.pace - k * push * past) * fade
        i = int(self.place)
        part = self.place - i
        j = min(i + 1, len(self.motion.ways) - 1)
        clip = self.motion.ways[i] * (1 - part) + self.motion.ways[j] * part
        clip /= np.linalg.norm(clip, axis=1, keepdims=True)
        want = 1 - np.clip((angles(clip, mine) - SAME) / (OTHER - SAME), 0, 1)
        # Where the camera cannot see an arm or leg, its place is only a guess: show the move.
        want[hidden] = 1
        # An arm or leg blends as a whole, or a forearm could leave its elbow.
        for upper in (2, 4, 6, 8):
            want[upper:upper + 2] = want[upper:upper + 2].min()
        want[[10, 11]] = want[[7, 9]]
        want[[0, 1, SPINE]] = want[[0, 1, SPINE]].min()
        want = want * want * (3 - 2 * want) if expected else np.zeros(len(mine))
        self.away = np.where(want < self.mix - 0.05, self.away + past, 0)
        want = np.where((want < self.mix) & (self.away < DOUBT_S) & expected, self.mix, want)
        self.mix += (want - self.mix) * (1 - np.exp(-past / BLEND_S))
        return {"at": round(self.place, 2), "mix": self.mix.round(3).tolist()}
