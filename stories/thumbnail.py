"""The picture people see before they click, made automatically for every story.

Built the way thumbnails that get clicked are built:
  - faces with a strong feeling, large (the human moment of the story, close up);
  - baby Murugan beside it with his vel, in his own beautiful scene (nothing added around him);
  - very few, very large words on tilted colour plates (white on red, black on yellow), readable
    on a phone at a glance;
  - one question on a bright band that can only be answered by watching;
  - high contrast and saturation, darkened corners, a bright frame.
1280x720, under 2 MB.

design(): Gemini looks at the story's pictures and chooses the two pictures, where to crop them,
and the words. make(): draws it. for_story(): both, kept in script.json so a re-run draws the same.
Text is drawn by FFmpeg's subtitle renderer (libass), which shapes Tamil letters correctly."""
from __future__ import annotations

import io
import json
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from shorts.config import ROOT
from shorts.log import log

SIZE = (1280, 720)
BAND = 136          # height of the bottom band
SPLIT = 740         # where the story picture ends at the top; the edge slants to SPLIT - 110 at the band
LINE_CHARS = (16, 14)   # most letters on the red and the yellow plate (longer text is drawn smaller)
QUESTION_CHARS = 38

DESIGN_SYSTEM = """You design YouTube thumbnails for an illustrated Tamil story series in which baby Lord
Murugan helps ordinary people. You are shown the numbered pictures of one story and its script.
Choose what makes a viewer stop and click:
- story_scene: the picture with the strongest HUMAN feeling of today's story (shock, hurt, tears,
  anger, longing) on clearly visible faces. Never a picture with Murugan, never one without people.
- story_box: the part of that picture to show, as fractions of its width and height (left, top,
  right, bottom): close on the faces so they are large, keeping the whole of each face.
- murugan_scene: the picture in which baby Murugan looks most beautiful and is clearly holding or
  standing with his vel (spear), in a lovely setting. The vel must be visible.
- murugan_box: the part to show: his face, crown and upper body with the vel, and some of the scene.
- line1 and line2: the hook, in Tamil. Two short phrases that go together and make the viewer feel
  the story's moment (what was said, what happened, what it cost), e.g. "ஒரே வார்த்தை…" /
  "வீடே மௌனம்!". Everyday words, strong feeling, no names, nothing false or exaggerated beyond the
  story. line1 at most {l1} letters, line2 at most {l2} letters, counting spaces.
- question: one Tamil question about what Murugan does or asks in the story, which can only be
  answered by watching, e.g. "முருகன் கேட்ட அந்த ஒரு கேள்வி என்ன?". At most {q} letters. It must not
  give the answer away.
Tamil script only in the three texts: no English letters, digits, emoji or quotation marks."""
# The epics series: ONE strong picture and two to four words (Dec 2026: simple designs read best on a phone).
EPIC_CHARS = 12
EPIC_DESIGN_SYSTEM = """You design YouTube thumbnails for a Tamil series that tells the little-known stories of
the Mahabharata and the Ramayana. A viewer decides in one second whether to click, so the picture
must show one large real-looking face and one thing that seems impossible. You are shown the numbered
pictures of one story and its script. A bright band naming the epic is added above the picture, the words
stand in one line across its foot. Choose ONE picture and very few words that make a viewer need to know more:
- scene: the picture with the strongest drama on clearly visible faces: a confrontation of two
  people (a curse, an accusation, shock) if there is one, else one powerful face.
- box: the part to show, as fractions of its width and height (left, top, right, bottom): faces
  large and whole with crown or hair, hands that point kept in, empty floor and sky cut away. The
  lowest fifth is covered by the words: no face and no pointing hand there.
- line1 and line2: the hook, in Tamil, TWO TO FOUR WORDS IN ALL, each line at most {n} letters
  counting spaces, e.g. "யமனுக்கே" / "சாபமா?". True to the story, answered by the episode, and never
  giving the answer away.
Tamil script only: no English letters, digits, emoji or quotation marks."""
BADGE = {"mahabharata": "மகாபாரத உண்மைக் கதை", "ramayana": "ராமாயண உண்மைக் கதை"}     # the first word is red
EPIC_SCHEMA = {
    "type": "object",
    "properties": {"scene": {"type": "integer"}, "box": {"type": "array", "items": {"type": "number"}},
                   "line1": {"type": "string"}, "line2": {"type": "string"}},
    "required": ["scene", "box", "line1", "line2"], "additionalProperties": False,
}
REVIEW_SYSTEM = """You are the strict art director of a large YouTube channel. You see one finished thumbnail of a
Tamil series on the Mahabharata and the Ramayana, first large, then as small as on a phone. Judge what you SEE.
- faults: every visible fault, each in a few words: a face or hand that is deformed (count the fingers), uneven eyes, a face, crown
  or pointing hand cut off or covered by words, words hard to read at phone size, Tamil letters broken or cut off, a visible
  edge, strip or box behind the words, anything modern, a dull or empty picture, faces too small. An empty list if there are none.
- score: 1 to 10: would a Tamil viewer stop scrolling for it? 8 = as strong as the best film posters; 5 = ordinary."""
REVIEW_SCHEMA = {
    "type": "object",
    "properties": {"faults": {"type": "array", "items": {"type": "string"}}, "score": {"type": "integer"}},
    "required": ["faults", "score"], "additionalProperties": False,
}
DESIGN_SCHEMA = {
    "type": "object",
    "properties": {
        "story_scene": {"type": "integer"}, "story_box": {"type": "array", "items": {"type": "number"}},
        "murugan_scene": {"type": "integer"}, "murugan_box": {"type": "array", "items": {"type": "number"}},
        "line1": {"type": "string"}, "line2": {"type": "string"}, "question": {"type": "string"}},
    "required": ["story_scene", "story_box", "murugan_scene", "murugan_box", "line1", "line2", "question"],
    "additionalProperties": False,
}
_TAMIL = re.compile(r"^[஀-௿\s.,;!?…-]+$")


