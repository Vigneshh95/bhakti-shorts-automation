"""Better places and strokes for the epics, all computed (no recordings): drop-in for soundtrack.ambience / soundtrack.stroke.
ambience(kind, seconds, seed) -> stereo float32; stroke(kind, seed) -> (stereo, seconds before the marked moment).
python .cache/music4/places.py -> 60 s of each place and each stroke in .cache/music4/ambience/"""
import sys
from pathlib import Path
import numpy as np
from scipy.signal import butter, sosfilt, fftconvolve
from stories import carnatic as C
SR = 48000
LEVEL = {"forest_day": .030, "night": .028, "wind": .085, "river": .075, "sea": .085, "rain": .070, "fire": .060, "hall": .030}      # RMS


def filt(x, lo=None, hi=None, order=2): return C.filt(x, lo, hi, order).astype(np.float32)


def wander(n, rng, period, lo=0.0, hi=1.0):
    k = int(n / SR / period) + 4; x = np.arange(n) / SR / period; p = rng.uniform(lo, hi, k); i = x.astype(int); u = x - i; u = u * u * (3 - 2 * u)
    return (p[i] * (1 - u) + p[i + 1] * u).astype(np.float32)


def put(out, x, at, g, pan):
    i = int(at * SR); x = x[:max(0, len(out) - i)]
    out[i:i + len(x), 0] += x * g * np.cos(pan * np.pi / 2); out[i:i + len(x), 1] += x * g * np.sin(pan * np.pi / 2)


def air(x, seconds, wet, seed, lo=200, hi=6000):
    """The open air or the hall round a sound: long, thin, a little different in each ear."""
    rng = np.random.default_rng(seed); n = int(seconds * SR); t = np.arange(n) / SR; out = np.empty_like(x)
    for ch in range(2):
        ir = filt(rng.standard_normal(n) * np.exp(-6.9 * t / seconds), lo, hi); ir[:int(.012 * SR)] = 0; ir /= np.sqrt((ir ** 2).sum())
        out[:, ch] = x[:, ch] * (1 - wet * .5) + wet * fftconvolve(x[:, ch], ir)[:len(x)]
    return out


def whistle(points, amp, rng, second=.12):
    """A bird's note: pitch through (seconds, Hz) points, loudness through amp."""
    T = points[-1][0]; t = np.arange(int(T * SR)) / SR; f = np.interp(t, *zip(*points)); f = f * (1 + .006 * np.sin(2 * np.pi * 34 * t))
    ph = 2 * np.pi * np.cumsum(f) / SR; e = np.interp(t / T, np.linspace(0, 1, len(amp)), amp)
    return ((np.sin(ph) + second * np.sin(2 * ph)) * e).astype(np.float32)


def koel(rng):
    """The koel's rising ku-ooo, again and again, a little higher each time."""
    out, k = np.zeros(int(8 * SR), np.float32), int(rng.integers(3, 7)); f = rng.uniform(780, 900)
    for j in range(k):
        g = f * 1.035 ** j; w = np.concatenate([whistle([(0, g), (.10, g * 1.04)], (0, .6, .3), rng, .2), whistle([(0, g * 1.05), (.12, g * 1.12), (.38, g * 1.62), (.46, g * 1.55)], (0, .8, 1, .9, 0), rng, .2)])
        i = int(j * 1.05 * SR); out[i:i + len(w)] += w * (.5 + .5 * j / k)
    return out


def bulbul(rng):
    out = []
    for _ in range(int(rng.integers(3, 6))): f = rng.uniform(1700, 2700); d = rng.uniform(.07, .16); out += [whistle([(0, f), (d * .5, f * rng.uniform(1.1, 1.35)), (d, f * rng.uniform(.8, 1.1))], (0, 1, .8, 0), rng, .25), np.zeros(int(rng.uniform(.03, .09) * SR), np.float32)]
    return np.concatenate(out)


def sunbird(rng):
    f, d = rng.uniform(4200, 5600), rng.uniform(.045, .07); k = int(rng.integers(4, 12))
    return np.concatenate([np.concatenate([whistle([(0, f * 1.1), (d, f * .85)], (0, 1, .4, 0), rng, .05), np.zeros(int(.075 * SR), np.float32)]) for _ in range(k)])


def dove(rng):
    out = []
    for d in (.28, .16, .16, .42): out += [whistle([(0, 430), (d * .4, 475), (d, 440)], (0, 1, .8, 0), rng, .06), np.zeros(int(.09 * SR), np.float32)]
    return np.concatenate(out)


