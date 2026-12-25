"""Turn the differences between two poses into plain corrections."""
from .biomechanics import TOLERANCE

BIG_SHIFT = 0.25  # part of a limb's length before a direction is worth saying


def _limb_cue(side, part, you, teacher, limb):
    """The largest of up/down, forward/back and out/in for one limb."""
    delta = teacher - you
    outward = delta[0] if side == "left" else -delta[0]
    options = [(abs(delta[1]), "up" if delta[1] > 0 else "down"),
               (abs(delta[2]), "forward" if delta[2] > 0 else "back"),
               (abs(outward), "out" if outward > 0 else "in")]
    size, way = max(options)
    if size < BIG_SHIFT:
        return None
    if limb == "thigh":
        return {"forward": f"Step your {side} foot further forward",
                "back": f"Step your {side} foot further back",
                "out": f"Move your {side} foot out to the side",
                "in": f"Bring your {side} foot in",
                "up": f"Lift your {side} knee",
                "down": f"Lower your {side} knee"}[way]
    return {"up": f"Raise your {side} {part}", "down": f"Lower your {side} {part}",
            "forward": f"Move your {side} {part} forward",
            "back": f"Pull your {side} {part} back",
            "out": f"Move your {side} {part} away from your body",
            "in": f"Bring your {side} {part} in"}[way]


def turn_cue(degrees):
    """How to turn. Positive is toward your left."""
    size, side = abs(degrees), "left" if degrees > 0 else "right"
    if size > 135:
        return "Turn around"
    if size > 67:
        return f"Make a quarter turn to your {side}"
    return f"Turn a little to your {side}"


def corrections(you, teacher, match, tolerance=TOLERANCE, limit=2):
    """The biggest fixes first, at most one for each arm and leg."""
    found = []
    for name, error in match.errors.items():
        ratio = error / tolerance[name]
        if ratio <= 1:
            continue
        side, _, part = name.partition("_")
        cue, body = None, None
        if part in ("knee", "elbow"):
            body = "leg" if part == "knee" else "arm"
            bend = you.angles[name] > teacher.angles[name]
            what = f"{side} knee" if part == "knee" else f"{side} arm"
            cue = f"Bend your {what} more" if bend else f"Straighten your {what}"
        elif part in ("upper_arm", "forearm", "thigh"):
            body = "leg" if part == "thigh" else "arm"
            spoken = {"upper_arm": "elbow", "forearm": "hand", "thigh": "foot"}[part]
            cue = _limb_cue(side, spoken, you.limbs[name], teacher.limbs[name], part)
        if cue:
            found.append((ratio, side + body, cue))
    cues, used = [], set()
    for _, limb, cue in sorted(found, reverse=True):
        if limb not in used:
            used.add(limb)
            cues.append(cue)
    return cues[:limit]