def _box(values, min_w: float, min_h: float) -> tuple[float, float, float, float]:
    """A usable crop box from the model's numbers: in range, the right way round, not too small."""
    v = [min(1.0, max(0.0, float(x))) for x in (list(values) + [0, 0, 1, 1])[:4]]
    left, top, right, bottom = min(v[0], v[2]), min(v[1], v[3]), max(v[0], v[2]), max(v[1], v[3])
    for size, lo_hi in ((min_w, "x"), (min_h, "y")):
        a, b = (left, right) if lo_hi == "x" else (top, bottom)
        if b - a < size:                       # grow around the centre, staying inside the picture
            c = (a + b) / 2
            a, b = max(0.0, c - size / 2), min(1.0, c + size / 2)
            a, b = (max(0.0, b - size), b) if b == 1.0 else (a, min(1.0, a + size))
        left, right, top, bottom = (a, b, top, bottom) if lo_hi == "x" else (left, right, a, b)
    return left, top, right, bottom


def check(design: dict, script: dict) -> list[str]:
    """What is wrong with a design (empty = usable)."""
    problems, scenes = [], script["scenes"]
    if script.get("series") == "epics":
        if not 1 <= int(design.get("scene", 0)) <= len(scenes) or not scenes[int(design["scene"]) - 1]["characters"]:
            problems.append(f"scene must be the number (1 to {len(scenes)}) of a picture with people")
        for key in ("line1", "line2"):
            text = design.get(key, "").strip()
            if not text or not _TAMIL.match(text) or len(text) > EPIC_CHARS:
                problems.append(f"{key} must be Tamil script only, at most {EPIC_CHARS} letters")
        if not 2 <= len(f"{design.get('line1', '')} {design.get('line2', '')}".split()) <= 4:
            problems.append("two to four words in all")
        return problems
    for key in ("story_scene", "murugan_scene"):
        if not 1 <= int(design.get(key, 0)) <= len(scenes):
            problems.append(f"{key} must be a picture number from 1 to {len(scenes)}")
    hero = script.get("hero", "murugan")
    if not problems:
        without = [sc for sc in scenes if sc["characters"] and hero not in sc["characters"]]
        if without and hero in scenes[design["story_scene"] - 1]["characters"]:
            problems.append(f"story_scene must be a picture WITHOUT {'Murugan' if hero == 'murugan' else 'the hero ' + hero} "
                            "(the human moment)")
        if hero not in scenes[design["murugan_scene"] - 1]["characters"]:
            problems.append("murugan_scene must be a picture with baby Murugan in it" if hero == "murugan" else
                            f"murugan_scene must be a picture with the hero ({hero}) in it")
    for key, limit in (("line1", LINE_CHARS[0]), ("line2", LINE_CHARS[1]), ("question", QUESTION_CHARS)):
        text = design.get(key, "").strip()
        if not text or not _TAMIL.match(text):
            problems.append(f"{key} must be Tamil script only")
        elif len(text) > limit:
            problems.append(f"{key} is {len(text)} letters; at most {limit}")
    return problems