def cricket(rng, n, f, rate, pulses):
    """One field cricket: groups of pulses, never quite regular."""
    y = np.zeros(n, np.float32); at = rng.uniform(0, 1.5); w = np.sin(np.pi * np.arange(int(.016 * SR)) / (.016 * SR)) ** 1.5; t = np.arange(len(w)) / SR
    while at < n / SR - 1:
        if rng.random() < .04: at += rng.uniform(1.5, 5)
        for k in range(pulses):
            i = int((at + k * .031) * SR); m = min(len(w), n - i)
            if m <= 0: break
            y[i:i + m] += (w * np.sin(2 * np.pi * f * (1 + rng.normal(0, .002)) * t))[:m] * (.6 + .4 * k / pulses)
        at += rate * rng.normal(1, .05)
    return y


def bubbles(n, rng, per_second, lo, hi):
    """Running water: thousands of small ringing bubbles, the big ones slow and low."""
    y = np.zeros(n, np.float32)
    for at in np.cumsum(rng.exponential(1 / per_second, int(n / SR * per_second * 1.1))):
        f = lo * (hi / lo) ** rng.random() ** 1.4; d = 14.0 / f * rng.uniform(.6, 1.3); t = np.arange(int(min(.16, 5 * d) * SR)) / SR; i = int(at * SR)
        if i + len(t) >= n: continue
        y[i:i + len(t)] += np.sin(2 * np.pi * f * t * (1 + rng.uniform(0, 1.8) * t)) * np.exp(-t / d) * rng.exponential(1) * (500 / f) ** .6 * np.minimum(1, t / .0015)
    return y


def ambience(kind, seconds, seed):
    n = int(seconds * SR); rng = np.random.default_rng(seed); out = np.zeros((n, 2), np.float32)
    if kind == "none" or n < SR // 4: return out
    N = lambda: rng.standard_normal(n).astype(np.float32)
    if kind == "wind":
        gust = wander(n, rng, 3.1) * wander(n, rng, .9, .6, 1) + .12
        for ch in range(2):
            g = gust * wander(n, rng, 1.3, .7, 1); x = N()
            out[:, ch] = filt(x, 150, 420) * g * .7 + filt(x, 420, 1100) * g ** 2 * 1.2 + filt(N(), 1800, 7000) * g ** 2 * .42           # body, howl, dry grass
    elif kind in ("forest_day", "night"):
        breeze = wander(n, rng, 4.0) ** 2
        for ch in range(2): out[:, ch] = filt(N(), 160, 520) * ((.10 + .20 * breeze) if kind == "forest_day" else (.02 + .06 * breeze)) + filt(N(), 2200, 7000) * breeze * (.10 if kind == "forest_day" else .03)                # leaves
        far = np.zeros_like(out); near = np.zeros_like(out)
        if kind == "forest_day":
            t = np.arange(n) / SR; out[:, 0] += filt(N(), 5200, 6400) * .020 * wander(n, rng, 6); out[:, 1] += filt(N(), 4800, 6000) * .020 * wander(n, rng, 6)      # a thin veil of insects
            for bird, gap, g, where in ((koel, 23, .08, far), (dove, 31, .05, far), (bulbul, 3.6, .11, near), (sunbird, 5.0, .06, near), (bulbul, 4.5, .10, far), (sunbird, 6, .06, far)):
                at = rng.uniform(.5, gap)
                while at < seconds: put(where, bird(rng), at, g * rng.uniform(.6, 1.1), rng.uniform(.08, .92)); at += gap * rng.uniform(.5, 1.6)
        else:
            for f, r, p, g, pan, where in ((4350, .62, 3, .10, .12, near), (4780, .71, 4, .08, .9, near), (3900, .95, 3, .07, .6, far), (5100, .55, 2, .06, .3, far), (4550, .83, 4, .06, .75, far)): put(where, cricket(rng, n, f, r, p), 0, g, pan)
            for ch in range(2): out[:, ch] += filt(N(), 6200, 8200) * .006 * (.6 + .4 * np.sin(2 * np.pi * 17 * np.arange(n) / SR + ch))    # the steady field
            at = rng.uniform(4, 12)
            while at < seconds:                                                          # an owl far off
                f = rng.uniform(330, 380)
                for d, L in ((0, .22), (.42, .55)): put(far, whistle([(0, f * .95), (L * .3, f), (L, f * .9)], (0, 1, .9, 0), rng, .08), at + d, .22, .3)
                at += rng.uniform(14, 30)
        out += air(near, .8, .35, 3) + air(far, 2.2, .85, 4, 200, 4200)
    elif kind == "river":
        for ch in range(2): out[:, ch] = filt(N(), 250, 1400) * wander(n, rng, .7, .7, 1) * .16 + filt(N(), 1400, 6000) * wander(n, rng, .35, .6, 1) * .07 + bubbles(n, rng, 130, 380, 2600) * .11
    elif kind == "sea":
        t = np.arange(n) / SR; u = t / 8.3 + .25 * wander(n, rng, 9)
        for ch in range(2):
            p = (u + ch * .06) % 1; rise = np.clip(p / .35, 0, 1) ** 2 * np.clip((1 - p) / .65, 0, 1) ** 1.3
            out[:, ch] = filt(N(), 110, 400) * (.2 + rise) * .4 + filt(N(), 400, 2200) * (.12 + rise) * .9 + filt(N(), 2200, 8000) * np.clip(p / .5, 0, 1) ** 3 * np.clip((1 - p) / .5, 0, 1) * .5
    elif kind == "rain":
        for ch in range(2): out[:, ch] = filt(N(), 900, 9000) * wander(n, rng, 2.5, .8, 1) * .22 + filt(N(), 150, 600) * .10 + bubbles(n, rng, 60, 900, 4200) * .10
    elif kind == "fire":
        for ch in range(2): out[:, ch] = filt(N(), 60, 420) * (.5 + wander(n, rng, .16) * wander(n, rng, 1.4)) * 1.3 + filt(N(), 2500, 8000) * wander(n, rng, .5) ** 2 * .035
        at = 0.0
        while at < seconds:                                                              # crackle comes in flurries: ticks and a few deep pops
            for _ in range(int(rng.integers(1, 9))):
                big = rng.random() < .10; L = .05 if big else .012; t = np.arange(int(L * 4 * SR)) / SR; f = rng.uniform(300, 700) if big else rng.uniform(1400, 5200)
                x = (np.sin(2 * np.pi * f * t) * .6 + rng.standard_normal(len(t)) * .6) * np.exp(-t / (L * (.35 if big else .2)))
                put(out, x.astype(np.float32), at + rng.uniform(0, .25), (.26 if big else .10) * min(2.0, rng.exponential(.7)), rng.uniform(.15, .85))
            at += rng.exponential(.55)
    elif kind == "hall":
        for ch in range(2): out[:, ch] = filt(N(), 50, 180) * wander(n, rng, 4, .6, 1) + filt(N(), 300, 900) * .10 * wander(n, rng, 3)
        far = np.zeros_like(out); at = rng.uniform(1, 6)
        while at < seconds:                                                              # distant feet, a lamp chain, cloth
            for k in range(int(rng.integers(2, 6))): put(far, C.click(rng, 90, 700, .02).astype(np.float32), at + k * rng.uniform(.5, .62), .5, rng.uniform(.1, .9))
            at += rng.uniform(7, 16)
        out += air(far, 3.2, .95, 8, 100, 2500) * .35
    out *= LEVEL[kind] / (np.sqrt(np.mean(out ** 2)) + 1e-9)
    top = {"forest_day": .17, "night": .15}.get(kind, .8)                                  # no single bird jumps out
    return (np.tanh(out / top) * top).astype(np.float32)


