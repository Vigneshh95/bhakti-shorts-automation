"""The moving picture of an epic story: a camera that travels INTO each painting.

With the painting's depth map (made on Kaggle beside it, scene_NN.depth.png) near things move more
than far ones, so a still picture gains real depth. On top, per scene from the script's plan: air
("fx": embers, dust, mist, rain, glow), a jolt and a flash when a drum or thunder strikes, the title
after the opening, and each person's name when first seen. No depth map: the same moves, flat."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

CAMERAS = ["push_in", "pull_out", "pan_left", "pan_right", "rise", "hold"]
FX = ["none", "embers", "dust", "mist", "rain", "glow"]
HEADROOM = 1.12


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
    """A wide, seamless sheet of soft fog (uint8 gray), heavier near the ground."""
    out = np.zeros((H // 4, W // 2), np.float32)
    for cells, amp in ((4, 1.0), (8, .6), (16, .3)):
        g = rng.random((cells, cells * 2)).astype(np.float32)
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
        self.sprites = {}
        for r in set(self.r.tolist()):
            yy, xx = np.mgrid[-3 * r:3 * r + 1, -3 * r:3 * r + 1].astype(np.float32)
            g = np.exp(-(xx ** 2 + yy ** 2) / (2 * (r * .9) ** 2)) * .6 + np.exp(-(xx ** 2 + yy ** 2) / (2 * (r * .35) ** 2)) * .6
            self.sprites[r] = np.clip(g, 0, 1)[..., None] * np.float32(self.color)

    def draw(self, img: np.ndarray, t: float) -> None:
        W, H = self.W, self.H
        if self.sheet is not None:
            sw = self.sheet.shape[1]
            a, b = int(t * 9) % sw, int(sw - t * 5) % sw
            fog = cv2.addWeighted(np.roll(self.sheet, -a, axis=1), .30, np.roll(self.sheet, -b, axis=1)[:, ::-1], .22, 0)
            fog = cv2.resize(fog, (W, H), interpolation=cv2.INTER_LINEAR)
            cv2.add(img, cv2.cvtColor(fog, cv2.COLOR_GRAY2RGB), dst=img)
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
                 seed: int, jolts: list[tuple[str, float]] = ()):
        self.start, self.end, self.W, self.H, self.jolts = start, end, W, H, list(jolts)
        MH, MW = image.shape[:2]
        self.image = image
        d = depth if depth is not None else np.full((MH, MW), .5, np.float32)
        oy, ox = (MH - H) // 2, (MW - W) // 2
        d = d[oy:oy + H, ox:ox + W].astype(np.float32)
        self.X, self.Y = np.meshgrid(np.arange(W, dtype=np.float32) + ox, np.arange(H, dtype=np.float32) + oy)
        cx, cy = MW / 2, MH * .46
        # zoom field: far things grow a little, near ones more; shift field: near and far slide apart
        z = .045 + .075 * d
        self.zx, self.zy = ((cx - self.X) * z).astype(np.float32), ((cy - self.Y) * z).astype(np.float32)
        self.shift = (18 + 46 * (d - .35)).astype(np.float32)
        self.camera = scene.get("camera") if scene.get("camera") in CAMERAS else "push_in"
        self.air = Air(scene.get("fx", "none"), W, H, seed)
        self.phase = seed % 7

    def _pose(self, t: float) -> tuple[float, float, float]:
        """(zoom 0..1, sideways -1..1, up -1..1): slow, never quite still."""
        p = min(max((t - self.start) / max(self.end - self.start, .1), 0), 1)
        e = .7 * p + .3 * p * p * (3 - 2 * p)
        sway, bob = .16 * np.sin(t * .42 + self.phase), .12 * np.sin(t * .33 + 2 * self.phase)
        return {"push_in": (e, sway, bob), "pull_out": (1 - e, sway, bob), "pan_left": (.35 + .2 * e, .95 - 1.9 * e, bob),
                "pan_right": (.35 + .2 * e, -.95 + 1.9 * e, bob), "rise": (.3 + .3 * e, sway, .95 - 1.9 * e),
                "hold": (.25 + .15 * e, sway, bob)}[self.camera]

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
        mx = cv2.addWeighted(self.zx, zoom, self.shift, sx, 0)
        my = cv2.addWeighted(self.zy, zoom, self.shift, sy * .6, 0)
        img = cv2.remap(self.image, cv2.add(self.X, mx), cv2.add(self.Y, my), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        self.air.draw(img, t)
        if flash > .02:
            img = cv2.convertScaleAbs(img, alpha=1 + flash * .9, beta=70 * flash)
        return img


def titles(ass: Path, H: int, W: int, title: str, series: str, at: tuple[float, float] | None,
           names: list[tuple[str, float]], end: float) -> None:
    """Adds the title, the names of people when first seen, and the farewell to the captions file."""
    from shorts.stages.captions import escape, ts

    ev = []
    if at:
        a, b = at
        ev.append(f"Dialogue: 3,{ts(a)},{ts(b)},Hook,,0,0,0,,{{\\an5\\pos({W // 2},{int(H * .46)})\\fs{int(H * .15)}\\bord7\\blur1"
                  f"\\fad(700,600)\\fscx92\\fscy92\\t(0,{int((b - a) * 1000)},\\fscx104\\fscy104)}}{escape(title)}")
        ev.append(f"Dialogue: 3,{ts(a + .5)},{ts(b)},Outro,,0,0,0,,{{\\an5\\pos({W // 2},{int(H * .62)})\\fs{int(H * .055)}"
                  f"\\fad(700,600)}}{escape(series)}")
    for name, t in names:
        ev.append(f"Dialogue: 2,{ts(t)},{ts(t + 3.4)},Hook,,0,0,0,,{{\\an1\\move({int(W * .03)},{int(H * .74)},{int(W * .05)},{int(H * .74)},0,500)"
                  f"\\fs{int(H * .058)}\\bord5\\fad(400,500)}}{escape(name)}")
    ev.append(f"Dialogue: 2,{ts(max(0, end - 3.2))},{ts(end)},Hook,,0,0,0,,{{\\an5\\pos({W // 2},{int(H * .42)})\\fs{int(H * .06)}"
              f"\\fad(500,400)}}BrahmaNadagam\\N{{\\fs{int(H * .04)}}}Subscribe செய்யுங்கள்")
    with open(ass, "a", encoding="utf-8") as f:
        f.write("\n".join(ev) + "\n")