def design(script: dict, pictures: list[Path], ask) -> dict:
    """ask: (system, user, schema, images) -> dict. Returns a checked design."""
    images = []
    for i, p in enumerate(pictures, 1):
        buf = io.BytesIO()
        Image.open(p).convert("RGB").resize((448, 256)).save(buf, "JPEG", quality=80)
        images.append((f"picture {i}", buf.getvalue()))
    listing = "\n".join(f"picture {i}: {sc['picture']}\n" + "\n".join(f"   {l['text']}" for l in sc["lines"])
                        for i, sc in enumerate(script["scenes"], 1))
    epic = script.get("series") == "epics"
    if epic:
        system = EPIC_DESIGN_SYSTEM.format(n=EPIC_CHARS)
    else:
        system = DESIGN_SYSTEM.format(l1=LINE_CHARS[0], l2=LINE_CHARS[1], q=QUESTION_CHARS)
    user, problems = f"Story: {script['title_ta']} ({script.get('title_en', '')})\n\n{listing}", []
    for _ in range(3):
        d = ask(system, user + ("\n\nYour last answer had these problems, fix them:\n- " + "\n- ".join(problems) if problems else ""),
                EPIC_SCHEMA if epic else DESIGN_SCHEMA, images)
        problems = check(d, script)
        if not problems and epic:
            d["box"] = list(_box(d["box"], 0.6, 0.6))
            return d
        if not problems:
            # The model draws its boxes tight around the faces. Room is added so that nothing is cut:
            # to the right of the story picture (the slanted edge hides its lower right corner), and
            # above and beside Murugan (the tip of his vel and his crown must be whole).
            s, m = d["story_box"], d["murugan_box"]
            d["story_box"] = list(_box([s[0] - 0.06, s[1] - 0.04, s[2] + 0.16, s[3] + 0.12], 0.6, 0.7))
            d["murugan_box"] = list(_box([m[0] - 0.08, m[1] - 0.10, m[2] + 0.05, m[3]], 0.42, 0.68))
            return d
        log.warning("  thumbnail design rejected: %s", "; ".join(problems)[:200])
    raise RuntimeError("no usable thumbnail design: " + "; ".join(problems))


def review(path: Path, ask) -> tuple[int, list[str]]:
    """(score, faults) of a finished thumbnail, seen large and at phone size."""
    im, images = Image.open(path).convert("RGB"), []
    for label, size in (("large", SIZE), ("phone size", (336, 189))):
        buf = io.BytesIO()
        im.resize(size, Image.LANCZOS).save(buf, "JPEG", quality=90)
        images.append((label, buf.getvalue()))
    a = ask(REVIEW_SYSTEM, "Judge this thumbnail.", REVIEW_SCHEMA, images)
    return max(1, min(10, int(a["score"]))), [str(f) for f in a["faults"]][:8]


