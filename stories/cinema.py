"""The moving picture of an epic story: a camera that travels INTO each painting.

With the painting's depth map (made on Kaggle beside it, scene_NN.depth.png) near things move more
than far ones, so a still picture gains real depth. On top, per scene from the script's plan: air
("fx": embers, dust, mist, rain, glow), a jolt and a flash when a drum or thunder strikes, the title
after the opening, and each person's name when first seen. No depth map: the same moves, flat."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

CAMERAS = ["push_in", "pull_out", "pan_left", "pan_right", "rise", "hold"]
FX = ["none", "embers", "dust", "mist", "rain", "glow"]
HEADROOM = 1.12
STRIP, PARTS = 40, 4      # the picture is warped in strips that fit the processor's cache, shared among threads
_POOL = ThreadPoolExecutor(PARTS)


def load_depth(path: Path, size: tuple[int, int], headroom: float = HEADROOM) -> np.ndarray | None:
    """0 (far) .. 1 (near), cropped like the baked picture, edges widened and softened so that
    outlines stretch gently instead of tearing."""
    if not path.exists():
        return None
    d = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_GRAYSCALE)
    if d is None:
        return None
    MW, MH = size
    s = max(MW / d.shape[1], MH / d.shape[0])
    d = cv2.resize(d, (round(d.shape[1] * s), round(d.shape[0] * s)), interpolation=cv2.INTER_CUBIC)
    top, left = (d.shape[0] - MH) // 2, (d.shape[1] - MW) // 2
    d = d[top:top + MH, left:left + MW].astype(np.float32)
    lo, hi = np.percentile(d, [2, 98])
    d = np.clip((d - lo) / max(hi - lo, 1), 0, 1)
    d = cv2.dilate(d, np.ones((13, 13), np.uint8))
    return cv2.GaussianBlur(d, (0, 0), 14)


def calm(image: np.ndarray, depth: np.ndarray | None) -> np.ndarray | None:
    """The depth, flattened as far as straight things would bend: a pillar half behind a hand curved as the
    camera moved (Dec 2026). Halls keep about a third of the depth movement, open country all of it."""
    if depth is None:
        return None
    grey = cv2.resize(cv2.cvtColor(image, cv2.COLOR_RGB2GRAY), (1344, 768))
    d = cv2.resize(depth, (1344, 768))
    lines = cv2.createLineSegmentDetector().detect(grey)[0]
    bent, ramp = 0.0, np.linspace(0, 1, 24)
    for x0, y0, x1, y1 in (lines[:, 0] if lines is not None else []):
        long = float(np.hypot(x1 - x0, y1 - y0))
        if long >= 60:
            v = d[np.clip((y0 + (y1 - y0) * ramp).astype(int), 0, 767), np.clip((x0 + (x1 - x0) * ramp).astype(int), 0, 1343)]
            bent += long * max(float(np.abs(v - (v[0] + (v[-1] - v[0]) * ramp)).max()) - .08, 0)
    mean = float(depth.mean())
    return mean + (depth - mean) / (1 + bent / 100)


GRADES = {   # colour of each mood: (red, green, blue) push in the shadows, the same in the lights, saturation
    "mystery": ((-4, 0, 9), (3, 1, -3), .96), "peace": ((2, 1, -2), (6, 3, -5), 1.05), "tension": ((-3, 1, 5), (4, 0, -4), .94),
    "sorrow": ((-3, 0, 8), (-1, 0, 3), .84), "awe": ((3, 1, 0), (9, 5, -6), 1.08), "wrath": ((7, -2, -3), (9, 1, -7), 1.06),
    "silence": ((-3, 0, 6), (0, 0, 0), .80)}


def finish(img: np.ndarray, mood: str) -> np.ndarray:
    """A film finish for one painting (once per scene, so it costs no rendering time): fine detail
    brought back after enlarging, a soft bloom around the lights, gentle contrast, the mood's colour,
    darker corners. uint8 RGB in and out."""
    x = img.astype(np.float32)
    x += .45 * (x - cv2.GaussianBlur(x, (0, 0), 1.3)) + .10 * (x - cv2.GaussianBlur(x, (0, 0), 14))
    small = cv2.resize(np.clip(x, 0, 255), None, fx=.25, fy=.25, interpolation=cv2.INTER_AREA)
    glow = cv2.GaussianBlur(np.clip(small - 185, 0, None), (0, 0), 14)
    x = np.clip(x, 0, 255) + .20 * cv2.resize(glow, (x.shape[1], x.shape[0]), interpolation=cv2.INTER_LINEAR)
    x = np.clip(x, 0, 255) / 255
    x = x + .06 * (x * x * (3 - 2 * x) - x)
    luma = (x @ np.float32([.299, .587, .114]))[..., None]
    dark, light, sat = GRADES.get(mood, GRADES["peace"])
    x = luma + (x - luma) * sat + ((1 - luma) ** 2 * np.float32(dark) + luma ** 2 * np.float32(light)) / 255
    h, w = x.shape[:2]
    yy, xx = np.mgrid[-1:1:h * 1j, -1:1:w * 1j].astype(np.float32)
    x *= (1 - .20 * np.clip(xx ** 2 + yy ** 2 - .55, 0, None))[..., None]
    return (np.clip(x, 0, 1) * 255 + .5).astype(np.uint8)


def _mist(rng, W: int, H: int) -> np.ndarray:
    """A wide, seamless sheet of soft fog (uint8 gray), heavier near the ground. Its banks lie: about three times as wide as
    high on the screen (they stood like pale bars, 26 Dec 2026)."""
    out = np.zeros((H // 4, W // 2), np.float32)
    for cells, amp in ((3, 1.0), (6, .6), (12, .3)):
        g = rng.random((cells * 2, cells)).astype(np.float32)
        g = np.concatenate([g, g[:, :1]], axis=1)
        out += amp * cv2.resize(g, (out.shape[1], out.shape[0]), interpolation=cv2.INTER_CUBIC)
    out = np.clip((out / 1.9 - .42) * 2.4, 0, 1) * np.linspace(.15, 1, out.shape[0])[:, None]
    return (out * 255).astype(np.uint8)


class Air:
    """What floats in front of the camera in one scene."""

    def __init__(self, kind: str, W: int, H: int, seed: int):
        self.kind, self.W, self.H = kind, W, H
        rng = np.random.default_rng(seed)
        self.n = {"embers": 55, "dust": 45, "rain": 260, "glow": 40}.get(kind, 0)
        n = self.n
        self.x, self.y = rng.uniform(0, W, n), rng.uniform(0, H, n)
        self.phase, self.freq = rng.uniform(0, 6.28, n), rng.uniform(.3, 1.3, n)
        self.r = rng.choice([2, 2, 3, 4, 6], n)
        self.vy = {"embers": -rng.uniform(50, 190, n), "dust": -rng.uniform(4, 22, n), "glow": -rng.uniform(10, 45, n),
                   "rain": rng.uniform(1500, 2100, n)}.get(kind, np.zeros(n))
        self.color = {"embers": (255, 140, 45), "dust": (255, 226, 170), "glow": (255, 215, 130)}.get(kind, (200, 210, 225))
        self.sheet = _mist(rng, W, H) if kind == "mist" else None
        self.far = None      # 255 where the picture is far away, less on near things (set by Shot)
        self.sprites = {}
        for r in set(self.r.tolist()):
            yy, xx = np.mgrid[-3 * r:3 * r + 1, -3 * r:3 * r + 1].astype(np.float32)
            g = np.exp(-(xx ** 2 + yy ** 2) / (2 * (r * .9) ** 2)) * .6 + np.exp(-(xx ** 2 + yy ** 2) / (2 * (r * .35) ** 2)) * .6
            self.sprites[r] = np.clip(g, 0, 1)[..., None] * np.float32(self.color)

    def _drift(self, sheet: np.ndarray, by: float) -> np.ndarray:
        h, w = sheet.shape
        return cv2.warpAffine(sheet, np.float32([[1, 0, -(by % w)], [0, 1, 0]]), (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)

    def draw(self, img: np.ndarray, t: float) -> None:
        W, H = self.W, self.H
        if self.sheet is not None:      # half-pixel steps are smooth; the fog lies behind near people (self.far)
            fog = cv2.addWeighted(self._drift(self.sheet, t * 9), .42, self._drift(self.sheet[:, ::-1], t * 5), .30, 0)
            if self.far is not None:
                fog = cv2.multiply(fog, self.far, scale=1 / 255)
            fog = cv2.resize(fog, (W, H), interpolation=cv2.INTER_LINEAR)
            veil = cv2.cvtColor(fog, cv2.COLOR_GRAY2RGB)      # a veil, not a lamp: what is bright already gains little
            cv2.add(img, cv2.multiply(veil, cv2.bitwise_not(img), scale=1 / 255), dst=img)
            return
        if self.kind == "rain":
            layer = np.zeros((H // 2, W // 2), np.uint8)
            y = (self.y + self.vy * t) % (H + 80) - 40
            for i in range(self.n):
                p = (int(self.x[i] / 2), int(y[i] / 2))
                cv2.line(layer, p, (p[0] - 3, p[1] + 17), 60, 1, cv2.LINE_AA)
            cv2.add(img, cv2.cvtColor(cv2.resize(layer, (W, H)), cv2.COLOR_GRAY2RGB), dst=img)
            return
        x = (self.x + 26 * np.sin(self.phase + t * self.freq) * (2 if self.kind == "embers" else 1)) % W
        y = (self.y + self.vy * t) % H
        glow = .55 + .45 * np.sin(6.28 * self.freq * t + self.phase)
        for i in range(self.n):
            sp = self.sprites[int(self.r[i])]
            h = sp.shape[0] // 2
            cx, cy = int(x[i]), int(y[i])
            if h <= cx < W - h and h <= cy < H - h:
                roi = img[cy - h:cy + h + 1, cx - h:cx + h + 1]
                cv2.add(roi, (sp * (glow[i] * .8)).astype(np.uint8), dst=roi)


class Shot:
    """One scene's camera. The renderer (shorts/stages/visuals.py) calls draw(t) for each frame."""

    def __init__(self, image: np.ndarray, depth: np.ndarray | None, start: float, end: float, scene: dict, W: int, H: int,
                 seed: int, jolts: list[tuple[str, float]] = (), flames: np.ndarray | None = None):
        self.start, self.end, self.W, self.H, self.jolts = start, end, W, H, list(jolts)
        MH, MW = image.shape[:2]
        self.image = image
        d = depth if depth is not None else np.full((MH, MW), .5, np.float32)
        oy, ox = (MH - H) // 2, (MW - W) // 2
        d = d[oy:oy + H, ox:ox + W].astype(np.float32)
        # Where each point looks in the painting is linear in its depth: far things grow a little, near ones
        # more (zoom), near and far slide apart (shift). One row and one column of numbers, plus the depth.
        self.d = d
        self.x, self.y = np.arange(W, dtype=np.float64) + ox, np.arange(H, dtype=np.float64)[:, None] + oy
        self.cx, self.cy = MW / 2, MH * .46
        self.camera = scene.get("camera") if scene.get("camera") in CAMERAS else "push_in"
        self.drive = {"wrath": 1.5, "tension": 1.35, "awe": 1.3, "silence": .8}.get(scene.get("mood"), 1.15)
        self.air = Air(scene.get("fx", "none"), W, H, seed)
        if self.air.sheet is not None and depth is not None:
            hs, ws = self.air.sheet.shape
            self.air.far = (np.clip(1.15 - 1.1 * cv2.resize(d, (ws, hs)), .12, 1) * 255).astype(np.uint8)
        self.phase = seed % 7
        self.fire = None
        if flames is not None:          # painted fire: the box around it, how much each point is fire, tongues of noise
            f = flames[oy:oy + H, ox:ox + W]
            ys, xs = np.where(f > .02)
            if len(xs) > 400:
                a, b, c, e = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
                n = np.random.default_rng(seed).random((9, max(3, (e - c) // 55 + 2))).astype(np.float32) - .5
                self.fire = (a, b, c, e, f[a:b, c:e].astype(np.float32),
                             cv2.resize(np.vstack([n, n[:1]]), (e - c, 2 * H // 3), interpolation=cv2.INTER_CUBIC))

    def _pose(self, t: float) -> tuple[float, float, float]:
        """(zoom 0..1, sideways -1..1, up -1..1): slow, never quite still."""
        p = min(max((t - self.start) / max(self.end - self.start, .1), 0), 1)
        e = .7 * p + .3 * p * p * (3 - 2 * p)
        if self.camera in ("push_in", "pull_out"):      # seen to move from the first moment, and strongly where feelings are strong
            e *= self.drive
        sway, bob = .16 * np.sin(t * .42 + self.phase), .12 * np.sin(t * .33 + 2 * self.phase)
        return {"push_in": (e, sway, bob), "pull_out": (1 - e, sway, bob), "pan_left": (.35 + .2 * e, .95 - 1.9 * e, bob),
                "pan_right": (.35 + .2 * e, -.95 + 1.9 * e, bob), "rise": (.3 + .3 * e, sway, .95 - 1.9 * e),
                "hold": (.25 + .15 * e, sway, bob)}[self.camera]

    def _warp(self, zoom: float, sx: float, sy: float, lick: tuple | None) -> np.ndarray:
        """The painting seen from the camera's place. lick: extra movement inside the fire's box."""
        out = np.empty((self.H, self.W, 3), np.uint8)
        ax = (self.x + (self.cx - self.x) * .045 * zoom + 1.9 * sx).astype(np.float32)
        kx = ((self.cx - self.x) * .075 * zoom + 46 * sx).astype(np.float32)
        ay = (self.y + (self.cy - self.y) * .045 * zoom + 1.9 * sy).astype(np.float32)
        ky = ((self.cy - self.y) * .075 * zoom + 46 * sy).astype(np.float32)

        def part(p: int) -> None:
            for y in range(p * STRIP, self.H, STRIP * PARTS):
                e = min(y + STRIP, self.H)
                mx, my = self.d[y:e] * kx + ax, self.d[y:e] * ky[y:e] + ay[y:e]
                if lick is not None:
                    a, b, c, g, dx, dy = lick
                    lo, hi = max(a, y), min(b, e)
                    if lo < hi:
                        mx[lo - y:hi - y, c:g] += dx[lo - a:hi - a]
                        my[lo - y:hi - y, c:g] += dy[lo - a:hi - a]
                out[y:e] = cv2.remap(self.image, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        list(_POOL.map(part, range(PARTS)))
        return out

    def draw(self, t: float) -> np.ndarray:
        zoom, sx, sy = self._pose(t)
        flash = 0.0
        for kind, at in self.jolts:
            dt = t - at
            if 0 <= dt < 1.1 and kind in ("drum", "thunder", "gong"):
                k = np.exp(-dt / .22) * {"thunder": .20, "drum": .13, "gong": .07}[kind]
                sx += k * np.sin(dt * 61)
                sy += k * np.sin(dt * 47 + 1)
                if kind == "thunder":
                    flash = max(flash, .75 * np.exp(-dt / .09), .5 * np.exp(-abs(dt - .24) / .05))
        glow, lick = None, None
        if self.fire is not None:
            a, b, c, e, f, noise = self.fire
            n = noise[(np.arange(a, b) + int(t * 190)) % len(noise)]      # the tongues climb
            lick = (a, b, c, e, n * f * 20, np.abs(n) * f * 28)
            glow = 1 + f * (.10 * np.sin(t * 17 + self.phase) + .07 * np.sin(t * 29.3) + .05)
        img = self._warp(zoom, sx, sy * .6, lick)
        if glow is not None:
            img[a:b, c:e] = cv2.multiply(img[a:b, c:e], cv2.merge([glow, glow, glow]), dtype=cv2.CV_8U)
        self.air.draw(img, t)
        if flash > .02:
            img = cv2.convertScaleAbs(img, alpha=1 + flash * .9, beta=70 * flash)
        return img


def flame_mask(image: np.ndarray, boxes: list, people: list = ()) -> np.ndarray | None:
    """0..1: how much each point is painted fire. Only bright orange inside the boxes the picture
    reader called flames, and never where someone stands or sits: gold, skin and clothes stay still."""
    h, w = image.shape[:2]
    inside = np.zeros((h, w), np.uint8)
    for x0, y0, x1, y1 in boxes:
        cv2.rectangle(inside, (int(x0 * w), int(y0 * h)), (int(x1 * w), int(y1 * h)), 255, -1)
    for x0, y0, x1, y1 in people:      # the body below each head, about four heads wide
        m, r = (x0 + x1) / 2, max(x1 - x0, (y1 - y0) * h / w * .8) * 1.7
        cv2.rectangle(inside, (int((m - r) * w), int(y0 * h)), (int((m + r) * w), h), 0, -1)
    if not inside.any():
        return None
    hsv = cv2.cvtColor(image, cv2.COLOR_RGB2HSV)
    fire = cv2.inRange(hsv, (3, 120, 130), (33, 255, 255)) & inside
    fire = cv2.morphologyEx(fire, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    return cv2.GaussianBlur(fire.astype(np.float32) / 255, (0, 0), 9)


def vary(cameras: list[str], moods: list[str]) -> list[str]:
    """The film's camera moves, none three times running and at most two in five pushing in (the first film: 40 of 56).
    Quiet moods hold or draw back, others travel sideways."""
    out, spare = [], len(cameras) * .4
    for k, (camera, mood) in enumerate(zip(cameras, moods)):
        camera = camera if camera in CAMERAS else "push_in"
        pushed = out.count("push_in")
        if (camera == "push_in" and pushed >= spare * (k + 3) / max(len(cameras), 1)) or out[-2:] == [camera] * 2:
            calm_ones = ("hold", "pull_out") if mood in ("silence", "sorrow", "peace") else ("pan_left", "pan_right", "pull_out")
            choice = [c for c in calm_ones if c not in out[-2:] and c != camera] or [c for c in CAMERAS if c not in out[-2:] and c != camera]
            camera = choice[k % len(choice)]
        out.append(camera)
    return out


def plan_cuts(scene: dict, start: float, end: float, line_starts: list[float], seen: dict, quick: bool = False) -> list[tuple]:
    """[(from second, None or (x, y, scale))]: the whole painting first, then, as lines begin, the face
    of the one who speaks (or the next face), and back. seen: {"people": [{"who", "box"}]}, fractions.
    quick: the upright Short, where every line brings a new view (its pictures stood still for ten seconds, 26 Dec 2026)."""
    faces = {p["who"]: p["box"] for p in seen.get("people", [])}
    cuts, turn = [(start, None)], 0
    if quick and not faces:
        faces = {"": [.3, .22, .7, .42]}      # upright pictures hold their people large in the upper part
    if not faces:
        return cuts
    for at, line in list(zip(line_starts, scene["lines"]))[1:]:
        at -= .15
        if at - cuts[-1][0] < (1.8 if quick else 5) or end - at < (1.5 if quick else 3.5):
            continue
        if cuts[-1][1] is not None and line["speaker"] not in faces:
            cuts.append((at, None))
            continue
        who = line["speaker"] if line["speaker"] in faces else list(faces)[turn % len(faces)]
        turn += 1
        x0, y0, x1, y1 = faces[who]
        focus = ((x0 + x1) / 2, (y0 + y1) / 2 + .10, float(np.clip(.36 / max(y1 - y0, .01), 1.25, 1.45)))
        cuts.append((at, None if cuts[-1][1] == focus else focus))
    return cuts


class Scene:
    """One painting filmed in several shots, cut hard as lines begin. Only the shot on screen is held
    in memory. The renderer sees it as one segment."""

    def __init__(self, image, depth, start, end, scene, W, H, seed, jolts=(), cuts=None, flames=None):
        self.image, self.depth, self.start, self.end = image, depth, start, end
        self.args, self.cuts, self.flames = (scene, W, H, seed, jolts), cuts or [(start, None)], flames
        self.now, self.shot = -1, None

    def _part(self, a: np.ndarray, focus: tuple, how: int) -> np.ndarray:
        h, w = a.shape[:2]
        x, y, z = focus
        pw, ph = int(w / z), int(h / z)
        left = min(max(int(x * w - pw / 2), 0), w - pw)
        top = min(max(int(y * h - ph / 2), 0), h - ph)
        return cv2.resize(a[top:top + ph, left:left + pw], (w, h), interpolation=how)

    def draw(self, t: float) -> np.ndarray:
        k = max([i for i, c in enumerate(self.cuts) if t >= c[0]], default=0)
        if k != self.now:
            scene, W, H, seed, jolts = self.args
            at, focus = self.cuts[k]
            until = self.cuts[k + 1][0] if k + 1 < len(self.cuts) else self.end
            img, dep, fl = self.image, self.depth, self.flames
            if focus:
                img = self._part(img, focus, cv2.INTER_LANCZOS4)
                dep = self._part(dep, focus, cv2.INTER_LINEAR) if dep is not None else None
                fl = self._part(fl, focus, cv2.INTER_LINEAR) if fl is not None else None
            camera = ("push_in", "hold", "pan_right", "pan_left")[(seed + k) % 4] if focus else scene.get("camera") if k == 0 else "pull_out"
            self.shot = Shot(img, dep, at, until, {**scene, "camera": camera}, W, H, seed, jolts, fl)
            self.now = k
        return self.shot.draw(t)


def short_titles(ass: Path, H: int, W: int, hook: str, source: str, end: float) -> None:
    """The words over an upright Short: the hook while the first line is spoken, the epic's name all through, and at the end
    where the whole story is. All inside the part of the screen that YouTube's own buttons leave free."""
    from shorts.stages.captions import escape, ts

    at = lambda y: f"\\an5\\pos({W // 2},{int(H * y)})"
    ev = [f"Dialogue: 2,{ts(0)},{ts(end)},Hook,,0,0,0,,{{{at(.105)}\\fs46\\bord4\\alpha&H20&}}{escape(source)}",
          f"Dialogue: 3,{ts(0)},{ts(3.2)},Hook,,0,0,0,,{{{at(.20)}\\fs112\\bord9\\fad(0,250)\\fscx106\\fscy106\\t(0,220,\\fscx100\\fscy100)}}{escape(hook)}",
          f"Dialogue: 3,{ts(max(0, end - 3.6))},{ts(end)},Hook,,0,0,0,,{{{at(.22)}\\fs92\\bord8\\fad(200,0)}}முழுக் கதை\\N{{\\fs62\\1c&HFFFFFF&}}BrahmaNadagam சேனலில்"]
    with open(ass, "a", encoding="utf-8") as f:
        f.write("\n".join(ev) + "\n")


def titles(ass: Path, H: int, W: int, title: str, series: str, at: tuple[float, float] | None,
           names: list[tuple[str, float]], end: float, source: str = "", author: str = "", low: bool = False) -> None:
    """Adds the title, the names of people when first seen, and the farewell to the captions file.
    The title stands in the upper part of the picture, or the lower (low) when a face is up there."""
    from shorts.stages.captions import escape, ts

    ev = []
    if source:     # which epic this is, on screen from first to last (a viewer learnt it only in minute 7, Dec 2026)
        corner = f"\\an7\\pos({int(W * .035)},{int(H * .055)})\\fad(500,500)"
        ev.append(f"Dialogue: 2,{ts(.4)},{ts(5.5)},Hook,,0,0,0,,{{{corner}\\fs{int(H * .06)}\\bord5}}{escape(author or source)}")
        ev.append(f"Dialogue: 2,{ts(6)},{ts(max(6.0, end - 3.4))},Hook,,0,0,0,,{{{corner}\\fs{int(H * .038)}\\bord3\\alpha&H30&}}{escape(source)}")
    if at:
        a, b = at
        y = .62 if low else .20
        ev.append(f"Dialogue: 3,{ts(a)},{ts(b)},Hook,,0,0,0,,{{\\an5\\pos({W // 2},{int(H * y)})\\fs{int(H * .15)}\\bord7\\blur1"
                  f"\\fad(700,600)\\fscx92\\fscy92\\t(0,{int((b - a) * 1000)},\\fscx104\\fscy104)}}{escape(title)}")
        ev.append(f"Dialogue: 3,{ts(a + .5)},{ts(b)},Outro,,0,0,0,,{{\\an5\\pos({W // 2},{int(H * (y + .14))})\\fs{int(H * .055)}"
                  f"\\fad(700,600)}}{escape(series)}")
        if author:
            ev.append(f"Dialogue: 3,{ts(a + .5)},{ts(b)},Hook,,0,0,0,,{{\\an5\\pos({W // 2},{int(H * (y + .22))})\\fs{int(H * .052)}\\bord5"
                      f"\\fad(700,600)}}{escape(author)}")
    for name, t in names:
        ev.append(f"Dialogue: 2,{ts(t)},{ts(t + 3.4)},Hook,,0,0,0,,{{\\an1\\move({int(W * .03)},{int(H * .74)},{int(W * .05)},{int(H * .74)},0,500)"
                  f"\\fs{int(H * .058)}\\bord5\\fad(400,500)}}{escape(name)}")
    ev.append(f"Dialogue: 2,{ts(max(0, end - 3.2))},{ts(end)},Hook,,0,0,0,,{{\\an5\\pos({W // 2},{int(H * .42)})\\fs{int(H * .06)}"
              f"\\fad(500,400)}}BrahmaNadagam\\N{{\\fs{int(H * .04)}}}Subscribe செய்யுங்கள்")
    with open(ass, "a", encoding="utf-8") as f:
        f.write("\n".join(ev) + "\n")
