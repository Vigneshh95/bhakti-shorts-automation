"""Carnatic instruments played by rules: just intonation on one Sa, gamaka as pitch curves, real tala.
Everything lives on a CIRCULAR buffer (tails, reverb and drone wrap round), so each track loops without a seam."""
import re
import numpy as np
try: from numba import njit
except ImportError:                                                  # only the tanpura and veena strings need it; places.py does not
    def njit(*a, **k): return lambda f: f
from scipy.signal import butter, sosfilt, fftconvolve, resample_poly

SR = 48000
SA = 147.0            # D: where most of the chosen takes already stand (was 138.59)
JUST = [0, 1.117, 2.039, 3.156, 3.863, 4.980, 5.902, 7.020, 8.137, 8.844, 9.960, 10.883]   # semitones of the 12 places
RAGAS = {  # letters used by the scores; small letters are the second form of a note
    "mohanam": dict(S=0, R=2, G=4, P=7, D=9), "sivaranjani": dict(S=0, R=2, G=3, P=7, D=9),
    "revati": dict(S=0, R=1, M=5, P=7, N=10), "madhyamavati": dict(S=0, R=2, M=5, P=7, N=10),
    "abheri": dict(S=0, R=2, G=3, M=5, P=7, D=9, N=10), "nadanamakriya": dict(S=0, R=1, G=4, M=5, P=7, D=8, N=11),
    "mukhari": dict(S=0, R=2, G=3, M=5, P=7, D=9, d=8, N=10), "punnagavarali": dict(S=0, R=1, G=3, M=5, P=7, D=8, N=10),
    "subhapantuvarali": dict(S=0, R=1, G=3, M=6, P=7, D=8, N=11), "nattai": dict(S=0, R=3, G=4, M=5, P=7, D=10, N=11),
    "atana": dict(S=0, R=2, G=4, g=3, M=5, P=7, D=9, N=11, n=10), "bilahari": dict(S=0, R=2, G=4, M=5, P=7, D=9, N=11),
    "todi": dict(S=0, R=1, G=3, M=5, P=7, D=8, N=10), "simhendramadhyamam": dict(S=0, R=2, G=3, M=6, P=7, D=8, N=11),
    "kharaharapriya": dict(S=0, R=2, G=3, M=5, P=7, D=9, N=10)}


def just(s):
    o, k = divmod(int(s), 12)
    return 12 * o + JUST[k]


def hz(s):
    return SA * 2 ** (np.asarray(s, float) / 12)


def filt(x, lo=None, hi=None, order=2):
    if lo and hi: sos = butter(order, [lo, hi], "bandpass", fs=SR, output="sos")
    else: sos = butter(order, lo or hi, "highpass" if lo else "lowpass", fs=SR, output="sos")
    return sosfilt(sos, x, axis=0)


# --- the melody: "P2 D1/ S'3~" = letter, octave (' up  , down), length in units, ornament ------------------------
TOKEN = re.compile(r"([SRGMPDNgdn-])([',]*)(\d*\.?\d*)([~/^v]*)$")


def parse(score, raga, octave=0):
    scale = RAGAS[raga]; out = []
    for w in score.split():
        if w == "|": continue
        m = TOKEN.match(w); assert m, w
        L, o, d, orn = m.groups(); d = float(d or 1)
        if L == "-": out.append((None, d, "", None)); continue
        s = scale[L] + 12 * (o.count("'") - o.count(",") + octave)
        steps = sorted({v + 12 * k for v in scale.values() for k in range(-3, 5)})
        out.append((just(s), d, orn, (just(max(x for x in steps if x < s)), just(min(x for x in steps if x > s)))))
    return out


