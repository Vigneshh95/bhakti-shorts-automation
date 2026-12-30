"""Puts a ready kit together: its pictures whole and still with soft changes between them, its
finished sound, and the captions in time with the voice."""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from shorts import ffmpeg
from shorts.config import load_config
from shorts.effects import enabled_effects
from shorts.log import log
from shorts.stages import captions, render as render_stage, visuals
from shorts.stages.audio import TimedWord, _measure_loudnorm


def _look(cfg: dict) -> dict:
    fx = cfg["effects"]
    fx["particles"].update(count=25, opacity=.5)
    fx["vignette"]["strength"] = .2
    fx["watermark"].update(lines=["BrahmaNadagam"], position_y=.86)
    fx["hook"].update(duration_s=2.6, position_y=.13)
    fx["outro"]["enabled"] = fx["fade"]["enabled"] = False
    fx["grade"].update(warmth=0, saturation=1.03, contrast=1.02)
    fx["bloom"]["strength"] = .1
    fx["transition"].update(style="crossfade", duration_s=.35)
    cfg["captions"].update(size=80, highlight_text="#FFD84D", highlight_box="#000000", position_y=.76, max_chars=24, outline=6, hold_s=.7)
    return cfg


def _frame(path: Path, size: tuple[int, int]) -> np.ndarray:
    import cv2

    im = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)
    if im is None:
        raise RuntimeError(f"the picture {path.name} can't be read")
    W, H = size
    k = max(W / im.shape[1], H / im.shape[0])
    im = cv2.resize(cv2.cvtColor(im, cv2.COLOR_BGR2RGB), (round(im.shape[1] * k), round(im.shape[0] * k)), interpolation=cv2.INTER_LANCZOS4)
    y, x = (im.shape[0] - H) // 2, (im.shape[1] - W) // 2
    return im[y:y + H, x:x + W].astype(np.float32) / 255


OPENING = (1.8, 2.6)          # seconds that Murugan is seen first, while the first words are said


def with_opening(shots: list, first_line_ends: float) -> list:
    """The kit's pictures after the opening one; a picture that would be left under a second is not shown."""
    until = round(min(max(first_line_ends, OPENING[0]), OPENING[1]), 2)
    ends = [at for _, at in shots[1:]] + [float("inf")]
    return [(None, 0.0)] + [(n, max(at, until)) for (n, at), end in zip(shots, ends) if end - max(at, until) >= 1]


def render(kit: Path, out: Path, work: Path, opening: Path | None = None) -> Path:
    """opening: a picture of Murugan shown first. Raises if the kit is incomplete or the finished film isn't right."""
    info = json.loads((kit / "kit.json").read_text(encoding="utf-8"))
    cfg = _look(load_config())
    W, H, dur = cfg["video"]["width"], cfg["video"]["height"], info["dur"]
    words = [TimedWord(**w) for w in info["words"]]
    if not words or not info["shots"] or not 29 <= dur <= 60:
        raise RuntimeError(f"kit {kit.name} is not complete ({len(words)} words, {len(info['shots'])} pictures, {dur:.0f} s)")
    work.mkdir(parents=True, exist_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)

    effects, segments = enabled_effects(cfg["effects"]), []
    shots = with_opening(info["shots"], info["spans"][0][1]) if opening else info["shots"]
    ends = [at for _, at in shots[1:]] + [dur]
    for (name, at), end in zip(shots, ends):
        f = _frame(kit / name if name else opening, (W, H))
        for e in effects:
            if e.has_bake:
                f = e.bake(f)
        segments.append(visuals.Segment((np.clip(f, 0, 1) * 255 + .5).astype(np.uint8), at, end, 1.0, 1.0, (0, 0)))

    ass = captions.build_ass(words, dur, cfg, info["hook"]).replace("\\bord15", "\\bord7")   # gold word, no thick box
    if info.get("tag"):
        a, b = info["tag_span"]
        ass += (f"Dialogue: 2,{captions.ts(max(a, 2.7))},{captions.ts(max(b, 5.5))},Outro,,0,0,0,,"
                f"{{\\an5\\pos({W // 2},{round(H * .12)})\\fad(300,300)}}{captions.escape(info['tag'])}\n")
    (work / "captions.ass").write_text(ass, encoding="utf-8-sig")

    ff = cfg["paths"]["ffmpeg"]
    mix = Path(shutil.copy2(kit / "sound.m4a", work / "sound.m4a"))      # the renderer reads it from its work folder
    sound = SimpleNamespace(duration=dur, mix_path=mix, loudnorm_filter=_measure_loudnorm(ff, mix, cfg["audio"]))
    render_stage.render(segments, effects, work / "captions.ass", sound, cfg, work, out)
    check(out, dur, ff)
    return out


def check(film: Path, dur: float, ff: Path) -> None:
    """The film as it will be uploaded: its length, its size and how loud it is."""
    report = ffmpeg.run(ff, ["-i", str(film), "-map", "0:v:0", "-map", "0:a:0", "-af", "ebur128=peak=true", "-f", "null", "-"])
    size = re.search(r"Video: .*?(\d{3,4})x(\d{3,4})", report)
    length = re.search(r"Duration: (\d+):(\d+):([\d.]+)", report)
    loud = re.findall(r"I:\s+(-?[\d.]+) LUFS", report)
    if not (size and length and loud):
        raise RuntimeError("the finished film can't be read")
    seconds = int(length[1]) * 3600 + int(length[2]) * 60 + float(length[3])
    problems = [p for p, wrong in [
        (f"size {size[1]}x{size[2]}", (size[1], size[2]) != ("1080", "1920")),
        (f"length {seconds:.1f} s instead of {dur:.1f} s", abs(seconds - dur) > .5),
        (f"loudness {loud[-1]} LUFS", not -16 <= float(loud[-1]) <= -12.5)] if wrong]
    if problems:
        raise RuntimeError("the finished film is not right: " + "; ".join(problems))
    log.info("  film checked: %sx%s, %.1f s, %s LUFS", size[1], size[2], seconds, loud[-1])
