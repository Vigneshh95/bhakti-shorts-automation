"""The sound of an epic story: score, places and drums under the acted voices.

Everything is synthesised here from scratch (like shorts/effects/drone.py): no recordings, no models,
so no licence and no copyright claim, and each story gets its own music. All moods share one tonic,
so one flows into the next.

The script's plan, per scene: "mood" (which music), "ambience" (the place), "hit" + "hit_line" (one
drum / bell / thunder just before that line). mix() lays them under the voice: the music sinks when
someone speaks and swells between lines, places crossfade, the voice gets a little of the hall."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.ndimage import maximum_filter1d, uniform_filter1d
from scipy.signal import butter, fftconvolve, lfilter, sosfilt

from . import places

SR = 48000
SA = 147.0                                         # the tonic of every cue (D)
MOODS = ["mystery", "peace", "tension", "sorrow", "awe", "wrath", "silence"]
AMBIENCES = ["none", "forest_day", "night", "wind", "river", "sea", "rain", "fire", "hall"]
HITS = ["none", "drum", "thunder", "bell", "gong", "whoosh", "heartbeat", "riser", "conch", "udukkai"]
# semitones of each mood's raga: Bhairav, Mohanam, Subhapantuvarali, Sivaranjani, Hamsadhwani, Bhairavi
RAGA = {"mystery": [0, 1, 4, 5, 7, 8, 11], "peace": [0, 2, 4, 7, 9], "tension": [0, 1, 3, 6, 7, 8, 11],
        "sorrow": [0, 2, 3, 7, 9], "awe": [0, 2, 4, 7, 11], "wrath": [0, 1, 3, 5, 7, 8, 10]}


def hz(semitones: float) -> float:
    return SA * 2 ** (semitones / 12)


def band(x: np.ndarray, lo: float | None, hi: float | None, order: int = 2) -> np.ndarray:
    if lo and hi:
        sos = butter(order, [lo, hi], "bandpass", fs=SR, output="sos")
    else:
        sos = butter(order, lo or hi, "highpass" if lo else "lowpass", fs=SR, output="sos")
    return sosfilt(sos, x, axis=0).astype(np.float32)


def noise(n: int, rng) -> np.ndarray:
    return rng.standard_normal(n).astype(np.float32)


def add(buf: np.ndarray, at: float, x: np.ndarray, gain: float = 1.0, pan: float = 0.5) -> None:
    """Adds a mono sound into a stereo buffer at a time (seconds), clipped to the buffer."""
    i = int(at * SR)
    if i < 0:
        x, i = x[-i:], 0
    x = x[:max(0, len(buf) - i)]
    buf[i:i + len(x), 0] += x * gain * np.cos(pan * np.pi / 2)
    buf[i:i + len(x), 1] += x * gain * np.sin(pan * np.pi / 2)


def reverb(x: np.ndarray, seconds: float, wet: float, seed: int = 5, dark: float = 5000) -> np.ndarray:
    """A hall made of decaying noise."""
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    t = np.arange(n) / SR
    out = x.copy()
    for ch in range(2):
        ir = band(noise(n, rng) * np.exp(-6.9 * t / seconds).astype(np.float32), 120, dark)
        ir[:int(0.018 * SR)] = 0
        ir /= np.sqrt(np.sum(ir ** 2))
        out[:, ch] = (1 - wet * 0.4) * x[:, ch] + wet * fftconvolve(x[:, ch], ir)[:len(x)]
    return out


# --- instruments -----------------------------------------------------------------------------
def flute(notes: list[tuple[float, float]], rng) -> np.ndarray:
    """A bansuri phrase, (semitones, seconds) per note, in one breath: glides, late vibrato, air."""
    f = np.concatenate([np.full(int(d * SR), hz(s)) for s, d in notes])
    glide = int(0.09 * SR)
    f = uniform_filter1d(np.pad(f, glide, mode="edge"), glide)[glide:-glide]
    n = len(f)
    t = np.arange(n) / SR
    into = np.concatenate([np.arange(int(d * SR)) / SR for _, d in notes])   # time since each note began
    f = f * (1 + 0.006 * np.clip((into - 0.45) / 0.8, 0, 1) * np.sin(2 * np.pi * 5.1 * t))
    ph = 2 * np.pi * np.cumsum(f) / SR
    tone = np.sin(ph) + 0.42 * np.sin(2 * ph + 0.4) + 0.20 * np.sin(3 * ph) + 0.07 * np.sin(4 * ph) + 0.03 * np.sin(5 * ph)
    swell = 0.72 + 0.28 * np.sin(2 * np.pi * 0.21 * t + rng.uniform(0, 6))
    tremble = 1 + 0.10 * np.clip((into - .5) / .8, 0, 1) * np.sin(2 * np.pi * 5.1 * t + 1)
    breath = band(noise(n, rng), 900, 4200) * (0.13 + 0.45 * np.exp(-into / 0.035))
    env = np.minimum(1, t / 0.09) * np.minimum(1, (t[-1] - t) / 0.5)
    dip = 1 - 0.35 * np.exp(-into / 0.04)
    return ((tone * swell * tremble * dip + breath) * env).astype(np.float32)


def veena(semi: float, seconds: float, rng, bright: float = 1.0) -> np.ndarray:
    """A plucked string (Karplus-Strong): a burst of noise circling a delay line, with a wooden body."""
    n = int(seconds * SR)
    period = SR / hz(semi) - 0.5
    N, frac = int(period), period - int(period)
    burst = np.zeros(n, np.float32)
    burst[:N] = band(rng.uniform(-1, 1, N).astype(np.float32), None, 3800 * bright)
    k = int(N * 0.18)                                        # plucked near the bridge: a hollow in the tone
    burst[k:] -= 0.7 * burst[:-k]
    loss = 0.5 ** (1 / (hz(semi) * 1.1)) ** 1.0              # rings for some seconds, less when high
    a = np.zeros(N + 3)
    a[0] = 1
    a[N] -= loss * .5 * (1 - frac)
    a[N + 1] -= loss * .5
    a[N + 2] -= loss * .5 * frac
    out = lfilter([1.0], a, burst)
    out = out + 0.8 * band(out, 180, 420) + 0.35 * band(out, 700, 1500)
    t = np.arange(n) / SR
    out = out * np.minimum(1, (t[-1] - t) / 0.3)
    return (out / (np.max(np.abs(out)) or 1)).astype(np.float32)


def strings(semis: list[float], seconds: float, rng, attack: float = 1.6, cutoff: float = 1400) -> np.ndarray:
    """A bowed section: several detuned players per note. Stereo."""
    n = int(seconds * SR)
    t = np.arange(n) / SR
    out = np.zeros((n, 2), np.float32)
    for s in semis:
        for p in range(6):
            f = hz(s) * (1 + rng.normal(0, 0.0022)) * (1 + 0.0025 * np.sin(2 * np.pi * rng.uniform(4.6, 5.8) * t + rng.uniform(0, 6)))
            ph = np.cumsum(f) / SR + rng.uniform()
            saw = (2 * (ph % 1) - 1).astype(np.float32)
            pan = rng.uniform(0.1, 0.9)
            out[:, 0] += saw * np.cos(pan * np.pi / 2)
            out[:, 1] += saw * np.sin(pan * np.pi / 2)
    env = np.minimum(1, t / attack) * np.minimum(1, (t[-1] - t) / min(attack, seconds / 2))
    return band(out, 130, cutoff) * (env ** 1.3)[:, None].astype(np.float32) / (len(semis) * 3)


def drum(kind: str, rng) -> np.ndarray:
    """war (deep), dhol (mid), tak (sharp rim), soft (hand drum)."""
    f0, f1, sec, nz, hi = {"war": (120, 52, 1.4, 1.0, 2400), "dhol": (210, 105, 0.5, 1.1, 3600),
                           "tak": (420, 330, 0.16, 1.0, 5200), "soft": (240, 160, 0.4, 0.6, 3000)}[kind]
    n = int(sec * SR)
    t = np.arange(n) / SR
    f = f1 + (f0 - f1) * np.exp(-t / 0.045)
    body = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / (sec / 4.5))
    skin = band(noise(n, rng), 120, hi) * np.exp(-t / 0.03) * nz
    return np.tanh((body + skin) * 1.4).astype(np.float32) * min(1.0, rng.uniform(0.9, 1.05))


def bell(f: float, seconds: float, rng, partials=((0.5, .5), (1, 1), (1.19, .6), (1.56, .4), (2, .5), (2.74, .3), (3.8, .15), (5.2, .08))):
    t = np.arange(int(seconds * SR)) / SR
    out = sum(a * np.sin(2 * np.pi * f * r * t + rng.uniform(0, 6)) * np.exp(-t * (2.2 + 2.2 * r) / seconds * 1.6) for r, a in partials)
    return (out * np.minimum(1, t / 0.003) * np.minimum(1, (t[-1] - t) / 0.1)).astype(np.float32)


# --- the music -------------------------------------------------------------------------------
def phrase(raga: list[int], rng, slow: float, start: int | None = None) -> list[tuple[float, float]]:
    """A short melodic line that walks the raga by steps and comes to rest on Sa or Pa."""
    ladder = [r + 12 * o for o in (0, 1) for r in raga] + [24]
    i = start if start is not None else int(rng.integers(len(raga) // 2, len(raga) + 2))
    out = []
    for _ in range(int(rng.integers(3, 6))):
        if rng.random() < 0.45 and i + 1 < len(ladder):       # a grace note from above
            out.append((ladder[i + 1], 0.11))
        out.append((ladder[i], slow * float(rng.choice([0.5, 0.75, 1.0, 1.5]))))
        i = int(np.clip(i + rng.choice([-2, -1, -1, 1, 1, 2]), 0, len(ladder) - 1))
    rest = min((s for s in ladder if s % 12 in (0, 7)), key=lambda s: abs(s - out[-1][0]))
    return [*out, (rest, slow * 2.4)]


def drone(seconds: float, rng) -> np.ndarray:
    buf = np.zeros((int(seconds * SR), 2), np.float32)
    at, k = 0.0, 0
    while at < seconds:
        add(buf, at, veena([-5, 0, 0, -12][k % 4], 5.0, rng, 0.7), 0.10, 0.35 + 0.1 * (k % 4))
        at, k = at + 0.95, k + 1
    return buf


TRACKS = Path(__file__).resolve().parents[1] / ".cache" / "assets_repo" / "epic_music"   # <mood>_1.ogg ... (private repo)


def recorded(mood: str, seconds: float, seed: int) -> np.ndarray | None:
    """The mood's composed track (ACE-Step, Apache-2.0), looped with long crossfades; None without one."""
    files = sorted(TRACKS.glob(f"{mood}.*")) or sorted(TRACKS.glob(f"{mood}_*.*"))      # "hiding_2" itself, or any "hiding"
    if not files:
        return None
    x, sr = sf.read(files[seed % len(files)], dtype="float32", always_2d=True)
    if sr != SR:
        from scipy.signal import resample_poly

        x = resample_poly(x, SR, sr, axis=0).astype(np.float32)
    x = np.repeat(x[:, :1], 2, axis=1) if x.shape[1] == 1 else x[:, :2]
    n = int(seconds * SR)                                        # the files close on themselves: end to end, no fades
    out = np.tile(x, (n // len(x) + 1, 1))[:n]
    return np.tanh(out * (0.126 / (float(np.sqrt(np.mean(x ** 2))) or 1.0)))


# The epics' music by what HAPPENS (24 Dec 2026: one piece for each mood looped under everything, and the
# owner heard "piano, never in context"). Loudness of each in dB against the others; "none" = only the place.
CUES = {"none": 0, "hermitage": -0.5, "chase": 3, "hiding": -1, "interrogation": -4.5, "arrest": 0.5, "royal_judgment": -1.5,
        "lonely_grief": 1, "miracle": 1, "forgiveness": 0, "painful_journey": -1.5, "yama_court": -2, "childhood": 0.5,
        "curse": 3, "solemn_law": -1, "wise_ending": 0, "hero_motif": 1.5}
SUDDEN_END = {"curse", "chase", "childhood", "royal_judgment"}      # cut off, so that the silence after them is heard


def by_mood(scenes: list[dict], bounds: list[float]) -> list[tuple]:
    """The music of a script without cues: one piece for each run of scenes in one mood."""
    return [(m, m, bounds[a], bounds[b]) for m, a, b in runs([s.get("mood", "peace") for s in scenes])]


def by_event(scenes: list[dict], bounds: list[float], starts: list[list[float]]) -> list[tuple] | None:
    """[(cue, mood, from, to)] from each scene's "music": [{"line", "cue"}]; None when the script has none.
    A piece that goes on in the next scene is not begun again."""
    if not any(s.get("music") for s in scenes):
        return None
    out = []
    for i, s in enumerate(scenes):
        for m in sorted(s.get("music") or [{"line": 1, "cue": "none"}], key=lambda m: m["line"]):
            at = bounds[i] if m["line"] <= 1 else starts[i][min(m["line"], len(starts[i])) - 1] - .2
            if not out or out[-1][0] != m["cue"]:
                out.append((m["cue"], s.get("mood", "peace"), at))
    return [(c, m, a, out[k + 1][2] if k + 1 < len(out) else bounds[-1]) for k, (c, m, a) in enumerate(out)]


def cue(mood: str, seconds: float, seed: int, name: str = "") -> np.ndarray:
    """Stereo music of a mood, any length (level about -18 dBFS RMS): its composed track, else synthesised."""
    track = next((t for t in (recorded(n, seconds, seed) for n in (name, mood) if n and n != "silence") if t is not None),
                 None) if seconds >= 1 else None
    if track is not None:
        return track
    n = int(seconds * SR)
    buf = np.zeros((n, 2), np.float32)
    if mood == "silence" or n < SR:
        return buf
    rng = np.random.default_rng(seed)
    raga = RAGA[mood]
    if mood in ("mystery", "peace", "sorrow", "awe"):
        buf += drone(seconds, rng) * {"mystery": 0.8, "peace": 1.0, "sorrow": 0.7, "awe": 0.7}[mood]
    # the bed of strings: long chords from the raga
    # (open fifths with one colour note: the melody can rest on any note of the raga above them)
    chords = {"mystery": [[0, 7], [1, 8]], "peace": [[0, 7], [0, 4, 7]], "tension": [[0, 12], [1, 13]],
              "sorrow": [[0, 7], [3, 7], [0, 7, 12]], "awe": [[0, 7, 12], [4, 7, 12], [2, 7, 14]],
              "wrath": [[0, 7, 12], [1, 8, 13], [-2, 5, 10]]}[mood]
    length = {"tension": 6.0, "wrath": 5.4}.get(mood, 9.0)
    at, k = 0.0, 0
    while at < seconds:
        pad = strings(chords[k % len(chords)], length + 3.0, rng, 0.5 if mood == "wrath" else 2.2,
                      {"mystery": 1500, "tension": 2200, "wrath": 2600, "awe": 3200}.get(mood, 1900))
        i = int(at * SR)
        pad = pad[:n - i]
        buf[i:i + len(pad)] += pad * {"mystery": .13, "peace": .07, "tension": .10, "sorrow": .13, "awe": .22, "wrath": .22}[mood] * (0.6 + 0.4 * np.sin(k * 1.9))
        at, k = at + length, k + 1
    # the melody: bansuri, answered by the veena
    if mood in ("mystery", "peace", "sorrow", "awe"):
        slow = {"mystery": 1.0, "peace": 0.8, "sorrow": 1.05, "awe": 0.9}[mood]
        at, turn = rng.uniform(0.8, 2.0), 0
        while at < seconds - 3:
            p = phrase(raga, rng, slow)
            length = sum(d for _, d in p)
            if turn % 3 != 2:
                add(buf, at, flute(p, rng), 0.15 if mood != "mystery" else 0.12, 0.42)
            else:
                b = at
                for s, d in p:
                    add(buf, b, veena(s, 3.5, rng, 1.2), 0.34, 0.62)
                    if rng.random() < .3:
                        add(buf, b + .13, veena(s, 2.0, rng, 1.0), 0.18, 0.62)
                    b += d * 0.8
            at, turn = at + length + rng.uniform(1.2, 3.2), turn + 1
    if mood in ("peace", "awe"):
        for at in np.arange(rng.uniform(2, 5), seconds, 11.0):
            add(buf, at, bell(hz(24), 5, rng), 0.035, rng.uniform(0.2, 0.8))
    if mood == "awe":
        for at in np.arange(4.5, seconds, 9.0):
            add(buf, at, drum("war", rng), 0.40)
    # the pulse
    if mood in ("tension", "wrath"):
        beat = 60 / (96 if mood == "tension" else 88)
        pattern = [("war", 0, .55), ("soft", .5, .3), ("soft", 1.0, .4), ("tak", 1.5, .10), ("dhol", 2.0, .35), ("soft", 2.75, .3),
                   ("soft", 3.0, .4), ("tak", 3.5, .12)] if mood == "tension" else \
                  [("war", 0, .95), ("dhol", .75, .5), ("tak", 1, .22), ("dhol", 1.5, .55), ("war", 2, .85), ("tak", 2.5, .22),
                   ("tak", 2.75, .2), ("dhol", 3, .6), ("dhol", 3.25, .4), ("dhol", 3.5, .55), ("tak", 3.75, .25)]
        for bar in np.arange(0, seconds, 4 * beat):
            rise = 0.55 + 0.45 * (int(round(bar / (4 * beat))) % 8) / 7
            for kind, b, g in pattern:
                g *= rise * (1.5 if mood == "tension" else 1.3)
                if rng.random() < (0.93 if kind in ("war", "dhol") else 0.5 + 0.45 * rise):
                    add(buf, bar + b * beat + rng.normal(0, 0.006), drum(kind, rng), g * rng.uniform(.8, 1.05), {"tak": .7, "dhol": .38}.get(kind, .5))
        for at in np.arange(0, seconds, beat / 2):                # short low bows keep it moving
            s = strings([[0, 0, 0, raga[1], 0, 0, raga[2], raga[1]][int(at / (beat * 4)) % 8]], beat * 0.42, rng, 0.02, 2600)
            i = int(at * SR)
            s = s[:n - i]
            buf[i:i + len(s)] += s * (0.42 if int(round(at / (beat / 2))) % 4 == 0 else 0.24)
    buf = band(buf, 45, None)
    buf = reverb(buf, 2.8 if mood in ("awe", "mystery") else 2.0, 0.30, seed, 6500)
    rms = float(np.sqrt(np.mean(buf ** 2))) or 1.0
    return np.tanh(buf * (0.126 / rms) * 1.1) / 1.1


# --- places and strokes ----------------------------------------------------------------------
def slow_wave(n: int, rng, period: float) -> np.ndarray:
    pts = rng.uniform(0, 1, int(n / SR / period) + 4)
    return np.interp(np.arange(n) / SR / period, np.arange(len(pts)), pts).astype(np.float32)


def ambience(kind: str, seconds: float, seed: int) -> np.ndarray:
    n = int(seconds * SR)
    rng = np.random.default_rng(seed)
    out = np.zeros((n, 2), np.float32)
    if kind == "none":
        return out
    if kind in places.LEVEL:                                   # the better places (stories/places.py)
        return places.ambience(kind, seconds, seed)
    for ch in range(2):
        if kind in ("wind", "forest_day", "night", "hall"):
            w = band(noise(n, rng), 90, {"wind": 700, "hall": 260}.get(kind, 480))
            out[:, ch] += w * (0.25 + slow_wave(n, rng, 2.3)) * {"wind": .75, "forest_day": .22, "night": .16, "hall": .55}[kind]
        if kind in ("river", "sea", "rain"):
            swell = {"river": 0.75 + 0.25 * slow_wave(n, rng, .5), "rain": 1.0,
                     "sea": 0.15 + 0.85 * (0.5 + 0.5 * np.sin(2 * np.pi * np.arange(n) / SR / 7.5 + ch * .5)) ** 2}[kind]
            lo, hi = {"river": (350, 2600), "sea": (120, 1800), "rain": (1200, 8000)}[kind]
            out[:, ch] += band(noise(n, rng), lo, hi) * swell * 0.32
        if kind == "fire":
            out[:, ch] += band(noise(n, rng), 60, 400) * (0.5 + slow_wave(n, rng, .35)) * 0.45
    if kind == "forest_day":                                   # birds: quick falling and rising whistles
        for at in np.cumsum(rng.uniform(1.2, 4.5, int(seconds))):
            f0, reps, pan = rng.uniform(2200, 4200), int(rng.integers(2, 6)), rng.uniform(0.05, 0.95)
            for r in range(reps):
                t = np.arange(int(rng.uniform(.06, .13) * SR)) / SR
                f = f0 * (1 + rng.uniform(-.25, .25) * t / t[-1])
                add(out, at + r * 0.17, np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * t / t[-1]) ** 2, 0.035, pan)
    if kind == "night":                                        # crickets
        t = np.arange(n) / SR
        for f, rate, pan in ((4100, 3.1, .15), (4550, 2.6, .85), (3800, 2.2, .5)):
            chirp = np.sin(2 * np.pi * f * t) * (np.sin(2 * np.pi * 26 * t) > 0) * (np.sin(2 * np.pi * rate * .5 * t + pan * 9) > .35)
            add(out, 0, band(chirp.astype(np.float32), 2500, 7000), 0.022, pan)
    if kind == "fire":
        for at in np.cumsum(rng.exponential(0.16, int(seconds * 6))):
            t = np.arange(int(.02 * SR)) / SR
            add(out, at, noise(len(t), rng) * np.exp(-t / .003).astype(np.float32), rng.uniform(.03, .16), rng.uniform(.2, .8))
    return out


def stroke(kind: str, seed: int) -> tuple[np.ndarray, float]:
    """(stereo sound, seconds of it that come before the moment it marks)."""
    if kind in ("bell", "conch", "udukkai"):
        return places.stroke(kind, seed)
    rng = np.random.default_rng(seed)
    buf, before = np.zeros((int(7 * SR), 2), np.float32), 0.0
    if kind == "drum":
        for at, g in ((0, 1.0), (0.42, 0.45)):
            add(buf, at, drum("war", rng), g)
    elif kind == "gong":
        add(buf, 0, bell(72, 6.5, rng, ((1, 1), (1.48, .8), (2.09, .7), (2.56, .5), (3.4, .4), (4.7, .25), (6.3, .15))), 0.5)
        add(buf, 0, drum("war", rng), 0.5)
    elif kind == "bell":
        for at in (0, 1.1):
            add(buf, at, bell(hz(19), 5, rng), 0.22 * (1 - .3 * at), 0.45)
    elif kind == "thunder":
        n = int(5 * SR)
        t = np.arange(n) / SR
        roll = band(noise(n, rng), 30, 240) * np.exp(-t / 1.3) * (0.6 + slow_wave(n, rng, .12)) * 5
        crack = band(noise(n, rng), 300, 5000) * np.exp(-t / .12) * 1.1
        add(buf, 0, np.tanh(roll + crack).astype(np.float32), 0.9)
    elif kind == "heartbeat":
        for b in range(4):
            for at, g in ((b * .95, .9), (b * .95 + .26, .6)):
                add(buf, at, band(drum("war", rng), None, 110), g)
    elif kind in ("whoosh", "riser"):
        before = 1.0 if kind == "whoosh" else 3.0
        n = int((before + .5) * SR)
        t = np.arange(n) / SR
        shape = np.clip(t / before, 0, 1) ** 2.5 * np.clip((before + .5 - t) / .5, 0, 1)
        add(buf, 0, band(noise(n, rng), 250, 2600) * shape.astype(np.float32), 0.55)
        if kind == "riser":
            f = hz(-12) * 2 ** (t / before)
            add(buf, 0, (np.sin(2 * np.pi * np.cumsum(f) / SR) * shape).astype(np.float32), 0.25)
    if kind in ("drum", "gong", "heartbeat"):      # a phone plays nothing below 200 Hz (the heartbeat lost 30 dB there): overtones carry the blow
        low = np.abs(buf).max() or 1.0
        over = band(np.tanh(buf / low * 6).astype(np.float32), 200, 900)
        buf = buf + over * (low * {"heartbeat": .40, "drum": .30, "gong": .15}[kind] / (np.abs(over).max() or 1.0))
    return reverb(buf, 2.6, 0.35, seed, 3500), before


# --- the mix ---------------------------------------------------------------------------------
def gate(n: int, start: float, end: float, fade: float) -> np.ndarray:
    t = np.arange(n) / SR
    return (np.clip((t - start) / fade + .5, 0, 1) * np.clip((end - t) / fade + .5, 0, 1)).astype(np.float32)


def runs(values: list[str]) -> list[tuple[str, int, int]]:
    """Neighbouring scenes with the same value: (value, first scene, one past the last)."""
    out = []
    for i, v in enumerate(values):
        if out and out[-1][0] == v:
            out[-1] = (v, out[-1][1], i + 1)
        else:
            out.append((v, i, i + 1))
    return out


def db(x: float) -> float:
    return 10 ** (x / 20)


def even(voice: np.ndarray, target: float = -17.0) -> np.ndarray:
    """Every spoken phrase brought near one loudness: a whispered line was 5-12 dB below the rest and could not be
    understood (the owner, 26 Dec 2026). A sixth of the difference stays, so a whisper still sounds like one."""
    hop = SR // 100
    n = len(voice) // hop
    if n < 50:
        return voice
    rms = np.sqrt((voice[:n * hop].mean(axis=1).reshape(n, hop) ** 2).mean(axis=1) + 1e-12)
    top = np.percentile(rms[rms > db(-45)], 80) if (rms > db(-45)).any() else 0.0
    if not top:
        return voice
    on = uniform_filter1d((rms > top * db(-26)).astype(np.float32), 25) > .02
    at, gain = [], []
    for a, b in np.flatnonzero(np.diff(np.r_[0, on.astype(int), 0])).reshape(-1, 2):
        said = rms[a:b][rms[a:b] > rms[a:b].max() * .18]
        if len(said) < 12:                       # a breath or a click is not a phrase
            continue
        level = 20 * np.log10(np.sqrt((said ** 2).mean()))
        g = float(np.clip((target - level) * .85, -4, 12))
        at += [a, max(a, b - 1)]
        gain += [g, g]
    if not at:
        return voice
    curve = uniform_filter1d(np.interp(np.arange(n), at, gain), 9)
    out = voice * (10 ** (np.interp(np.arange(len(voice)), np.arange(n) * hop + hop // 2, curve) / 20))[:, None].astype(np.float32)
    peak = np.abs(out).max(axis=1)
    return np.where((peak > .7)[:, None], np.sign(out) * (.7 + .25 * np.tanh((np.abs(out) - .7) / .25)), out).astype(np.float32)


def limit(x: np.ndarray, top: float) -> np.ndarray:
    """No peak above `top`: the level dips smoothly for some 10 ms around each one, so nothing is clipped."""
    step = SR // 1000
    n = -(-len(x) // step)
    peaks = np.maximum.reduceat(np.abs(x).max(axis=1), np.arange(0, len(x), step))
    gain = np.minimum(1, top / np.maximum(maximum_filter1d(peaks, 13), 1e-6))
    gain = uniform_filter1d(gain, 9)
    return (x * np.interp(np.arange(len(x)), np.arange(n) * step + step / 2, gain)[:, None]).astype(np.float32)


def mix(voice_path: Path, scenes: list[dict], bounds: list[float], hits: list[tuple[str, float]], seed: int, out: Path,
        swells: list[tuple[float, float]] = (), sections: list[tuple] | None = None) -> Path:
    """bounds: start of each scene plus the end. hits: (kind, time). swells: spans where the music
    comes to the front (the title)."""
    voice, sr = sf.read(voice_path, dtype="float32", always_2d=True)
    assert sr == SR, f"voice at {sr} Hz"
    voice = np.repeat(voice[:, :1], 2, axis=1) if voice.shape[1] == 1 else voice
    n = len(voice)
    level = np.sqrt(np.maximum(uniform_filter1d(voice.mean(axis=1) ** 2, int(.05 * SR)), 0))
    loud = np.percentile(level[level > db(-45)], 80) if (level > db(-45)).any() else 1.0
    voice = even(voice * (db(-17) / loud))
    level = np.sqrt(np.maximum(uniform_filter1d(voice.mean(axis=1) ** 2, int(.05 * SR)), 0))
    loud = db(-17)

    music, air = np.zeros((n, 2), np.float32), np.zeros((n, 2), np.float32)
    lead = {"wrath": 1.5, "tension": 0.0, "awe": 0.5, "mystery": 0.0, "peace": -0.5, "sorrow": 0.0}
    for k, (name, mood, begin, stop) in enumerate(sections or by_mood(scenes, bounds)):
        if name in ("silence", "none"):
            continue
        first, last = begin <= 0, stop >= bounds[-1] - .01
        start, end = max(0.0, begin - 1.5), min(n / SR, stop + 1.5)
        x, i = cue(mood, end - start, seed + 31 * k, name), int(start * SR)
        x = x[:n - i]
        g = gate(len(x), -9 if first else 1.5, 1e9 if last else len(x) / SR - (1.5 if name in SUDDEN_END else 2.2), .5 if name in SUDDEN_END else 2.6)
        music[i:i + len(x)] += x * g[:, None] * db(CUES[name.rsplit("_", 1)[0] if name[-1:].isdigit() else name] if sections else lead.get(mood, 0))
    for k, (kind, a, b) in enumerate(runs([s.get("ambience", "none") for s in scenes])):
        if kind == "none":
            continue
        start, end = max(0.0, bounds[a] - 1.0), min(n / SR, bounds[b] + 1.0)
        x, i = ambience(kind, end - start, seed + 17 * k), int(start * SR)
        x = x[:n - i]
        air[i:i + len(x)] += x * gate(len(x), 1.0 if a else -9, len(x) / SR - 1.0, 2.0)[:, None]

    # the music sinks under speech (slow to return, so it does not pump) and swells between lines
    speech = (level > loud * db(-26)).astype(np.float32)
    speech = uniform_filter1d(np.maximum.reduceat(speech, np.arange(0, n, 480)), 45)    # 100 a second, 0.45 s smooth
    duck = np.interp(np.arange(n), np.arange(len(speech)) * 480, 1 - np.clip(speech * 1.4, 0, 1)).astype(np.float32)
    front = np.zeros(n, np.float32)
    for a, b in swells:
        front = np.maximum(front, gate(n, a, b, .8))
    music *= (db(-16.5) + (db(-8.5) - db(-16.5)) * np.maximum(duck, 0) + front * (db(-1) - db(-8.5)))[:, None]
    air *= (db(-13) + (db(-8) - db(-13)) * duck)[:, None]

    strokes = np.zeros((n, 2), np.float32)
    for k, (kind, at) in enumerate(hits):
        if kind == "none":
            continue
        x, before = stroke(kind, seed + 7 * k)
        i = max(0, int((at - before) * SR))
        x = x[:n - i]
        strokes[i:i + len(x)] += x * db({"heartbeat": -9, "bell": -5, "conch": -8, "udukkai": -8, "whoosh": -9, "riser": -10}.get(kind, -6))

    strokes *= (.35 + .65 * duck)[:, None]       # a gong rang louder than the line it announced

    # great halls and the other world answer the voice
    big = np.zeros(n, np.float32)
    for i, s in enumerate(scenes):
        if s.get("ambience") in ("hall", "fire"):
            big = np.maximum(big, gate(n, bounds[i], bounds[i + 1], .6))
    wet = reverb(voice, 1.9, 1.0, 9, 4200) - voice * 0.6
    total = voice + wet * (0.05 + 0.11 * big)[:, None] + music + air + strokes
    # The few highest peaks are turned down to about -7 dB: the film is then raised to its loudness evenly. Before, loudnorm had no
    # room for that and rode the level all through the film instead, which made it flat (26 Dec 2026).
    total = limit(total, db(-7.2))
    sf.write(out, total.astype(np.float32), SR, subtype="FLOAT")
    return out
