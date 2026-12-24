"""The sounds of the threat mode, made here with numbers. The phone makes them from the same recipes."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

RATE = 22_050

# Each layer: wave, first and last frequency, and then what is not the usual: when it starts, how long it lasts,
# how loud it is, how long it takes to grow, how fast it goes away, tremble (times a second, depth),
# metal (ratio, strength), and the filters `below` and `above` in hertz.
RECIPES = {
    "drone": {"long": 7.0, "loop": True, "loud": 0.55, "layers": [
        {"wave": "saw", "hz": [41.2, 41.2], "gain": 0.5, "below": 260},
        {"wave": "saw", "hz": [43.9, 43.9], "gain": 0.5, "below": 260},
        {"wave": "sine", "hz": [58.3, 58.3], "gain": 0.6, "tremble": [0.43, 0.7]},
        {"wave": "noise", "gain": 1.6, "below": 220, "tremble": [0.29, 0.9]},
    ]},
    "awaken": {"long": 4.4, "loud": 0.9, "drive": 1.6, "layers": [
        {"wave": "saw", "hz": [73.4, 146.8], "long": 2.7, "gain": 0.35, "grow": 2.6, "below": 1400},
        {"wave": "saw", "hz": [77.8, 164.8], "long": 2.7, "gain": 0.35, "grow": 2.6, "below": 1400},
        {"wave": "saw", "hz": [103.8, 233.1], "long": 2.7, "gain": 0.3, "grow": 2.6, "below": 1800},
        {"wave": "noise", "long": 2.7, "gain": 0.7, "grow": 2.6, "below": 2600, "above": 300},
        {"wave": "sine", "hz": [78, 26], "at": 2.7, "long": 1.7, "gain": 1.3, "fall": 2.2},
        {"wave": "noise", "at": 2.7, "long": 0.9, "gain": 0.9, "fall": 4, "below": 1500},
        {"wave": "sine", "hz": [622, 587], "at": 2.7, "long": 1.5, "gain": 0.45, "fall": 2.6, "metal": [1.41, 5]},
    ]},
    "scream": {"long": 1.3, "loud": 0.8, "drive": 2.0, "layers": [
        {"wave": "sine", "hz": [830, 466], "gain": 0.6, "grow": 0.05, "fall": 2, "metal": [1.41, 6], "tremble": [27, 0.6]},
        {"wave": "saw", "hz": [932, 494], "gain": 0.25, "grow": 0.05, "fall": 2, "below": 3500},
        {"wave": "noise", "gain": 0.5, "grow": 0.04, "fall": 3, "below": 4200, "above": 900},
    ]},
    "whisper": {"long": 2.6, "loud": 0.5, "layers": [
        {"wave": "noise", "gain": 1.0, "grow": 0.4, "fall": 1.2, "below": 3600, "above": 1100, "tremble": [5.3, 1.0]},
        {"wave": "noise", "gain": 0.8, "grow": 0.7, "fall": 1.2, "below": 1900, "above": 600, "tremble": [3.1, 1.0]},
    ]},
    "beat": {"long": 0.42, "loud": 0.75, "layers": [
        {"wave": "sine", "hz": [66, 38], "long": 0.2, "gain": 1.0, "fall": 3},
        {"wave": "sine", "hz": [58, 34], "at": 0.17, "long": 0.24, "gain": 0.75, "fall": 3},
    ]},
    "shot": {"long": 0.16, "loud": 0.32, "layers": [{"wave": "saw", "hz": [1250, 210], "gain": 1, "fall": 2, "below": 4000}]},
    "spit": {"long": 0.34, "loud": 0.32, "layers": [
        {"wave": "sine", "hz": [320, 85], "gain": 1, "fall": 2, "metal": [0.5, 3]},
    ]},
    "boom": {"long": 0.5, "loud": 0.6, "drive": 1.5, "layers": [
        {"wave": "noise", "gain": 1.0, "fall": 4, "below": 1700},
        {"wave": "sine", "hz": [170, 38], "gain": 0.8, "fall": 3},
        {"wave": "sine", "hz": [700, 240], "long": 0.25, "gain": 0.35, "fall": 2, "metal": [1.7, 4]},
    ]},
    "clang": {"long": 0.4, "loud": 0.35, "layers": [{"wave": "sine", "hz": [980, 940], "gain": 1, "fall": 5, "metal": [2.76, 2]}]},
    "hurt": {"long": 1.1, "loud": 0.9, "drive": 2.2, "layers": [
        {"wave": "noise", "gain": 1.0, "fall": 3, "below": 900},
        {"wave": "saw", "hz": [116, 29], "gain": 0.7, "fall": 2, "below": 900},
        {"wave": "sine", "hz": [415, 311], "long": 0.7, "gain": 0.5, "fall": 2, "metal": [1.41, 5]},
    ]},
    "charge": {"long": 1.15, "loud": 0.45, "layers": [
        {"wave": "sine", "hz": [140, 880], "gain": 0.7, "grow": 1.1, "tremble": [15, 0.6]},
        {"wave": "sine", "hz": [148, 932], "gain": 0.5, "grow": 1.1, "metal": [1.41, 1.5]},
    ]},
    "beam": {"long": 0.8, "loud": 0.8, "drive": 2.4, "layers": [
        {"wave": "saw", "hz": [92, 61], "gain": 0.8, "fall": 1.3},
        {"wave": "saw", "hz": [97, 65], "gain": 0.8, "fall": 1.3},
        {"wave": "noise", "gain": 0.6, "fall": 2, "below": 3000},
    ]},
    "won": {"long": 2.6, "loud": 0.7, "drive": 1.4, "layers": [
        {"wave": "sine", "hz": [620, 30], "gain": 0.7, "fall": 1, "metal": [1.41, 4]},
        {"wave": "saw", "hz": [310, 24], "gain": 0.4, "fall": 1, "below": 1200},
        {"wave": "noise", "gain": 0.4, "fall": 2, "below": 800},
    ]},
    "lost": {"long": 3.2, "loud": 0.9, "drive": 2.0, "layers": [
        {"wave": "saw", "hz": [65.4, 49], "gain": 0.5, "grow": 0.1, "fall": 1, "below": 700, "tremble": [6.5, 0.5]},
        {"wave": "saw", "hz": [69.3, 46.2], "gain": 0.5, "grow": 0.1, "fall": 1, "below": 700, "tremble": [7.1, 0.5]},
        {"wave": "saw", "hz": [92.5, 65.4], "gain": 0.4, "grow": 0.1, "fall": 1, "below": 900},
        {"wave": "noise", "gain": 0.7, "grow": 0.2, "fall": 1.4, "below": 1300, "above": 200, "tremble": [6.5, 0.8]},
    ]},
}  # fmt: skip


def _low(sound: np.ndarray, hertz: float) -> np.ndarray:
    """Take away what is above a frequency, softly."""
    spectrum = np.fft.rfft(sound)
    times = np.fft.rfftfreq(len(sound), 1 / RATE) / hertz
    return np.fft.irfft(spectrum / np.sqrt(1 + times**4), len(sound))


def make(name: str) -> np.ndarray:
    """One sound, from -1 to 1."""
    return render(RECIPES[name], len(name))


def render(recipe: dict, seed: int) -> np.ndarray:
    seam = 0.6 if recipe.get("loop") else 0.0
    total = np.zeros(round((recipe["long"] + seam) * RATE))
    chance = np.random.default_rng(seed)
    for layer in recipe["layers"]:
        start = round(layer.get("at", 0) * RATE)
        count = min(len(total) - start, round((layer.get("long", recipe["long"]) + seam) * RATE))
        time = np.arange(count) / RATE
        part = time / (count / RATE)
        if layer["wave"] == "noise":
            sound = chance.uniform(-1, 1, count)
        else:
            first, last = layer["hz"]
            turns = np.cumsum(first * (last / first) ** part) / RATE
            if metal := layer.get("metal"):
                turns = turns + metal[1] * (1 - part) * np.sin(2 * np.pi * turns * metal[0]) / (2 * np.pi)
            sound = np.sin(2 * np.pi * turns) if layer["wave"] == "sine" else 2 * (turns % 1) - 1
        if "below" in layer:
            sound = _low(sound, layer["below"])
        if "above" in layer:
            sound = sound - _low(sound, layer["above"])
        if tremble := layer.get("tremble"):
            sound = sound * (1 - tremble[1] * (0.5 + 0.5 * np.cos(2 * np.pi * tremble[0] * time)))
        if grow := layer.get("grow"):
            sound = sound * np.minimum(1, time / grow) ** 2
        if fall := layer.get("fall"):
            sound = sound * (1 - part) ** fall
        if not seam:  # Without a click at the borders.
            sound = sound * np.minimum(1, np.minimum(time, time[::-1]) / 0.004)
        total[start : start + count] += sound * layer["gain"]
    if seam:
        edge = round(seam * RATE)
        mix = np.linspace(0, 1, edge)
        total[:edge] = total[:edge] * mix + total[-edge:] * (1 - mix)
        total = total[:-edge]
    if drive := recipe.get("drive"):
        total = np.tanh(total * drive)
    return total / max(1e-6, np.abs(total).max()) * recipe["loud"]


def write_all(folder: Path) -> dict[str, Path]:
    files = {}
    for name in RECIPES:
        files[name] = folder / f"{name}.wav"
        with wave.open(str(files[name]), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(RATE)
            out.writeframes((make(name) * 32767).astype("<i2").tobytes())
    return files