def _best_epic(folder: Path, script: dict, ideas: list[tuple[Path, dict]], ask, ffmpeg: Path) -> dict:
    """A thumbnail from each photograph made for it, each judged; the best one's design. A judge that does
    not answer never stops the video: the design that was chosen first is then used."""
    told, tries, left = [l for sc in script["scenes"] for l in sc["lines"]], [], list(ideas)
    while left:
        try:
            d = design({**script, "scenes": [{"picture": t["picture"], "characters": t["characters"], "lines": told if k == 0 else []}
                                             for k, (_, t) in enumerate(left)]}, [p for p, _ in left], ask)
        except Exception:  # noqa: BLE001 -- a later idea may fail when one is ready already
            if not tries:
                raise
            break
        path, _ = left.pop(d["scene"] - 1)
        d["picture"], d["scene"] = path.stem, 1
        try:
            draft = make_epic(folder / "thumbnail_draft.jpg", path, tuple(d["box"]), d["line1"], d["line2"], ffmpeg, BADGE.get(script.get("epic"), ""))
            score, faults = review(draft, ask)
        except Exception as e:  # noqa: BLE001
            log.warning("  thumbnail not judged: %s", str(e)[:160])
            tries.append((0, d))
            break
        d["review"] = {"score": score, "faults": faults}
        log.info("  thumbnail from %s: %d/10 %s", path.stem, score, "; ".join(faults)[:200])
        tries.append((score - 2 * len(faults), d))
        if score >= 8 and not faults:
            break
    (folder / "thumbnail_draft.jpg").unlink(missing_ok=True)
    best = max(tries, key=lambda x: x[0])[1]
    if best.get("review", {}).get("faults"):
        log.warning("  the best thumbnail still has faults, look at it before publishing: %s", "; ".join(best["review"]["faults"])[:300])
    return best


def for_story(folder: Path, script: dict, pictures: list[Path], ask, ffmpeg: Path) -> Path:
    """The story's thumbnail (<folder>/thumbnail.jpg). The design is kept in script.json ("thumbnail"):
    change its words or boxes there by hand and run again to redraw."""
    if not script.get("thumbnail"):
        ideas = [(folder / "pictures" / f"{t['name']}.png", t) for t in script.get("thumb_pictures") or []]
        ideas = [(p, t) for p, t in ideas if p.exists()]
        if ideas and script.get("series") == "epics":     # the photographs made for it, not the film's paintings
            script["thumbnail"] = _best_epic(folder, script, ideas, ask, ffmpeg)
        else:
            script["thumbnail"] = design(script, pictures, ask)
        (folder / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=1), encoding="utf-8")
    d = script["thumbnail"]
    if script.get("series") == "epics":
        own = folder / "pictures" / f"{d.get('picture', '')}.png"
        return make_epic(folder / "thumbnail.jpg", own if own.exists() else pictures[d["scene"] - 1], tuple(d["box"]),
                         d["line1"], d["line2"], ffmpeg, d.get("badge") or BADGE.get(script.get("epic"), ""))
    return make(folder / "thumbnail.jpg", (pictures[d["story_scene"] - 1], tuple(d["story_box"])),
                (pictures[d["murugan_scene"] - 1], tuple(d["murugan_box"])), d["line1"], d["line2"], d["question"], ffmpeg)


def _crop(path: Path, box: tuple[float, float, float, float], size: tuple[int, int]) -> Image.Image:
    """The part of the picture given as fractions (left, top, right, bottom), filled to `size`."""
    im = Image.open(path).convert("RGB")
    w, h = im.size
    part = im.crop((int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h)))
    scale = max(size[0] / part.width, size[1] / part.height)
    part = part.resize((round(part.width * scale), round(part.height * scale)), Image.LANCZOS)
    left, top = (part.width - size[0]) // 2, (part.height - size[1]) // 5   # what is trimmed comes mostly off the bottom: heads stay
    return part.crop((left, top, left + size[0], top + size[1]))