def curve(notes, unit, rng, slide=.085):
    """Pitch (semitones), sounding gate and note starts. ~ kampita (shaken from the note below), / long glide in,
    ^ falls from the note above, v touches the note below."""
    n = int(sum(d for _, d, *_ in notes) * unit * SR); f = np.zeros(n); on = np.zeros(n); starts = []
    at, prev = 0.0, None
    for k, (s, d, orn, near) in enumerate(notes):
        a, b = int(at), min(n, int(at + d * unit * SR)); at += d * unit * SR
        if s is None: f[a:b] = prev if prev is not None else 0; prev_rest = True; continue
        m = b - a; t = np.arange(m) / SR; T = m / SR
        x = np.full(m, s)
        if "~" in orn and T > .28:
            depth = min(1.6, s - near[0]) * .92; rate = rng.uniform(4.6, 5.4)
            turns = max(1, round((T * (.8 if T > 1.2 else .95)) * rate)); span = turns / rate
            wob = .5 + .5 * np.cos(2 * np.pi * rate * np.minimum(t, span) * (1 + .05 * np.sin(2.1 * t)))    # begins low, ends on it
            fade = np.clip((span - t) / .5, 0, 1) ** .5 if T > 1.2 else 1
            x = s - depth * wob * fade * (t < span)
        elif "^" in orn: x = s + (near[1] - s) * np.clip(1 - (t - .03) / .09, 0, 1)
        elif "v" in orn and T > .2: x = s + (near[0] - s) * np.exp(-((t - min(.14, T * .4)) / .028) ** 2)
        else: x = s + .05 * np.sin(2 * np.pi * (4.8 * t + rng.uniform())) * np.clip((t - .6) / .8, 0, 1)
        g = min(T * .6, .42) if "/" in orn else min(T * .45, slide)
        frm = prev if prev is not None and len(starts) and on[a - 1] else s - .45       # a phrase scoops into its first note
        w = np.clip(t / g, 0, 1); w = w * w * (3 - 2 * w)
        f[a:b] = frm + (x - frm) * w; on[a:b] = 1; starts.append((a, k, T)); prev = float(f[b - 1])
    return f, on, starts


