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
import shutil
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
# The story chooses its theme (owner, 25 Dec 2026): the light and colours of its own place and feeling. The layout
# never changes, so the series is known at a glance; the band, its line and the second word take the theme's colours.
# light: for the painter. band: top and foot of the band. line: under the band. word: the coloured letters, top and
# foot. edge: around the letters on the band.
THEMES = {
    "fire": {"for": "a curse, wrath, revenge, a sacrifice, the court of Yama",
             "light": "roaring orange flames and flying sparks fill the background, hot firelight on the faces",
             "band": ((196, 8, 22), (112, 0, 14)), "line": (255, 200, 40), "word": ((255, 246, 90), (255, 190, 0)), "edge": (60, 0, 6)},
    "storm": {"for": "the sea, rain, a flood, anger of the elements, a leap or a battle under a stormy sky",
              "light": "a storm fills the background: towering blue-green waves or black-blue clouds split by white lightning, cold blue rim light, warm light on the faces",
              "band": ((0, 84, 140), (0, 34, 78)), "line": (90, 225, 255), "word": ((190, 250, 255), (40, 205, 255)), "edge": (0, 18, 44)},
    "moon": {"for": "night, grief, a secret, a ghost, death, waiting",
             "light": "a huge full moon and deep violet-blue night behind them, silver rim light, soft clear light on the faces",
             "band": ((78, 44, 150), (34, 14, 84)), "line": (205, 190, 255), "word": ((255, 250, 205), (255, 214, 96)), "edge": (18, 6, 50)},
    "palace": {"for": "a king, a court, a wedding, wealth, a test of a giver, a wonder made of gold",
               "light": "a golden palace hall glows behind them, carved golden pillars, rows of small brass oil lamps with tiny flames, rich warm golden light on the faces",
               "band": ((132, 20, 84), (72, 4, 48)), "line": (255, 205, 60), "word": ((255, 244, 130), (255, 180, 0)), "edge": (44, 0, 28)},
    "forest": {"for": "a hermitage, animals, a demon of the woods, exile, a hunt",
               "light": "a vast ancient forest behind them, green depths, strong shafts of golden sunlight through mist, clear warm light on the faces",
               "band": ((0, 106, 58), (0, 50, 30)), "line": (190, 240, 70), "word": ((250, 255, 130), (190, 232, 20)), "edge": (0, 28, 14)},
    "divine": {"for": "a god appears, a blessing, heaven, forgiveness, a miracle",
               "light": "the sky opens behind them into blazing white-gold heavenly light over bright clouds, golden rim light, clear soft light on the faces",
               "band": ((190, 74, 0), (124, 36, 0)), "line": (255, 236, 150), "word": ((255, 250, 180), (255, 208, 50)), "edge": (66, 20, 0)},
    "drought": {"for": "hunger, drought, a dying land, a desert, thirst, a penance under the sun",
                "light": "cracked dry earth under a burning copper sky and a giant white sun behind them, dust in the air, hard warm light on the faces",
                "band": ((126, 60, 20), (70, 28, 6)), "line": (255, 186, 90), "word": ((255, 240, 150), (255, 170, 40)), "edge": (40, 14, 0)},
}


def theme(script: dict) -> dict:
    return THEMES.get(script.get("thumb_theme"), THEMES["fire"])