def conch(rng, sec=5.2, f=277.2):
    """The sangu: lips catch the note from below, it opens slowly, holds and falls away."""
    n = int(sec * SR); t = np.arange(n) / SR; F = f * 2 ** ((-2.6 * np.exp(-t / .13) + .25 * np.clip((t - .5) / 2, 0, 1) - 1.2 * np.clip((t - sec + .7) / .7, 0, 1) ** 2 + .05 * np.sin(2 * np.pi * 5.3 * t) * np.clip((t - 1) / 1.5, 0, 1)) / 12)
    ph = 2 * np.pi * np.cumsum(F) / SR; p = np.minimum(1, t / .45) ** .8 * np.minimum(1, (sec - t) / .8) * (.93 + .07 * wander(n, rng, .3))
    y = sum(a * p ** (1 + .5 * h) * np.sin(h * ph + .7 * h) for h, a in ((1, 1), (2, .85), (3, .62), (4, .45), (5, .28), (6, .2), (7, .12), (8, .08)))
    return (y + filt(rng.standard_normal(n), 300, 2600) * p * .10).astype(np.float32) / 2


def stroke(kind, seed):
    rng = np.random.default_rng(seed); buf, before = np.zeros((int(8 * SR), 2), np.float32), 0.0; D = lambda k: C._drum(k, rng).astype(np.float32); room, wet, dark = 2.6, .5, 3800
    if kind == "drum":                                                                   # murasu: two people's strokes, never quite together
        for at, g in ((0, 1.0), (.014, .6), (.46, .45)): put(buf, D("B"), at, g * 1.1, .5 + (g - .7) * .3)
        put(buf, D("V"), .004, .75, .4); put(buf, D("V"), .465, .4, .6); buf *= .72; room, wet, dark = 1.3, .28, 2400
    elif kind == "gong":
        put(buf, C.partials([69.3, 103, 145, 178, 236, 327, 436, 590, 811], [.9, .8, .75, .65, .55, .45, .35, .22, .15], [4.2, 3.2, 2.6, 2.0, 1.5, 1.0, .7, .4, .3], 7.5, rng).astype(np.float32), 0, .30, .5); put(buf, D("B"), 0, .5, .5)
        put(buf, (filt(rng.standard_normal(int(5 * SR)), 300, 2400) * np.exp(-np.arange(int(5 * SR)) / SR / 1.3) * np.clip(np.arange(int(5 * SR)) / SR / .35, 0, 1)).astype(np.float32), 0, .09, .5); wet = .6    # the bloom after the blow
    elif kind == "bell":
        for at, g in ((0, 1), (1.25, .75)): put(buf, C.bell(C.hz(12), 6, rng).astype(np.float32), at, .5 * g, .46)
    elif kind == "handbell":                                                             # the priest's small bell, shaken
        for k in range(14): put(buf, C.bell(C.hz(36) * 1.01, 1.2, rng).astype(np.float32), k * .155 + rng.normal(0, .008), .16 * (1 if k % 2 else .7), .55)
    elif kind == "conch": put(buf, conch(rng), 0, .38, .45); room, wet = 3.6, .75
    elif kind == "udukkai":
        for k, (at, c) in enumerate(((0, "U"), (.16, "u"), (.32, "u"), (.48, "U"), (.80, "u"), (.96, "U"))): put(buf, D(c), at, .55 * (.7 + .06 * k), .5)
        for k in range(10): put(buf, D("u"), 1.12 + k * .075 * (1 - k * .02), .22 + .035 * k, .5)
        put(buf, D("U"), 1.86, .8, .5); buf *= .7; room, wet, dark = 1.2, .25, 3000
    elif kind == "thunder":
        n = int(7 * SR); t = np.arange(n) / SR; w = lambda: rng.standard_normal(n)
        crack = sum(np.where(t > a, np.exp(-np.maximum(t - a, 0) / d), 0) * g for a, d, g in ((0, .05, 1), (.07, .09, .7), (.19, .16, .5)))
        y = filt(w(), 500, 6500) * crack * .9 + filt(w(), 90, 500) * np.exp(-t / .8) * wander(n, rng, .09) * 2.2 + filt(w(), 25, 110) * np.minimum(1, t / .2) * np.exp(-t / 2.1) * wander(n, rng, .28, .2, 1) * 6
        put(buf, np.tanh(y).astype(np.float32), 0, .85, .5); room, wet = 3.5, .45
    elif kind == "heartbeat":
        for b in range(4):
            for at, g, f in ((0, .9, 58), (.29, .55, 72)): put(buf, C.partials([f, f * 1.9], [1, .15], [.09, .03], .5, rng, .5, .03).astype(np.float32), b * 1.0 + at, g * 1.6, .5)
        wet = .15
    elif kind in ("whoosh", "riser"):
        before = 1.0 if kind == "whoosh" else 3.0; n = int((before + .6) * SR); t = np.arange(n) / SR; sh = (np.clip(t / before, 0, 1) ** 2.5 * np.clip((before + .6 - t) / .6, 0, 1)).astype(np.float32)
        x = rng.standard_normal(n); put(buf, filt(x, 250, 900) * sh * (1 - .5 * sh) + filt(x, 900, 3800) * sh ** 2, 0, .55, .5)
        if kind == "riser":                                                              # not a synthesiser's sweep: an udukkai roll that gathers
            at, k = 0.0, 0
            while at < before: put(buf, D("u"), at, .05 + .30 * (at / before) ** 1.5, .5); at += .17 - .10 * at / before
    return air(buf, room, wet, seed, 90, dark), before