def smooth(x, sec):
    k = max(1, int(sec * SR)); c = np.cumsum(np.insert(np.pad(x, (k // 2, k - k // 2), mode="edge"), 0, 0.0))
    return ((c[k:] - c[:-k]) / k)[:len(x)]


# --- plucked strings: a waveguide whose length follows the gamaka, with the buzzing curved bridge -------------------
@njit(cache=True, fastmath=True)
def bridge_string(N, n, lam, s0, s1, hit, amp, at, curve, wide):
    """A string lying over a curved bridge: the wave equation, and the string may not pass through the bridge (that grazing
    is the jvari of tanpura and veena). lam follows the pulled tension (gamaka); hit > 0 marks a pluck of that strength."""
    u = np.zeros(N + 1); v = np.zeros(N + 1); w = np.zeros(N + 1); out = np.zeros(n); floor = np.zeros(wide + 1); lift = 0
    for i in range(wide + 1): floor[i] = -curve * (i / wide) ** 2
    h = 0.0; ramp = 0
    for t in range(n):
        d = s0[t]
        if hit[t] > 0: h = hit[t] * amp; ramp = 160
        if ramp > 0:                                                    # the finger touches, draws the string aside, lets go
            d = .004; g = h / 160; ramp -= 1
            for i in range(N + 1):
                x = i / N; q = g * (x / at if x < at else (1 - x) / (1 - at)); u[i] += q; v[i] += q
        l = lam[t]
        for i in range(1, N):
            lap = u[i + 1] - 2 * u[i] + u[i - 1]; lapv = v[i + 1] - 2 * v[i] + v[i - 1]
            w[i] = (2 * u[i] - v[i] * (1 - d) + l * lap + s1 * (lap - lapv)) / (1 + d)
        for i in range(1, wide + 1):
            if w[i] < floor[i]: w[i] = floor[i]
        w[0] = 0.0; w[N] = 0.0; out[t] = w[1]
        for i in range(N + 1): v[i] = u[i]; u[i] = w[i]
    return out


def body(x, modes, wet, rng, ring=.03):
    t = np.arange(int(.12 * SR)) / SR
    ir = sum(a * np.sin(2 * np.pi * f * t + rng.uniform(0, 6)) * np.exp(-t / (ring * (300 / f) ** .3)) for f, a in modes)
    y = fftconvolve(x, ir)[:len(x)]
    return x * (1 - wet) + y * wet * (np.std(x) / (np.std(y) + 1e-9))


VEENA = [(95, .5), (160, .9), (235, 1), (330, .8), (470, .6), (720, .5), (1150, .35), (1900, .2)]


def veena(notes, unit, rng, tail=3.5, bright=1.0):
    """Each phrase is one string: the pitch curve pulls it, the plucks strike it. Computed at 96 kHz."""
    f, on, st = curve(notes, unit, rng, .055); m = int(tail * SR); f = np.concatenate([f, np.full(m, f[-1])]); n = len(f); hit = np.zeros(2 * n)
    for j, (a, k, T) in enumerate(st):
        if "/" in notes[k][2] and j and T < 2.4: continue                                # one pluck carries the glide
        hit[2 * a] = rng.uniform(.75, 1)
        if T > 2.6 and rng.random() < .6: hit[2 * (a + int(T * .5 * SR))] = .55
    F = np.repeat(hz(f), 2); top = F.max(); fs = 2 * SR; N = int(fs * .985 / (2 * top)); lam = (2 * N * F / fs) ** 2
    y = bridge_string(N, 2 * n, lam, np.full(2 * n, 1.5 / fs), .006 / bright, hit, .01, .16, .0007, max(4, int(N * .045)))
    y = filt(resample_poly(y, 1, 2), 70, None); y = body(y, VEENA, .5, rng)
    y = np.tanh(y / (np.percentile(np.abs(y), 99.8) + 1e-9) * .8); y[-int(.4 * SR):] *= np.linspace(1, 0, int(.4 * SR))
    return y


CACHE = {}


def tanpura_pluck(semi, sec, rng, kinds=3):
    """One of a few different plucks of the same string (computed once)."""
    key = ("t", semi, sec, int(rng.integers(kinds)))
    if key not in CACHE: CACHE[key] = _tanpura_pluck(semi, sec, rng)
    return CACHE[key]


def _tanpura_pluck(semi, sec, rng):
    f = float(hz(just(semi))); n = int(sec * SR); fs = 2 * SR; N = int(fs * .985 / (2 * f)); lam = np.full(2 * n, (2 * N * f / fs) ** 2); hit = np.zeros(2 * n); hit[0] = 1
    y = bridge_string(N, 2 * n, lam, np.full(2 * n, .35 / fs), .0011, hit, .01 * rng.uniform(.9, 1.1), rng.uniform(.38, .46), .0003, max(4, int(N * .046)))
    y = filt(resample_poly(y, 1, 2), 60, None); y = body(y, [(110, .8), (170, 1), (260, .8), (420, .5), (800, .4), (1500, .3)], .4, rng); t = np.arange(n) / SR
    y = y / np.sqrt(np.mean(y[:SR * 2] ** 2)) * .16
    return y * np.minimum(1, t / .02) * np.minimum(1, (t[-1] - t) / 1.2)


# --- blown and bowed ----------------------------------------------------------------------------------------------
def breath_env(f, on, st, rng, a=.07, r=.18, dip=.3, dipsec=.05):
    n = len(f); e = smooth(on, a); e = np.minimum(e, smooth(on, r))
    for s, k, T in st:
        m = min(int(.2 * SR), n - s); e[s:s + m] *= 1 - dip * np.exp(-np.arange(m) / SR / dipsec) * rng.uniform(.4, 1)
    w = np.interp(np.arange(n) / SR, np.arange(int(n / SR / .7) + 3) * .7, rng.uniform(.72, 1, int(n / SR / .7) + 3))
    return e * smooth(w, .2)


def flute(notes, unit, rng, tail=.4):
    notes = [*notes, (None, tail / unit, "", None)]
    f, on, st = curve(notes, unit, rng, .075); n = len(f); F = hz(f + .02 * smooth(rng.standard_normal(len(f)), .02) * 30); ph = 2 * np.pi * np.cumsum(F) / SR
    p = breath_env(f, on, st, rng) ** 1.25; reg = np.clip((700 - F) / 500, 0, 1)
    p2 = p ** 1.6
    y = p * np.sin(ph) + p2 * (.42 + .25 * reg) * np.sin(2 * ph + .5) + p2 * (.16 + .16 * reg) * np.sin(3 * ph + 1.1) + p ** 2.5 * (.05 + .07 * reg) * np.sin(4 * ph + .3) + p ** 3 * .035 * np.sin(5 * ph)
    w = rng.standard_normal(n); air = filt(w, 500, 5200) * .05 + smooth(w, .0004) * .10 * np.sin(ph)                 # breath, partly inside the tone
    chiff = np.zeros(n)
    for s, k, T in st: m = min(int(.09 * SR), n - s); chiff[s:s + m] += np.exp(-np.arange(m) / SR / .018)
    y = y + p * air + filt(w, 1200, 5000) * chiff * .10 * p
    return y / 1.9


VIOLIN = [(275, 1), (405, .55), (460, 1), (545, .9), (700, .6), (860, .7), (1010, .65), (1220, .6), (1480, .5), (1800, .45), (2250, .55), (2700, .6), (3200, .4), (4100, .25), (5200, .12)]


def saw(F):
    ph = np.cumsum(F) / SR % 1; dt = F / SR; x = 2 * ph - 1
    a = ph < dt; t = ph[a] / dt[a]; x[a] -= t + t - t * t - 1
    a = ph > 1 - dt; t = (ph[a] - 1) / dt[a]; x[a] -= t * t + t + t + 1
    return x


def violin(notes, unit, rng, tail=.5):
    notes = [*notes, (None, tail / unit, "", None)]
    f, on, st = curve(notes, unit, rng, .14); n = len(f)
    f = f + .035 * np.interp(np.arange(n) / SR * 9, np.arange(int(n / SR * 9) + 2), rng.standard_normal(int(n / SR * 9) + 2))
    x = saw(hz(f)); e = breath_env(f, on, st, rng, .10, .25, .22, .06)
    x = x + rng.standard_normal(n) * .05 * (1 + x)
    x = filt(x, 190, 6500, 1); y = body(x, VIOLIN, .82, rng, .022)
    y = filt(y * e ** 1.2, None, 5200, 1)
    return y / (np.percentile(np.abs(y), 99.7) + 1e-9) * .8


REED = [(620, .5), (1050, 1), (1500, .9), (2150, .8), (2900, .55), (4200, .2)]


def nadaswaram(notes, unit, rng, tail=.4):
    notes = [*notes, (None, tail / unit, "", None)]
    f, on, st = curve(notes, unit, rng, .07); n = len(f); F = hz(f)
    x = saw(F) + .5 * saw(F * 1.0) ** 3; e = breath_env(f, on, st, rng, .04, .10, .35, .03)
    x = np.tanh(1.3 * (x + .03 * rng.standard_normal(n))); y = body(x, REED, .72, rng, .010)
    y = filt(y * e, 220, 6000, 1)
    return y / (np.percentile(np.abs(y), 99.7) + 1e-9) * .8


def horn(notes, unit, rng, dark=1.0, breathy=.03, tail=.8):
    """kombu (curved horn) and sangu (conch): blown shells without a reed."""
    notes = [*notes, (None, tail / unit, "", None)]
    f, on, st = curve(notes, unit, rng, .16); n = len(f); F = hz(f); ph = 2 * np.pi * np.cumsum(F) / SR
    e = breath_env(f, on, st, rng, .22, .45, .1, .1); y = 0
    for h in range(1, 13): y = y + e ** (1 + .35 * h) * np.exp(-((F * h - 520) / (650 * dark)) ** 2 / 2) * (1 / h ** .3) * np.sin(h * ph + h)
    y = y + filt(rng.standard_normal(n), 300, 2500) * breathy * e
    return y / (np.abs(y).max() + 1e-9) * .8


# --- drums ---------------------------------------------------------------------------------------------------------
def partials(fs, amps, decs, sec, rng, bend=0.0, bsec=.05):
    t = np.arange(int(sec * SR)) / SR; g = t + bend * bsec * (1 - np.exp(-t / bsec))
    return np.minimum(1, t / .002) * sum(a * np.sin(2 * np.pi * f * g + rng.uniform(0, 1.2)) * np.exp(-t / d) for f, a, d in zip(fs, amps, decs))


def click(rng, lo, hi, dec, sec=.12):
    t = np.arange(int(sec * SR)) / SR
    return filt(rng.standard_normal(len(t)), lo, hi) * np.exp(-t / dec)


def mixup(*xs):
    out = np.zeros(max(map(len, xs)))
    for x in xs: out[:len(x)] += x
    return out


def drum(kind, rng, kinds=6):
    key = ("d", kind, int(rng.integers(kinds)))
    if key not in CACHE: CACHE[key] = _drum(kind, rng)
    return CACHE[key]


def _drum(kind, rng):
    s = SA * 2 ** (7 / 12) / 1.5                                                         # right head tuned to Sa (harmonic: Raman)
    if kind == "T": x = mixup(partials([72, 141], [1, .25], [.30, .1], 1.1, rng, .5, .04), click(rng, 80, 900, .012) * .5)                 # thom
    elif kind == "g": x = partials([76], [1], [.32], 1.0, rng, 0) * 0 + gumki(rng)
    elif kind == "D": x = mixup(partials([s, 2 * s, 3 * s, 4 * s], [1, .55, .25, .1], [.42, .34, .2, .1], 1.4, rng), partials([72], [.8], [.26], 1.0, rng, .5, .04), click(rng, 300, 3500, .006) * .4)
    elif kind == "d": x = mixup(partials([s, 2 * s, 3 * s, 4 * s], [1, .5, .25, .1], [.34, .28, .2, .1], 1.2, rng), click(rng, 300, 3500, .006) * .4) * .8
    elif kind == "n": x = mixup(partials([2 * s, 3 * s, 4 * s, 5 * s], [.7, 1, .5, .3], [.17, .15, .1, .07], .7, rng), click(rng, 1200, 5000, .005) * .7) * .62
    elif kind == "c": x = mixup(partials([2.03 * s, 3.1 * s, 4.1 * s, 5.2 * s, 6.3 * s], [1, .5, .5, .3, .2], [.24, .16, .12, .08, .06], .9, rng), click(rng, 900, 5000, .009) * .6) * .66
    elif kind == "t": x = mixup(partials([420, 760], [.4, .3], [.028, .02], .2, rng), click(rng, 500, 3800, .014)) * .55
    elif kind == "k": x = mixup(partials([150, 260], [.6, .3], [.04, .03], .25, rng), click(rng, 150, 1300, .016)) * .5
    # tavil: thimbled fingers on a very tight skin, a stick on the other
    elif kind == "V": x = mixup(partials([92, 176, 270, 400], [.7, .55, .4, .2], [.15, .11, .08, .05], .7, rng, .55, .03), click(rng, 200, 2600, .010) * .9)
    elif kind == "x": x = mixup(partials([390, 610, 905, 1370, 2080], [.6, 1, .7, .45, .3], [.075, .06, .05, .035, .025], .4, rng), click(rng, 1500, 6500, .008) * .9) * .6
    elif kind == "z": x = mixup(partials([610, 1370, 2080], [.6, .5, .3], [.03, .025, .02], .2, rng), click(rng, 1200, 6000, .010)) * .42
    # udukkai: the waist is squeezed, so the pitch bends; a thread rattles on the skin
    elif kind in "uU":
        t = np.arange(int(.6 * SR)) / SR; f = (185 if kind == "U" else 245) * (1 + .38 * np.exp(-((t - .10) / .07) ** 2)); ph = 2 * np.pi * np.cumsum(f) / SR
        b = np.sin(ph) + .5 * np.sin(1.62 * ph) + .3 * np.sin(2.3 * ph)
        x = (b + filt(rng.standard_normal(len(t)), 900, 4200) * .35 * (.5 + .5 * np.sign(np.sin(ph)))) * np.exp(-t / .11) * np.minimum(1, t / .002) * .8
    elif kind == "G": x = mixup(partials([118, 205], [1, .3], [.11, .06], .5, rng, .25), click(rng, 200, 1200, .01) * .5) * .85        # ghatam: belly, neck
    elif kind == "h": x = mixup(partials([740, 1280, 2150, 3300], [.8, 1, .6, .3], [.05, .045, .03, .02], .3, rng), click(rng, 1500, 6000, .004) * .5) * .42
    elif kind == "K": x = mixup(partials([98], [1], [.16], .6, rng, 1.1, .05), jingle(rng) * .4) * .8                                 # kanjira
    elif kind == "j": x = mixup(click(rng, 700, 3000, .012) * .7, jingle(rng) * .6) * .5
    elif kind == "i":                                                                    # talam: two small cymbals
        fs = 2050 * np.array([1, 1.006, 1.47, 2.02, 2.61, 3.2]); x = partials(fs, [1, .9, .6, .5, .3, .2], np.array([1.0, 1.0, .7, .5, .3, .2]) * .8, 2.2, rng) * .25
    elif kind == "B": x = mixup(partials([58, 92, 139, 208, 290], [.5, .6, .5, .35, .2], [.55, .42, .3, .18, .1], 2.0, rng, .7, .05), click(rng, 80, 1500, .022) * .9) * .62      # murasu: the great royal drum
    else: raise KeyError(kind)
    return np.tanh(1.2 * x) * rng.uniform(.88, 1.05)


def gumki(rng):
    t = np.arange(int(.9 * SR)) / SR; f = 74 + 48 * np.clip((t - .05) / .22, 0, 1) ** 1.2
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / .3) * np.minimum(1, t / .003)


def jingle(rng):
    return partials(rng.uniform(5200, 9000, 7), [1] * 7, rng.uniform(.04, .12, 7), .4, rng) * .2 * 1.0


def bell(f, sec, rng, big=False):
    """A temple bell: hum, prime, tierce... each partial a close pair, so it beats."""
    r = [(.5, .7, 1.0), (1, 1, .75), (1.2, .55, .5), (1.5, .35, .45), (2, .6, .35), (2.67, .35, .2), (3.01, .25, .16), (4.1, .2, .1), (5.4, .12, .06)]
    t = np.arange(int(sec * SR)) / SR; y = np.zeros(len(t))
    for k, a, d in r:
        for det in (-.0009, .0011): y += .5 * a * np.sin(2 * np.pi * f * k * (1 + det * rng.uniform(.6, 1.4)) * t + rng.uniform(0, 6)) * np.exp(-t / (d * sec * .32))
    y += np.pad(click(rng, 1500, 7000, .006), (0, len(t) - int(.12 * SR))) * .25
    return y * np.minimum(1, (t[-1] - t) / .2) / 2.2


# --- the circular stage ---------------------------------------------------------------------------------------------
class Stage:
    def __init__(self, seconds, seed):
        self.n = int(round(seconds * SR)); self.sec = seconds; self.b = np.zeros((self.n, 2)); self.wet = np.zeros((self.n, 2)); self.rng = np.random.default_rng(seed)

    def add(self, x, at, g=1.0, pan=.5, send=.3):
        i, k = int(at * SR) % self.n, 0
        p = np.array([np.cos(pan * np.pi / 2), np.sin(pan * np.pi / 2)]) * g
        while k < len(x):                                                                # what runs past the end begins again at the front
            m = min(len(x) - k, self.n - i); y = x[k:k + m, None] * p; self.b[i:i + m] += y; self.wet[i:i + m] += y * send; k += m; i = 0

    def tanpura(self, g=.10, each=1.05, first=7, low=-12):
        """Pa - Sa - Sa - low Sa, over and over; a whole number of rounds fits the loop."""
        rounds = max(1, round(self.sec / (4 * each + .5))); step = self.sec / rounds
        for r in range(rounds):
            for k, s in enumerate((first - 12, 0, 0, low)):
                self.add(tanpura_pluck(s, 6.0, self.rng), r * step + k * step * .235 + self.rng.normal(0, .012), g * (1.15 if k == 3 else 1), .25 + .16 * k, .25)

    def ottu(self, g=.05):
        """The drone reed beside the nadaswaram."""
        n = self.n; k = round(hz(0) * self.sec) / self.sec; t = np.arange(n) / SR; y = np.zeros(n)
        for h in range(1, 18): y += np.exp(-((k * h - 900) / 800) ** 2) * np.sin(2 * np.pi * k * h * t + h * h) * (1 + .15 * np.sin(2 * np.pi * round(self.sec * .5 + h) / self.sec * t + h))
        self.add(y / 3, 0, g, .5, .4)

    def beats(self, pattern, beat, g=.5, cycles=None, start=0.0, sub=4, pan=.5, send=.18, swell=None):
        """pattern: one letter for each 1/sub beat, or a list with one pattern for each cycle; '.' = rest"""
        pats = pattern if isinstance(pattern, list) else [pattern]; at, c = start, 0
        while (at < self.sec - .01) if cycles is None else c < cycles:
            p = pats[c % len(pats)].replace(" ", ""); m = len(p)
            for k, ch in enumerate(p):
                if ch == ".": continue
                acc = 1.0 if k % (sub * 4) == 0 else .86 if k % sub == 0 else .66
                v = g * acc * self.rng.uniform(.85, 1.08) * (swell(at / self.sec) if swell else 1)
                self.add(drum(ch, self.rng), at + k * beat / sub + self.rng.normal(0, .004), v, pan + (.12 if ch in "nctdxzjhi" else -.08), send)
            at += m * beat / sub; c += 1

    def line(self, play, score, raga, unit, at, g=.3, pan=.45, octave=0, send=.35, fill=None, **k):
        """Plays a score; with fill (in units) the last note is stretched to it. Returns when it ends."""
        notes = parse(score, raga, octave); total = sum(d for _, d, *_ in notes)
        if fill:
            if total > fill: notes = [(a, d * fill / total, o, near) for a, d, o, near in notes]; total = fill       # a fuller phrase goes a little faster
            j = max(i for i, x in enumerate(notes) if x[0] is not None); s, d, o, near = notes[j]; notes[j] = (s, d + fill - total, o, near); total = fill
        self.add(play(notes, unit, self.rng, **k), at, g, pan, send)
        return at + total * unit

    def done(self, hall=2.6, dark=4200, room=.5, dip=2.5, level=.126):
        """Reverb, a gentle hollow where a man's voice speaks (dB), soft limit. All circular."""
        rng = np.random.default_rng(77); m = int(hall * SR); t = np.arange(m) / SR; fr = np.fft.rfftfreq(self.n, 1 / SR); out = np.zeros_like(self.b)
        eq = 10 ** (-dip * np.exp(-(np.log2(np.maximum(fr, 1) / 1700) / .85) ** 2) / 20) * (1 / (1 + (38 / np.maximum(fr, .1)) ** 4)) / np.sqrt(1 + (fr / 11000) ** 4)
        for ch in range(2):
            ir = filt(rng.standard_normal(m) * np.exp(-6.9 * t / hall), 170, dark) * np.clip((t - .012) / .02, 0, 1); ir /= np.sqrt((ir ** 2).sum())
            full = np.bincount(np.arange(m) % self.n, ir, self.n)
            X = np.fft.rfft(self.b[:, ch]) + room * 1.6 * np.fft.rfft(self.wet[:, ch]) * np.fft.rfft(full)
            out[:, ch] = np.fft.irfft(X * eq, self.n)
        for _ in range(2):
            out *= level / np.sqrt(np.mean(out ** 2)); out = np.where(np.abs(out) > .55, np.sign(out) * (.55 + .4 * np.tanh((np.abs(out) - .55) / .4)), out)
        return out.astype(np.float32)