EPIC_DESIGN_SYSTEM = """You design YouTube thumbnails for a Tamil series that tells the stories of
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
# Every story is offered with several titles, each with its own thumbnail words (stories/epics.py, "offers").
# FRAME chooses the crop for each; COMPARE is the viewer who decides. YouTube's own advice: true to the video, simple,
# large, the important words of the title first; the words in the picture and the title each say a different half.
FRAME_SYSTEM = """You frame YouTube thumbnails for a Tamil series on the Mahabharata and the Ramayana. You see numbered
pictures. A band naming the epic is added above the picture, the words stand in one line across its foot. For EVERY
picture give box: the part to show, as fractions of its width and height (left, top, right, bottom): faces as large as
possible and whole with crown or hair, hands and the impossible detail kept in, empty floor and sky cut away. The lowest
fifth is covered by the words: no eyes, mouth or pointing hand there."""
FRAME_SCHEMA = {
    "type": "object",
    "properties": {"pictures": {"type": "array", "items": {
        "type": "object", "properties": {"number": {"type": "integer"}, "box": {"type": "array", "items": {"type": "number"}}},
        "required": ["number", "box"], "additionalProperties": False}}},
    "required": ["pictures"], "additionalProperties": False,
}
STANDARD = ROOT / "assets" / "epic_thumbnail_standard.jpg"      # the owner approved this one; it counts as 7
COMPARE_SYSTEM = """You are a Tamil viewer, 15 to 80, scrolling YouTube on a phone, tired of cheap clickbait. You owe this
channel nothing, and most videos you scroll past. You see several drafts for ONE video, each large and at phone size, with
the title that stands under it, and one picture called STANDARD from the same channel: the STANDARD is worth exactly 7.
Drafts may share one picture, or the STANDARD's: that is no fault, judge the words and the title then.
For every draft, looking at the picture first and then the title, answer honestly:
- first_second: what you understand and feel in the first second, in a few words;
- click: would you really stop and tap this instead of the next video? Usually no.
- clear: at phone size, are the faces, their feeling and every word understood at once?
- who: is each person known in the first second for who he is (a god of death is not just a king with a crown)? A sage nobody knows
  is enough as "a sage".
- adds: does the title tell something NEW beside the words in the picture (not the same thought twice), so that together
  they open one question?
- true: is everything the picture, words and title promise really told in the STORY below? A promise the story does not keep = false.
- fits: do the background, light and colours belong to this story and to these people, dressed as they are?
- faults: every visible fault in a few words: a deformed face or hand (count the fingers), uneven eyes, a face, crown or
  pointing hand cut off or covered, words hard to read, broken Tamil, anything modern, dull or empty, faces too small,
  drops or red streaks on a face that nothing explains (the STANDARD has them: they are a fault there too).
- score 1 to 10 measured against the STANDARD: 7 = just as strong, 5 = ordinary, 3 = I scroll past. Two drafts never get
  the same score. Give 8 or more only if you would choose it over the STANDARD.