def write_ogg(path, x):
    """In small pieces: libsndfile's Vorbis writer crashes on Windows when given a minute at once."""
    import soundfile as sf
    with sf.SoundFile(path, "w", SR, 2, format="OGG", subtype="VORBIS") as f:
        for i in range(0, len(x), SR): f.write(np.asarray(x[i:i + SR], np.float32))


if __name__ == "__main__":
    out = Path(__file__).parent / "ambience"; out.mkdir(exist_ok=True); only = sys.argv[1:]
    for k in LEVEL:
        if only and k not in only: continue
        x = ambience(k, 64, 11); m = 4 * SR; g = np.sqrt(np.linspace(0, 1, m))[:, None]; x[:m] = x[:m] * g + x[-m:] * g[::-1]; x = x[:-m]     # the end melts into the start
        write_ogg(out / f"{k}.ogg", x); print(k, round(float(np.sqrt((x ** 2).mean())), 3), round(float(np.abs(x).max()), 2), flush=True)
    for k in ("drum", "bell", "handbell", "conch", "udukkai"):                                 # the others are not better than the old ones
        if only and k not in only: continue
        x, b = stroke(k, 5); write_ogg(out / f"stroke_{k}.ogg", x * min(1, .95 / np.abs(x).max())); print(k, "peak", round(float(np.abs(x).max()), 2), flush=True)
