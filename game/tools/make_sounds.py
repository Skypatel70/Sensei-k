"""Makes the sound effects in godot/sounds from scratch, so they are free to share."""
import wave
from pathlib import Path

import numpy as np

RATE = 44100
OUT = Path(__file__).resolve().parents[1] / "godot" / "sounds"
rng = np.random.default_rng(7)


def t(seconds):
    return np.arange(int(RATE * seconds)) / RATE


def low(x, hz):
    f = np.fft.rfft(x)
    f /= 1 + (np.fft.rfftfreq(len(x), 1 / RATE) / hz) ** 4
    return np.fft.irfft(f, len(x))


def noise(n):
    return rng.normal(size=n)


def save(name, x, loud=0.9):
    x = x / np.abs(x).max() * loud
    edge = min(200, len(x) // 4)
    x[-edge:] *= np.linspace(1, 0, edge)
    OUT.mkdir(parents=True, exist_ok=True)
    with wave.open(str(OUT / f"{name}.wav"), "wb") as f:
        f.setnchannels(1), f.setsampwidth(2), f.setframerate(RATE)
        f.writeframes((x * 32767).astype("<i2").tobytes())


def drum(seconds, start, end, decay):
    s = t(seconds)
    hz = end + (start - end) * np.exp(-s * 28)
    return np.sin(2 * np.pi * np.cumsum(hz) / RATE) * np.exp(-s * decay)


def crack(s, hz, decay):
    """The short bright edge of a blow."""
    x = noise(len(s))
    return (x - low(x, hz)) / 3 * np.exp(-s * decay)


def cloth(s, at):
    """A thick jacket snapping."""
    x = noise(len(s))
    return (low(x, 5200) - low(x, 900)) * np.exp(-((s - at) / 0.018) ** 2)


def body(s, hz, decay):
    x = low(noise(len(s)), hz)
    return x / np.abs(x).max() * np.exp(-s * decay)


def full(x, drive):
    """Press the layers together, so a blow sounds heavy and not just loud."""
    return np.tanh(x / np.abs(x).max() * drive)


def room(x, seconds=0.5, wet=0.25):
    """The wooden room around it."""
    tail = noise(int(RATE * seconds)) * np.exp(-t(seconds) * 9)
    tail = low(tail, 1800)
    n = len(x) + len(tail)
    y = np.fft.irfft(np.fft.rfft(x, n) * np.fft.rfft(tail, n), n)
    return np.concatenate([x, np.zeros(len(tail))]) + wet * y / np.abs(y).max() * np.abs(x).max()


s = t(0.6)
save("hit", room(full(1.2 * drum(0.6, 190, 44, 9) + 1.1 * body(s, 750, 26) + 0.55 * crack(s, 2200, 130)
                      + 0.30 * cloth(s, 0.035), 2.6)), 0.95)
s = t(1.3)
save("finish", room(full(1.3 * drum(1.3, 120, 29, 3.4) + 0.9 * body(s, 420, 9) + 0.35 * crack(s, 1800, 80), 2.2), 0.9, 0.35), 0.95)
s = t(0.4)
save("block", room(full(0.8 * drum(0.4, 330, 120, 22) + 0.9 * body(s, 1500, 42) + 0.6 * crack(s, 2600, 110)
                        + 0.45 * cloth(s, 0.03), 2.2), 0.4, 0.2), 0.85)
s = t(0.32)
air = noise(len(s))
save("whoosh", (low(air, 2600) - low(air, 350)) * np.exp(-((s - 0.13) / 0.05) ** 2)
     + 0.5 * cloth(s, 0.2), 0.5)
s = t(0.7)
save("struck", room(full(1.2 * drum(0.7, 130, 36, 7) + body(s, 600, 18) + 0.3 * crack(s, 1800, 90), 2.4)), 0.95)
s = t(0.25)
save("step", full(drum(0.25, 95, 48, 22) + 0.5 * body(s, 900, 60), 1.4), 0.6)
s = t(1.4)
save("drum", drum(1.4, 105, 62, 4.2) + 0.25 * low(noise(len(s)), 900) * np.exp(-s * 60))
s = t(4.0)
gong = sum(a * np.sin(2 * np.pi * f * s + p) * np.exp(-s * d) for f, a, d, p in
           ((98, 1, .8, 0), (147, .6, 1.0, 1), (203, .5, 1.3, 2), (262, .35, 1.7, .4), (341, .3, 2.2, 1.2), (497, .15, 3.2, .1)))
save("gong", gong * (1 - np.exp(-s * 60)), 0.75)
s = t(0.9)
save("chime", sum(np.sin(2 * np.pi * f * s) * np.exp(-s * 5) * (s > d) for f, d in ((880, 0), (1320, .11))), 0.45)
s = t(0.4)
save("wrong", np.sin(2 * np.pi * np.where(s < .16, 233, 185) * s) * np.exp(-((s % .2) * 7)), 0.4)
s = t(0.8)
save("fall", room(full(1.2 * drum(0.8, 95, 32, 7) + body(s, 500, 14) + 0.6 * body(s, 300, 9) * (s > .09)
                       + 0.2 * cloth(s, 0.05), 2.0)), 0.9)
s = t(1.6)
save("boom", room(full(1.4 * drum(1.6, 100, 27, 3.0) + 0.7 * body(s, 380, 10) + 0.25 * crack(s, 1500, 70), 2.4), 1.0, 0.4), 0.95)
s = t(0.35)
save("snap", room(cloth(s, 0.05) + 0.7 * cloth(s, 0.09) + 0.4 * crack(s, 2600, 60) + 0.15 * drum(0.35, 160, 70, 25), 0.35, 0.25), 0.7)
s = t(1.5)
rise = np.minimum(s / 1.1, 1) ** 2 * np.exp(-np.maximum(s - 1.1, 0) * 9)
save("swell", rise * (0.8 * low(noise(len(s)), 700) * 6 + np.sin(2 * np.pi * np.cumsum(49 + 24 * s) / RATE)
                      + 0.5 * np.sin(2 * np.pi * np.cumsum(73.5 + 37 * s) / RATE)), 0.5)