best: the number of the draft you would tap first."""
COMPARE_SCHEMA = {
    "type": "object",
    "properties": {"drafts": {"type": "array", "items": {
        "type": "object",
        "properties": {"number": {"type": "integer"}, "first_second": {"type": "string"},
                       **{k: {"type": "boolean"} for k in ("click", "clear", "who", "adds", "true", "fits")},
                       "faults": {"type": "array", "items": {"type": "string"}}, "score": {"type": "number"}},
        "required": ["number", "first_second", "click", "clear", "who", "adds", "true", "fits", "faults", "score"], "additionalProperties": False}},
        "best": {"type": "integer"}},
    "required": ["drafts", "best"], "additionalProperties": False,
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


def same_thought(title: str, words: str) -> bool:
    """The title says the thumbnail's words again: more than half of them stand in it (Tamil endings vary, so
    the beginnings of the words are compared)."""
    stems = [w[:4] for w in re.findall(r"[஀-௿]+", title)]
    own = [w[:4] for w in re.findall(r"[஀-௿]+", words)]
    return bool(own) and sum(w in stems for w in own) * 2 > len(own)


def _views(name: str, im: Image.Image) -> list[tuple[str, bytes]]:
    out = []
    for label, size in (("large", (960, 540)), ("phone size", (336, 189))):
        buf = io.BytesIO()
        im.convert("RGB").resize(size, Image.LANCZOS).save(buf, "JPEG", quality=90)
        out.append((f"{name}, {label}", buf.getvalue()))
    return out


def points(v: dict) -> float:
    """A draft's worth from the viewer's answers. The answers count, not only the number: a judge that says
    "I would not tap it" and gives 9 is not believed (Dec 2026: a plain picture got 9 of 10)."""
    score = max(1.0, min(10.0, float(v["score"])))
    for key, most in (("true", 2), ("clear", 5), ("click", 6), ("who", 6), ("adds", 6), ("fits", 6)):
        if not v[key]:
            score = min(score, most)
    return score - min(3, len(v["faults"]))


def compare(drafts: list[tuple[Path, str]], story: str, ask) -> list[dict]:
    """[(thumbnail, title)] side by side with the standard -> one verdict each, with "points"."""
    images = _views("STANDARD", Image.open(STANDARD)) if STANDARD.exists() else []
    for i, (path, _) in enumerate(drafts, 1):
        images += _views(f"draft {i}", Image.open(path))
    titles = "\n".join(f"draft {i}: title: {t}" for i, (_, t) in enumerate(drafts, 1))
    a = ask(COMPARE_SYSTEM, f"{titles}\n\nSTORY:\n{story}", COMPARE_SCHEMA, images)
    found = {int(v["number"]): v for v in a["drafts"]}
    out = []
    for i in range(1, len(drafts) + 1):
        if i not in found:
            raise RuntimeError(f"draft {i} was not judged")
        out.append({**found[i], "points": points(found[i]) + (0.5 if int(a["best"]) == i else 0)})
    return out


def _best_offer(folder: Path, script: dict, ideas: list[tuple[Path, dict]], ask, ffmpeg: Path) -> dict:
    """Every offer (title and words) drawn on its picture, compared by a strict viewer; the best one's design.
    Its title becomes the video's title. Without a verdict there is no thumbnail yet (an epic publishes itself)."""
    names = [p.stem for p, _ in ideas]
    try:
        images = []
        for i, (p, _) in enumerate(ideas, 1):
            buf = io.BytesIO()
            Image.open(p).convert("RGB").resize((672, 384)).save(buf, "JPEG", quality=85)
            images.append((f"picture {i}", buf.getvalue()))
        got = ask(FRAME_SYSTEM, "\n".join(f"picture {i}: {t['picture']}" for i, (_, t) in enumerate(ideas, 1)), FRAME_SCHEMA, images)
        boxes = {int(x["number"]): list(_box(x["box"], 0.6, 0.6)) for x in got["pictures"]}
    except Exception as e:  # noqa: BLE001 -- the whole picture is a good frame too
        log.warning("  thumbnail frames not chosen: %s", str(e)[:160])
        boxes = {}
    designs, drafts = [], []
    for k, o in enumerate(script["offers"], 1):
        n = names.index(want) if (want := f"thumb_{'abcd'[int(o['picture']) - 1]}") in names else (k - 1) % len(ideas)
        d = {"scene": 1, "picture": names[n], "box": boxes.get(n + 1, [0, 0, 1, 1]), "line1": o["line1"], "line2": o["line2"],
             "youtube_title": o["youtube_title"]}
        designs.append(d)
        drafts.append((make_epic(folder / f"thumbnail_draft{k}.jpg", ideas[n][0], tuple(d["box"]), d["line1"], d["line2"], ffmpeg,
                                 BADGE.get(script.get("epic"), ""), theme(script)), d["youtube_title"]))
    best = designs[0]
    try:
        story = "\n".join(l["text"] for sc in script["scenes"] for l in sc["lines"])
        verdicts = compare(drafts, story, ask)
        for d, v in zip(designs, verdicts):
            d["review"] = v
            log.info("  thumbnail %.1f points: %s %s | %s | %s", v["points"], d["line1"], d["line2"], d["youtube_title"], "; ".join(v["faults"])[:160])
        best = max(designs, key=lambda d: d["review"]["points"])
        # the best three as finished files: YouTube Studio's "Test & compare" takes up to three (by hand, once the film is public)
        order = sorted(range(len(drafts)), key=lambda i: -designs[i]["review"]["points"])
        for place, i in enumerate([i for i in order if designs[i]["review"]["true"]][:3], 1):
            shutil.copyfile(drafts[i][0], folder / f"test_{place}.jpg")
        script["test_titles"] = [drafts[i][1] for i in order if designs[i]["review"]["true"]][:3]
    finally:
        for path, _ in drafts:
            path.unlink(missing_ok=True)
    return best