def _finish(im: Image.Image) -> Image.Image:
    """Punch: sharper, darker corners, a fine grain so flat areas don't look plastic."""
    im = im.filter(ImageFilter.UnsharpMask(radius=2, percent=90, threshold=2))
    w, h = im.size
    corners = Image.new("L", (w // 8, h // 8), 0)
    cd = ImageDraw.Draw(corners)
    for i in range(40):
        f = i / 40
        cd.ellipse([-w / 8 * 0.25 * (1 - f) + w / 16 * f * 0.2, -h / 8 * 0.25 * (1 - f) + h / 16 * f * 0.2,
                    w / 8 * (1.25 - 0.25 * f) - w / 16 * f * 0.2, h / 8 * (1.25 - 0.25 * f) - h / 16 * f * 0.2], fill=int(255 * f ** 0.5))
    corners = corners.resize((w, h), Image.BICUBIC).filter(ImageFilter.GaussianBlur(40))
    im = Image.composite(im, ImageEnhance.Brightness(im).enhance(0.45), corners)
    grain = Image.effect_noise((w, h), 14).convert("RGB")
    return Image.blend(im, grain, 0.045)


def _fit(text: str, size: int, comfortable: int) -> int:
    """The font size for a line: full size up to `comfortable` letters, smaller for longer lines."""
    return size if len(text) <= comfortable else max(int(size * 0.6), int(size * comfortable / len(text)))


def make(out: Path, story: tuple[Path, tuple], murugan: tuple[Path, tuple], line1: str, line2: str, question: str,
         ffmpeg: Path) -> Path:
    """story / murugan: (picture, crop box as fractions). line1 on a red plate, line2 on a yellow one,
    the question on the bright bottom band."""
    top_h = SIZE[1] - BAND
    # Murugan in his own scene (a temple at dusk, a garden...): no added rays, sparkles or symbols.
    canvas = Image.new("RGB", SIZE, "black")
    right_w = SIZE[0] - SPLIT + 110
    right = ImageEnhance.Contrast(ImageEnhance.Color(_crop(murugan[0], murugan[1], (right_w, top_h))).enhance(1.3)).enhance(1.08)
    canvas.paste(right, (SPLIT - 110, 0))
    left = ImageEnhance.Contrast(ImageEnhance.Color(_crop(story[0], story[1], (SPLIT, top_h))).enhance(1.45)).enhance(1.18)
    edge = Image.new("L", (SPLIT, top_h), 0)
    ImageDraw.Draw(edge).polygon([(0, 0), (SPLIT, 0), (SPLIT - 110, top_h), (0, top_h)], fill=255)
    canvas.paste(left, (0, 0), edge)
    draw = ImageDraw.Draw(canvas)
    draw.line([(SPLIT + 3, -4), (SPLIT - 107, top_h)], fill=(255, 214, 40), width=20)   # the slanted edge: gold, then white
    draw.line([(SPLIT, -4), (SPLIT - 110, top_h)], fill=(255, 255, 255), width=10)
    canvas = _finish(canvas)

    over = Image.new("RGBA", SIZE, (0, 0, 0, 0))
    od = ImageDraw.Draw(over)
    for i in range(BAND):                           # the bottom band: bright yellow, a little deeper lower down
        od.line([(0, top_h + i), (SIZE[0], top_h + i)], fill=(255, int(232 - 44 * i / BAND), int(40 - 40 * i / BAND), 255))
    od.rectangle([0, top_h - 10, SIZE[0], top_h], fill=(150, 0, 0, 255))                 # a dark red line above it
    od.rectangle([0, 0, SIZE[0] - 1, SIZE[1] - 1], outline=(150, 0, 0, 255), width=9)    # the frame
    canvas = Image.alpha_composite(canvas.convert("RGBA"), over).convert("RGB")

    work = out.parent
    work.mkdir(parents=True, exist_ok=True)
    base = work / "thumbnail_base.png"
    canvas.save(base)
    red, yellow = _fit(line1, 80, 13), _fit(line2, 96, 11)
    ask_size = _fit(question, 86, 34)
    y2 = top_h - 44 - int(yellow * 1.42)            # the yellow plate sits just above the band; the red one above it
    y1 = y2 - int(red * 1.42) - 14
    ass = work / "thumbnail.ass"
    ass.write_text(f"""[Script Info]
ScriptType: v4.00+
PlayResX: {SIZE[0]}
PlayResY: {SIZE[1]}
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Red,Mukta Malar ExtraBold,{red},&H00FFFFFF,&H00FFFFFF,&H001010D0,&H00000000,-1,0,0,0,100,100,0,0,3,7,5,7,0,0,0,1
Style: Yellow,Mukta Malar ExtraBold,{yellow},&H00000000,&H00000000,&H0000E6FF,&H00000000,-1,0,0,0,100,100,0,0,3,7,5,7,0,0,0,1
Style: Ask,Mukta Malar ExtraBold,{ask_size},&H00000070,&H00000070,&H00FFFFFF,&H00000000,-1,0,0,0,100,100,0,0,1,5,0,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:10.00,Red,,0,0,0,,{{\\pos(30,{y1})\\frz3}}{line1}
Dialogue: 1,0:00:00.00,0:00:10.00,Yellow,,0,0,0,,{{\\pos(30,{y2})\\frz3}}{line2}
Dialogue: 2,0:00:00.00,0:00:10.00,Ask,,0,0,0,,{{\\pos({SIZE[0] // 2},{top_h + BAND // 2 - 2})}}{question}
""", encoding="utf-8")
    fonts = (ROOT / "assets" / "fonts").relative_to(ROOT).as_posix()
    subprocess.run([str(ffmpeg), "-y", "-loglevel", "error", "-loop", "1", "-t", "1", "-i", str(base.relative_to(ROOT)), "-vf",
                    f"ass={ass.relative_to(ROOT).as_posix()}:fontsdir={fonts}", "-frames:v", "1", "-q:v", "2",
                    str(out.relative_to(ROOT))], check=True, cwd=ROOT)
    return out


def _letters(text: str, size: int, work: Path, ffmpeg: Path) -> Image.Image:
    """One line of Tamil as a mask, cut to its width (libass joins the letters correctly on every machine)."""
    ass, png = work / "thumbnail.ass", work / "thumbnail_letters.png"
    ass.write_text(f"""[Script Info]
ScriptType: v4.00+
PlayResX: 2400
PlayResY: 400
WrapStyle: 2
YCbCr Matrix: None

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: W,Mukta Malar ExtraBold,{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:10.00,W,,0,0,0,,{{\\pos(1200,200)}}{text}
""", encoding="utf-8")
    fonts = (ROOT / "assets" / "fonts").relative_to(ROOT).as_posix()
    subprocess.run([str(ffmpeg), "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=black:s=2400x400:d=1", "-vf",
                    f"format=gbrp,ass={ass.relative_to(ROOT).as_posix()}:fontsdir={fonts}", "-frames:v", "1",
                    str(png.relative_to(ROOT))], check=True, cwd=ROOT)
    mask = Image.open(png).convert("L")
    left, _, right, _ = mask.getbbox()
    mask = mask.crop((left, 0, right, mask.height))        # full height, so that words side by side share one line
    png.unlink(missing_ok=True)
    return mask


def _write(canvas: Image.Image, parts: list[tuple[str, tuple, tuple]], middle: int, width: int, height: int,
           outline: int, edge: tuple, work: Path, ffmpeg: Path) -> None:
    """Words side by side, centred, as large as width and height allow. Each has its colour at the top and at
    the foot of the letters; a thick outline and a close shadow make them readable on any picture, so that
    no dark layer is ever laid over the faces."""
    masks = [_letters(p[0], 240, work, ffmpeg) for p in parts]
    ink = [m.getbbox() for m in masks]
    masks = [m.crop((0, min(b[1] for b in ink), m.width, max(b[3] for b in ink))) for m in masks]
    gap = 62
    scale = min(width / (sum(m.width for m in masks) + gap * (len(masks) - 1)), height / max(m.height for m in masks))
    x = (SIZE[0] - scale * (sum(m.width for m in masks) + gap * (len(masks) - 1))) / 2
    tall = max(m.height for m in masks) * scale
    whole, fill = Image.new("L", SIZE), Image.new("RGB", SIZE)
    for m, (_, top, foot) in zip(masks, parts):
        m = m.resize((round(m.width * scale), round(m.height * scale)), Image.LANCZOS)
        ramp = Image.new("RGB", (1, m.height))
        ramp.putdata([tuple(round(a + (b - a) * y / m.height) for a, b in zip(top, foot)) for y in range(m.height)])
        at = (round(x), round(middle - tall / 2))
        fill.paste(ramp.resize(m.size), at)
        whole.paste(m, at)
        x += m.width + gap * scale
    if outline:
        # drawn at twice the size and round, so the outline has no corners
        big = whole.resize((SIZE[0] * 2, SIZE[1] * 2), Image.LANCZOS).filter(ImageFilter.GaussianBlur(outline * 0.9))
        border = big.point([min(255, max(0, (v - 8) * 14)) for v in range(256)]).resize(SIZE, Image.LANCZOS)
        shadow = Image.new("L", SIZE)
        shadow.paste(border.filter(ImageFilter.GaussianBlur(5)), (0, 5))
        canvas.paste((0, 0, 0), (0, 0), shadow.point([int(v * 0.75) for v in range(256)]))
        canvas.paste(edge, (0, 0), border)
    canvas.paste(fill, (0, 0), whole)


def _without_black_foot(im: Image.Image) -> Image.Image:
    """The picture without a black strip along its foot (a painter leaves one when asked for room for words)."""
    rows = list(im.convert("L").resize((1, im.height), Image.BOX).getdata())
    end = im.height
    while end > im.height * 0.6 and rows[end - 1] < 14:
        end -= 1
    return im if end > im.height * 0.97 else im.crop((0, 0, im.width, end - int(im.height * 0.02)))


def make_epic(out: Path, picture: Path, box: tuple, line1: str, line2: str, ffmpeg: Path, badge: str = "") -> Path:
    """A crimson band with the epic's name in gold and white, one bright picture with large faces, the words
    across its foot. Nothing dark is laid over the picture: the owner wants the faces and the words both seen
    (25 Dec 2026). The band stands above the picture, never on it: it hid Yama's crown."""
    W, H = SIZE
    band = 116 if badge else 0
    work = out.parent
    clean = work / "thumbnail_base.png"
    _without_black_foot(Image.open(picture).convert("RGB")).save(clean)
    im = _crop(clean, box, (W, H - band))
    im = ImageEnhance.Contrast(ImageEnhance.Color(ImageEnhance.Brightness(im).enhance(1.14)).enhance(1.08)).enhance(0.97)
    canvas = Image.new("RGB", SIZE, "black")
    canvas.paste(_finish(im), (0, band))
    if badge:
        ramp = Image.new("RGB", (1, band))
        ramp.putdata([tuple(round(a + (b - a) * y / band) for a, b in zip((196, 8, 22), (112, 0, 14))) for y in range(band)])
        canvas.paste(ramp.resize((W, band)), (0, 0))
        ImageDraw.Draw(canvas).rectangle([0, band - 7, W, band - 1], fill=(255, 200, 40))
        epic, _, rest = badge.partition(" ")
        _write(canvas, [(epic, (255, 246, 130), (255, 186, 0)), (rest, (255, 255, 255), (255, 255, 255))],
               (band - 7) // 2, 1180, 84, 5, (60, 0, 6), work, ffmpeg)
    _write(canvas, [(line1, (255, 255, 255), (255, 255, 255)), (line2, (255, 246, 90), (255, 190, 0))],
           H - 84, 1210, 148, 11, (0, 0, 0), work, ffmpeg)
    canvas.save(out, quality=95, subsampling=0)
    return out