def for_story(folder: Path, script: dict, pictures: list[Path], ask, ffmpeg: Path) -> Path:
    """The story's thumbnail (<folder>/thumbnail.jpg). The design is kept in script.json ("thumbnail"):
    change its words or boxes there by hand and run again to redraw."""
    if not script.get("thumbnail"):
        ideas = [(folder / "pictures" / f"{t['name']}.png", t) for t in script.get("thumb_pictures") or []]
        ideas = [(p, t) for p, t in ideas if p.exists()]
        if script.get("offer_faults") and ideas:      # sent back by the report card: other words too
            from stories.epics import new_offers

            script["offers"] = new_offers(script, lambda sy, us, sc, im: ask(sy, us, sc, im))
            script.pop("offer_faults")
        if ideas and script.get("offers"):     # the photographs made for it, not the film's paintings
            script["thumbnail"] = _best_offer(folder, script, ideas, ask, ffmpeg)
            script["youtube_title"] = script["thumbnail"]["youtube_title"]
        else:
            script["thumbnail"] = d = design(script, pictures, ask)
            if script.get("offers"):       # no photograph came out well: one of the film's own paintings, judged just as strictly
                draft = make_epic(folder / "thumbnail_draft1.jpg", pictures[d["scene"] - 1], tuple(d["box"]), d["line1"], d["line2"], ffmpeg,
                                  BADGE.get(script.get("epic"), ""), theme(script))
                d["youtube_title"] = script["youtube_title"]
                d["review"] = compare([(draft, d["youtube_title"])], "\n".join(l["text"] for sc in script["scenes"] for l in sc["lines"]), ask)[0]
                draft.unlink(missing_ok=True)
        (folder / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=1), encoding="utf-8")
    d = script["thumbnail"]
    if script.get("series") == "epics":
        own = folder / "pictures" / f"{d.get('picture', '')}.png"
        return make_epic(folder / "thumbnail.jpg", own if own.exists() else pictures[d["scene"] - 1], tuple(d["box"]),
                         d["line1"], d["line2"], ffmpeg, d.get("badge") or BADGE.get(script.get("epic"), ""), theme(script))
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


def make_epic(out: Path, picture: Path, box: tuple, line1: str, line2: str, ffmpeg: Path, badge: str = "",
              look: dict | None = None) -> Path:
    """A band in the colours of the story's theme with the epic's name, one bright picture with large faces, the words
    across its foot. Nothing dark is laid over the picture: the owner wants the faces and the words both seen
    (25 Dec 2026). The band stands above the picture, never on it: it hid Yama's crown."""
    W, H = SIZE
    band, look = 116 if badge else 0, look or THEMES["fire"]
    work = out.parent
    clean = work / "thumbnail_base.png"
    _without_black_foot(Image.open(picture).convert("RGB")).save(clean)
    im = _crop(clean, box, (W, H - band))
    im = ImageEnhance.Contrast(ImageEnhance.Color(ImageEnhance.Brightness(im).enhance(1.14)).enhance(1.08)).enhance(0.97)
    canvas = Image.new("RGB", SIZE, "black")
    canvas.paste(_finish(im), (0, band))
    if badge:
        ramp = Image.new("RGB", (1, band))
        ramp.putdata([tuple(round(a + (b - a) * y / band) for a, b in zip(*look["band"])) for y in range(band)])
        canvas.paste(ramp.resize((W, band)), (0, 0))
        ImageDraw.Draw(canvas).rectangle([0, band - 7, W, band - 1], fill=look["line"])
        epic, _, rest = badge.partition(" ")
        _write(canvas, [(epic, *look["word"]), (rest, (255, 255, 255), (255, 255, 255))],
               (band - 7) // 2, 1180, 84, 5, look["edge"], work, ffmpeg)
    _write(canvas, [(line1, (255, 255, 255), (255, 255, 255)), (line2, *look["word"])],
           H - 84, 1210, 148, 11, (0, 0, 0), work, ffmpeg)
    canvas.save(out, quality=95, subsampling=0)
    return out


