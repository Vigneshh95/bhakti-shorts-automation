"""Makes a story episode's video from its reviewed script (script.json in the episode folder):

  pictures   one per scene, painted on the free Kaggle GPU (the cast's fixed looks are in every
             prompt, so the characters stay the same people)
  voices     the laptop's Tamil voice, shaped per character (child, grandmother, Murugan, narrator)
  video      the Shorts engine's own parts in 16:9: each picture is on screen exactly while its
             scene's lines are spoken, with slow camera movement, captions and music

Everything is cached: a re-run only redoes what changed."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import soundfile as sf
from PIL import Image

from shorts.cache import Cache
from shorts.config import ROOT, deep_merge, load_config
from shorts.effects import enabled_effects
from shorts.log import log
from shorts.stages import audio, captions, kaggle_talk, render, tts, visuals
from shorts.stages.tts import LineAudio, Word
from stories import cinema, cloud_paint, depth
from stories import script as S
from stories.voice import VoiceLimit

PICTURE_RUNNER = ROOT / "shorts" / "vendor" / "kaggle_pictures.py"
# Long videos are widescreen: every picture is painted 16:9 FOR the story (multiples of 16; the
# renderer scales it to 1920x1080). The tall 9:16 pictures of the Shorts folders are never used here.
PICTURE_SIZE = (1344, 768)

# What a story video changes in the Shorts engine's settings (config.toml stays as it is).
VIDEO = {
    "video": {"width": 1920, "height": 1080},
    "voice": {"style": "story", "line_gap_ms": 350, "lead_in_ms": 1200, "tail_ms": 2500,
              "styles": {"story": {"speaker": "female", "semitones": 0.0, "pace": 1.0, "formant": "preserved",
                                   "eq_gain_db": 0.0, "compress": True}}},
    "audio": {"bgm_db": -21.0, "duck_ratio": 3},
    "captions": {"size": 58, "words_per_caption": 6, "position_y": 0.87, "outline": 4},
    # The pictures are painted wide for the story, so nearly all of each is shown: a small margin
    # (3%) and a gentle 4% zoom, where Shorts crop 12% and zoom 8%.
    "effects": {"kenburns": {"zoom": 0.04, "pan": 0.02, "loop": False, "headroom": 1.03},
                "particles": {"count": 30, "opacity": 0.5},
                "glow_pulse": {"enabled": False},
                "watermark": {"lines": ["BrahmaNadagam"], "position_y": 0.06, "opacity": 0.45},
                "hook": {"duration_s": 2.6, "position_y": 0.14},
                "outro": {"duration_s": 2.4, "position_y": 0.14},
                "fade": {"enabled": True}},
    "talking": {"enabled": False},
}


EPIC_VIDEO = {
    "audio": {"true_peak_db": -2.0},      # room for what AAC adds
    "voice": {"line_gap_ms": 300, "lead_in_ms": 450, "tail_ms": 4500},      # half of the first film's viewers left in 30 s: no waiting at the start
    # 84 px at 0.83: readable on a phone and clear of YouTube's own bar (Netflix, BBC and Google guidance, Dec 2026)
    "captions": {"hold_s": 0.9, "size": 84, "outline": 6, "position_y": 0.83, "max_chars": 56},
    "effects": {"kenburns": {"headroom": cinema.HEADROOM}, "watermark": {"size": 35}, "particles": {"enabled": False}, "hook": {"enabled": False},
                "outro": {"enabled": False}, "transition": {"duration_s": 0.9}, "fade": {"in_s": 0.15, "out_s": 1.8}}}      # on the home page a film plays silently from its first frame: never from black
BREATH_S = 2.6      # the music alone after a scene the writer marked ("breath")
# The owner, 27 Dec 2026: the telling is slightly slow, 8 minutes should be 7 to 7.3. Of the first film's 435 s of voice 116 s were
# silence (up to 2.2 s between two sentences), so the long rests are shortened first and the voice itself hardly quickened.
EPIC_PACE, REST_S, REST_KEEP = 1.06, 0.38, 0.35     # speed; a rest up to REST_S stays, of what is longer REST_KEEP stays
FELT_S = 0.7        # ... and up to this after "..." or a question: there the listener waits, and the music rises
TITLE_AFTER, TITLE_S = 2, 1.6      # the epics' title comes after the two opening scenes: this long alone, then on over the first words

# The one Short of each epic (stories/teaser.py) is a small upright film of its own, made by the same steps.
SHORT_SIZE = (768, 1344)
SHORT_VIDEO = {
    "video": {"width": 1080, "height": 1920},
    "voice": {"line_gap_ms": 220, "lead_in_ms": 250, "tail_ms": 1600},
    "captions": {"size": 80, "outline": 6, "position_y": 0.66, "max_chars": 24, "words_per_caption": 4},
    "effects": {"transition": {"duration_s": 0.35}, "fade": {"in_s": 0.05, "out_s": 0.5}, "watermark": {"enabled": False}}}


class PicturesWait(VoiceLimit):
    """The pictures need tomorrow's free allowance: finished ones are kept and the next run goes on from there."""


PAINT_BATCH = 10  # pictures per Kaggle run (about 55 min): a run that hangs loses only its own batch


def views(script: dict) -> list[dict]:
    """What is seen, picture by picture. A scene has its main picture and may have more "shots"
    ({"line": from which line, "picture", "characters", "camera"}): other angles in the SAME place.
    Each view is a scene of its own (name, number, its lines), so everything that paints, checks or
    films pictures works on views; without shots they are simply the scenes."""
    out, fixes = [], script.get("fixes", {})
    for n, scene in enumerate(script["scenes"], 1):
        more = sorted(scene.get("shots") or [], key=lambda s: s["line"])
        first = [1, *(s["line"] for s in more)]
        for k, shot in enumerate([{}, *more]):
            v = {**scene, **shot, "scene": n, "line": first[k], "name": f"scene_{n:02d}" + ("" if not k else "bcdef"[k - 1])}
            v["lines"] = scene["lines"][first[k] - 1:(first[k + 1] - 1 if k + 1 < len(first) else None)]
            v.pop("shots", None)
            if v["name"] in fixes:
                v["fix"] = fixes[v["name"]]
            stroke = int(scene.get("hit_line", 1))
            v["hit"], v["hit_line"] = (scene.get("hit", "none"), stroke - first[k] + 1) if 0 <= stroke - first[k] < len(v["lines"]) else ("none", 1)
            out.append(v)
    return out


def paint(script: dict, folder: Path, work: Path, timeout_min: int = 120, attempt: int = 0) -> list[Path]:
    """One picture per scene in <folder>/pictures (scene_01.png ...); only missing ones are painted,
    at most PAINT_BATCH per Kaggle run, each batch saved as soon as it comes back (Dec 2026: one
    19-picture run that hung for 4 hours lost all of its pictures, and the retries used up Kaggle's
    weekly GPU hours). A scene that failed the check carries a "fix" note, added to its prompt."""
    pictures = folder / "pictures"
    pictures.mkdir(parents=True, exist_ok=True)
    shown = views(script)
    paths = [pictures / f"{v['name']}.png" for v in shown]
    for p in paths:
        if not p.exists():
            p.with_suffix(".depth.png").unlink(missing_ok=True)      # the depth of a picture that is painted again
    jobs = [{"name": p.stem, "seed": 4000 + i + 1000 * attempt,
             "prompt": S.picture_prompt(sc, script.get("person_look", ""), script.get("tale_cast"), script.get("style"), script.get("style_scenery"))
             + (f" Important: {sc['fix']}" if sc.get("fix") else "")}
            for i, (p, sc) in enumerate(zip(paths, shown)) if not p.exists()]
    photos = [t for t in script.get("thumb_pictures") or [] if not (pictures / f"{t['name']}.png").exists()] if script.get("series") == "epics" else []
    if not jobs and not photos:
        return paths
    if script.get("series") == "epics":     # the same people in every scene, from their portraits
        _paint_cast(script, {j["name"]: j["seed"] for j in jobs}, folder, work, timeout_min)
        jobs = []
    for start in range(0, len(jobs), PAINT_BATCH):
        _paint_batch(jobs[start:start + PAINT_BATCH], pictures, work, timeout_min)
    missing = [p.name for p in paths if not p.exists()]
    if missing:
        raise RuntimeError(f"pictures not painted: {', '.join(missing)}")
    return paths


KNOWN_FACES = ROOT / ".cache" / "assets_repo" / "epic_cast"     # <canon name>.png, approved portraits
CAST_RUNNER = ROOT / "shorts" / "vendor" / "kaggle_cast_pictures.py"


def _with_head(scene: dict, looks: dict[str, str], script: dict) -> bool:
    """A close-up of one person also gets their head from the portrait, larger: crowns and ash lines changed from picture to
    picture (26 Dec 2026), because a head is only a few dots in the whole figure. Close-ups only: painted from the waist up
    or wider, the same head made the painter step back and lose the raised hand (compared with equal seeds, 27 Dec 2026)."""
    if not re.search(r"\bclose[- ]?up|\bclose portrait", scene.get("picture", ""), re.I):
        return False
    who = [c for c in scene.get("characters", []) if looks.get(c)]
    group = {t["id"] for t in script["tale_cast"] if t.get("kind") == "group"}
    return len(who) == 1 and who[0] not in group


def _cast_scene_prompt(scene: dict, looks: dict[str, str], script: dict) -> str:
    who = [c for c in scene.get("characters", []) if looks.get(c)]
    group = {t["id"] for t in script["tale_cast"] if t.get("kind") == "group"}      # the same three robbers in every scene
    people = "".join(f" The people in image {i} are {looks[c]}: exactly these faces, bodies and clothing." if c in group else
                     f" The person in image {i} is {looks[c]}: exactly this face, hair, beard, skin, forehead marks and clothing, "
                     f"shown once." for i, c in enumerate(who, 1))
    fix = f" Important: {scene['fix']}" if scene.get("fix") else ""
    place = place_look(script, scene)
    if _with_head(scene, looks, script):
        people += f" Image {2 + bool(place)} is the same person's head, closer: exactly this crown or hair, these forehead marks."
    if place:      # close-ups too: a face alone made the painter invent a palace behind it (Dec 2026)
        n = len(who) + 1
        place = (f" The background is the place in image {n}: {place}. The same trees, ground, buildings, sky and light as in image {n}, "
                 f"seen from this shot's own angle; nothing else stands there.")
    return f"{scene['picture'].strip()}{people}{place}{fix} {script['style'] if who else script['style_scenery']}"


PHOTO = ("Photorealistic live-action film still set in ancient India, long hair and hand-draped cloth, 85mm lens, f/2, real skin with pores and fine wrinkles, real cotton and aged "
         "metal, bright faces, strong rim light, saturated colours, high contrast, razor sharp, 16:9.")
TIMES = {"dawn": "at first dawn, soft pink and gold light, thin mist", "afternoon": "in warm low late-afternoon sunlight, long shadows", "morning": "in clear golden morning light",
         "day": "in full warm daylight", "dusk": "at dusk, a deep red and orange sky, long shadows",
         "night": "at night, blue moonlight, stars, deep shadows", "firelight": "lit by the flames of torches and fire bowls, dark above"}


def place_look(script: dict, scene: dict) -> str:
    """The place of a scene in words, with its time of day ("" for a script without places)."""
    look = next((p["look"] for p in script.get("places", []) if p["id"] == scene.get("place")), "")
    return f"{look.strip().rstrip('.')}, {TIMES[scene['time']]}" if look else ""


def _plates(script: dict, scenes: list[dict], folder: Path) -> tuple[list[dict], dict[str, str]]:
    """(empty places to paint, those already painted). A place's first time of day is painted from
    words, its other times from that picture, so the tree and the hut stay the same tree and hut."""
    keep = folder / "places"
    keep.mkdir(parents=True, exist_ok=True)
    needed = {f"{v['place']}_{v['time']}" for v in scenes if place_look(script, v)}
    of = {p["id"]: p.get("of") for p in script.get("places", [])}      # the same hall seen from its other side
    todo, have, base = [], {}, {}
    everywhere = views(script)
    for v in sorted(everywhere, key=lambda v: bool(of.get(v.get("place")))):      # whole places before their other sides
        parent = base.get(of.get(v.get("place")) or "")
        if parent and v["place"] not in base and (keep / f"{of[v['place']]}_{v['time']}.png").exists():
            parent = f"{of[v['place']]}_{v['time']}"       # the same light, when that one is painted already
        if not place_look(script, v):
            continue
        key, first = f"{v['place']}_{v['time']}", base.setdefault(v["place"], f"{v['place']}_{v['time']}")
        if key in have or any(t["id"] == key for t in todo):
            continue
        if key not in needed and not any(k.rsplit("_", 1)[0] == v["place"] or of.get(k.rsplit("_", 1)[0]) == v["place"] for k in needed):
            continue
        if (keep / f"{key}.png").exists():
            have[key] = _small(keep / f"{key}.png", 576)
        elif key == first and parent:
            todo.append({"id": key, "from": parent, "mirror": next((p.get("keep") or "" for p in script["places"] if p["id"] == v["place"]), ""),
                         "prompt": f"Another camera angle inside the same place as in image 1, the same materials, colours and "
                         f"light: {place_look(script, v)}. Completely empty of people. {script['style_scenery']}"})
        elif key == first:
            todo.append({"id": key, "from": "", "prompt": f"Wide establishing view, completely empty of people: {place_look(script, v)}. "
                                                         f"{script['style_scenery']}"})
        elif key in needed:
            todo.append({"id": key, "from": first, "prompt": f"Exactly the same place as in image 1, from the same viewpoint, with the same trees, "
                         f"ground and buildings, now {TIMES[v['time']]}. Completely empty of people. {script['style_scenery']}"})
    return todo, {k: h for k, h in have.items() if k in needed or any(t["from"] == k for t in todo)}


def _paint_cast(script: dict, seeds: dict[str, int], folder: Path, work: Path, timeout_min: int, cloud: bool = True) -> None:
    """Portraits (<folder>/cast/<id>.png, painted once and kept, so a repainted scene shows the same
    people) and then the scenes from them, all in one Kaggle run. A cast/<id>.from.png is a picture
    to take the person from."""
    looks = {t["id"]: t["look"] for t in script["tale_cast"]}
    cast = folder / "cast"
    cast.mkdir(parents=True, exist_ok=True)
    from stories.epics import CANON

    for t in script["tale_cast"]:      # people of many stories (Krishna, Yama...) keep one face in all of them
        known = next((KNOWN_FACES / f"{k}.png" for k, c in CANON.items() if c[2] == t["look"]), None)
        if known and known.exists() and not (cast / f"{t['id']}.png").exists() and not (cast / f"{t['id']}.from.png").exists():
            shutil.copyfile(known, cast / f"{t['id']}.png")
    scenes = [{"name": s["name"], "prompt": _cast_scene_prompt(s, looks, script), "cast": [c for c in s["characters"] if c in looks],
               "place": f"{s['place']}_{s['time']}" if place_look(script, s) else "",
               "head": s["characters"][0] if len(s["characters"]) == 1 and _with_head(s, looks, script) else "",
               "seed": seeds[s["name"]]} for s in views(script) if s["name"] in seeds]
    plates, painted = _plates(script, [v for v in views(script) if v["name"] in seeds], folder)
    # the thumbnail's own pictures (thumb_a.png ...): like a photograph, not like the paintings
    from stories import thumbnail
    photo_try = int(script.get("photo_try", 0))
    for k, t in enumerate(script.get("thumb_pictures") or []):
        if not (folder / "pictures" / f"{t['name']}.png").exists():
            who = "".join(f" The person in image {i} is {looks[c]}: the same person as a real living human being." for i, c in enumerate(t["characters"], 1))
            who += f" Important: {script['fixes'][t['name']]}" if t["name"] in script.get("fixes", {}) else ""
            scenes.append({"name": t["name"], "prompt": f"{PHOTO} {t['picture'].strip()}{who} Light and background: {thumbnail.theme(script)['light']}.", "cast": t["characters"], "place": "", "seed": 900 + k + 10 * photo_try})
    needed = sorted({c for s in scenes for c in s["cast"]})
    sheets = [{"id": c, "from": _small(cast / f"{c}.from.png"), "prompt":
               ("The same person as in image 1, same face. " if (cast / f"{c}.from.png").exists() else "")
               + f"Full-length portrait of {looks[c]}. Alone, whole figure from head to feet, facing the viewer, plain light grey "
                 f"background, only the clothing and ornaments named here. {script['style']}"}
              for c in needed if not (cast / f"{c}.png").exists()]
    jobs = {"sheets": sheets, "scenes": scenes, "plates": plates, "places": painted, "portraits": {c: _small(cast / f"{c}.png") for c in needed if (cast / f"{c}.png").exists()},
            "variants": int(script.get("variants", 1))}
    if script.get("vertical"):
        jobs["size"] = SHORT_SIZE
    if cloud and cloud_paint.ready():       # free every day and minutes instead of hours; Kaggle paints what is left
        log.info("  painting %d portrait(s), %d empty place(s) and %d picture(s) on Cloudflare...", len(sheets), len(plates), len(scenes))
        with tempfile.TemporaryDirectory() as tmp:
            cloud_paint.cast_and_scenes(jobs, Path(tmp))
            for p in Path(tmp).glob("*.png"):
                _keep_painted(p.name, p.read_bytes(), folder)
        if all((folder / "pictures" / f"{s['name']}.png").exists() for s in scenes):
            (folder / "pictures" / ".waits").unlink(missing_ok=True)
            return
        left = {s["name"]: s["seed"] for s in scenes if s["name"] in seeds and not (folder / "pictures" / f"{s['name']}.png").exists()}
        # Not at once to Kaggle: its weekly hours belong to the daily Shorts, and its queue can take hours. Cloudflare's
        # allowance renews every day; only what it refused on three DAYS is painted there (two runs of one day share one allowance).
        tries = folder / "pictures" / ".waits"
        days = {d for d in (tries.read_text().split() if tries.exists() else []) if "-" in d} | {f"{datetime.now(timezone.utc):%Y-%m-%d}"}
        tries.parent.mkdir(parents=True, exist_ok=True)
        tries.write_text(" ".join(sorted(days)))
        if len(days) < 4:
            raise PicturesWait(f"{len(left) or 1} picture(s) wait for tomorrow's free painting")
        log.warning("  %d picture(s) are left for Kaggle", len(left) or 1)
        return _paint_cast(script, left, folder, work, timeout_min, cloud=False)      # with the portraits and places painted so far
    code = CAST_RUNNER.read_text(encoding="utf-8").replace("JOBS = {}", "JOBS = " + repr(jobs), 1)
    log.info("  painting %d portrait(s), %d empty place(s) and %d picture(s) on your Kaggle GPUs…", len(sheets), len(plates), len(scenes))
    dest = kaggle_talk.run_kernel("epic-pictures", code, work, timeout_min, doing="painting")
    if not (dest / "pictures.zip").exists():
        raise RuntimeError(f"The Kaggle picture run finished without pictures: {kaggle_talk._tail(dest)}")
    with zipfile.ZipFile(dest / "pictures.zip") as z:
        for n in z.namelist():
            _keep_painted(n, z.read(n), folder)
    log.info("%s", (dest / "run_log.txt").read_text(encoding="utf-8", errors="replace").splitlines()[-1])


def _keep_painted(n: str, data: bytes, folder: Path) -> None:
    if ".raw." in n or "~" in n:       # what a picture looked like before its faces and hands; other versions to choose from
        target = folder / "versions" / n
    else:
        target = folder / "cast" / n[5:] if n.startswith("cast_") else folder / "places" / n[6:] if n.startswith("place_") else folder / "pictures" / n
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(data)


def _small(path: Path, side: int = 704) -> str:
    """A picture as a small base64 JPEG ("" without one): a Kaggle script must stay under 1 MB."""
    if not path.exists():
        return ""
    import base64

    import cv2

    im = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)
    k = min(1.0, side / max(im.shape[:2]))
    im = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    return base64.b64encode(cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, 82])[1].tobytes()).decode()


def _paint_batch(jobs: list[dict], pictures: Path, work: Path, timeout_min: int) -> None:
    runner = PICTURE_RUNNER.read_text(encoding="utf-8")
    size = "WIDTH, HEIGHT = 816, 1456"
    if "JOBS = []" not in runner or size not in runner:
        raise RuntimeError("the picture runner template has changed (JOBS / WIDTH, HEIGHT markers)")
    code = runner.replace("JOBS = []", "JOBS = " + json.dumps(jobs), 1).replace(
        size, f"WIDTH, HEIGHT = {PICTURE_SIZE[0]}, {PICTURE_SIZE[1]}", 1)
    log.info("  painting %d scene(s) on your Kaggle GPU (about %d min)…", len(jobs), 14 + 4 * len(jobs))
    dest = kaggle_talk.run_kernel("story-pictures", code, work, timeout_min, doing="painting")
    archive = dest / "pictures.zip"
    if not archive.exists():
        raise RuntimeError(f"The Kaggle picture run finished without pictures: {kaggle_talk._tail(dest)}")
    with zipfile.ZipFile(archive) as z:
        z.extractall(pictures)
    missing = [j["name"] for j in jobs if not (pictures / f"{j['name']}.png").exists()]
    if missing:
        raise RuntimeError(f"pictures not painted: {', '.join(missing)} ({kaggle_talk._tail(dest)})")


CHECK_SYSTEM = """You check illustrations for a Tamil children's story video against what each was
meant to show. For every image (by its label) return ok and, if not ok, issue (what is wrong) and
fix: one short sentence for the painter saying what SHOULD be shown in its place, in positive words
only. Never name the unwanted thing in fix (the painter paints whatever is named): for a phone that
should be gone write "his hands are empty and open", not "remove the phone"; for a wrong forehead
mark write "three horizontal white ash lines and a small red dot on the forehead".
ok=false ONLY for clear faults that a viewer would notice:
- a person who must be there is missing, or an extra main person or a second peacock appears;
- a person's age is clearly wrong (a grown man or woman drawn as a child, or the reverse);
- what is happening contradicts the description (e.g. looking at the phone when it should be put down);
- something is in the picture that the STORY says is not there or not true: you are given the lines
  spoken over each picture and what the story is about. (A boy lies that a cat broke the pot: no cat
  may appear in any picture. Grandmother looks out of the window for the cat: the window shows an
  empty garden.) Check every picture against the lines spoken over it, not only its description;
- visible writing, letters or a caption in the picture;
- any hand with more or fewer than one thumb and four fingers, a third arm, a missing or stretched limb, a head
  too small or too large for its body: look at EVERY hand and count;
- a person with more or fewer than two legs, or a bird or animal with a wrong number: for EVERY figure, also in a running or
  crowded group, follow each leg from the hip down to its foot and count the feet (three running men have six legs);
- eyes that are uneven, crossed, blank or look in two directions, a melted or doubled face;
- anything that cannot happen in the real world, unless the description asks for that wonder: tears or drops that do not start at
  an eye (on the forehead, from the hair or crown), water, smoke or light that comes from nowhere, a shadow on the wrong side,
  a thing held without a hand, a foot that does not touch the ground, a person passing through an object. Ask of every detail
  "where does this come from?";
- an object that cannot be: a stick that floats or breaks, a rope or cloth that looks like a tail, a second roof inside a room;
- baby Murugan's forehead shows a vertical or U-shaped mark where three HORIZONTAL white ash
  stripes with a red dot were asked for.
Small differences in background, pose or colour are fine: ok=true."""

CHECK_CAST = """
This story has a portrait of each person (images labelled cast_...). Also ok=false when:
- a named person does not look like their portrait: another face, beard, hair, skin colour, headgear,
  forehead marks or kind of clothing (light, pose, dust and expression may differ);
- the same named person appears twice in one picture, or a person nobody asked for stands in front;
- anyone who is not in the description, also small, far away or as a dark figure;
- anything not from ancient India: a wristwatch, shirt, jacket, trousers, boots, short modern haircut, a European or
  Egyptian robe, a Roman breastplate or helmet, or a poor hermit wearing jewels.
In fix, describe that person's right look in full, in positive words."""

CHECK_PLACE = """
Every place of this story is painted once, empty (images labelled place_...), like a film set. Also
ok=false when a scene's background is clearly ANOTHER place than its place_ picture (a palace or
carved pillars behind a man who sits in a forest, another kind of building, water that is not
there), or when a throne or seat stands EMPTY behind or beside the person who should be sitting on it at
that moment, or clearly another time of day (night instead of morning). Another angle, a closer view or
a blurred background is fine. In fix, say what stands behind the people, in positive words."""

CHECK_SCHEMA = {"type": "object", "properties": {"images": {"type": "array", "items": {
    "type": "object",
    "properties": {"label": {"type": "string"}, "ok": {"type": "boolean"}, "issue": {"type": "string"},
                   "fix": {"type": "string"}},
    "required": ["label", "ok", "issue", "fix"], "additionalProperties": False}}},
    "required": ["images"], "additionalProperties": False}


def _photo_views(script: dict) -> list[dict]:
    """The thumbnail's photographs as views, so that they are looked at as strictly as the film's pictures."""
    return [{"name": t["name"], "picture": t["picture"], "characters": t["characters"], "lines": [], "style": "Like a real photograph."}
            for t in script.get("thumb_pictures") or [] if script.get("series") == "epics"]


FEET_SYSTEM = """You count feet in enlarged lower parts of paintings that may contain mistakes such as an extra shin or foot. For
every image (by its label): list every foot or shin end of a PERSON that you see from left to right, whose hip it leads to, and
whether the leg really joins that hip. fault: a person with a third leg or foot, or a leg that joins nobody; else empty. Feet hidden
by cloth, by dust, by a thing in front or by the picture's edge are not a fault."""
FEET_SCHEMA = {"type": "object", "properties": {"images": {"type": "array", "items": {"type": "object", "properties": {
    "label": {"type": "string"}, "feet": {"type": "array", "items": {"type": "object", "properties": {
        "where": {"type": "string"}, "belongs_to": {"type": "string"}, "joined": {"type": "boolean"}},
        "required": ["where", "belongs_to", "joined"], "additionalProperties": False}}, "fault": {"type": "string"}},
    "required": ["label", "feet", "fault"], "additionalProperties": False}}}, "required": ["images"], "additionalProperties": False}
NEAR = re.compile(r"close[- ]?up|close portrait|waist up|chest up|shoulders up", re.I)


def _wrong_feet(shown: list[tuple[dict, Path]], settings: dict) -> dict[str, dict]:
    """In the whole picture the reader missed a runner's third leg twice; with the lower half enlarged it found it, and found
    nothing in the mended picture (27 Dec 2026). One request for all pictures that show people with their feet."""
    import io

    from stories import writer

    images = []
    for view, p in shown:
        if view.get("characters") and not NEAR.search(view["picture"]):
            with Image.open(p) as im:
                im = im.convert("RGB")
                im = im.crop((0, im.height // 2, im.width, im.height))
                im = im.resize((im.width * 2, im.height * 2))
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=88)
            images.append((p.stem, buf.getvalue()))
    if not images:
        return {}
    result = writer.ask(settings, FEET_SYSTEM, "Count the feet in: " + ", ".join(n for n, _ in images), FEET_SCHEMA, images, good=True)
    bad = {}
    for r in result.get("images", []):
        m = re.search(r"scene_\d+[b-f]?(?![a-z0-9])", r.get("label", ""))
        if m and r.get("fault", "").strip().lower().rstrip(".") not in ("", "none", "empty", "no fault"):
            bad[m[0]] = {"issue": r["fault"], "fix": "Every person has exactly two legs and two feet, each leg clearly joined to its own hip."}
    return bad


def check_pictures(script: dict, paths: list[Path], settings: dict, batch: int = 6, only: set[str] | None = None) -> dict[str, dict]:
    """Picture name ("scene_07", "scene_07b") -> {"issue", "fix"} for pictures that don't show what they should. Uses Gemini's
    vision (free tier). If it can't be reached the pictures are used as painted."""
    import io

    from stories import writer

    bad: dict[str, dict] = {}
    script = {**script, "scenes": [*views(script), *_photo_views(script)]}
    if only is not None:
        keep = [i for i, p in enumerate(paths) if p.stem in only]
        script["scenes"], paths = [script["scenes"][i] for i in keep], [paths[i] for i in keep]
    for start in range(0, len(paths), batch):
        images, notes = [], []
        group = {c for s in script["scenes"][start:start + batch] for c in s.get("characters", [])}
        for c in sorted(group):
            portrait = paths[0].parent.parent / "cast" / f"{c}.png"
            if portrait.exists():
                with Image.open(portrait) as im:
                    im = im.convert("RGB")
                    im.thumbnail((512, 512))
                    buf = io.BytesIO()
                    im.save(buf, "JPEG", quality=82)
                images.append((f"cast_{c}", buf.getvalue()))
                notes.append(f"cast_{c}: the portrait of {next(t['look'] for t in script['tale_cast'] if t['id'] == c)}")
        cast_rules = CHECK_CAST if images else ""
        places = {f"{v['place']}_{v['time']}": place_look(script, v) for v in script["scenes"][start:start + batch] if place_look(script, v)}
        for key, look in places.items():
            plate = paths[0].parent.parent / "places" / f"{key}.png"
            if plate.exists():
                with Image.open(plate) as im:
                    im = im.convert("RGB")
                    im.thumbnail((512, 512))
                    buf = io.BytesIO()
                    im.save(buf, "JPEG", quality=82)
                images.append((f"place_{key}", buf.getvalue()))
                notes.append(f"place_{key}: the place, empty: {look}")
        cast_rules += CHECK_PLACE if places else ""
        for i in range(start, min(start + batch, len(paths))):
            with Image.open(paths[i]) as im:
                im = im.convert("RGB")
                im.thumbnail((1344, 768))      # large enough to count fingers
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=82)
            label = paths[i].stem
            images.append((label, buf.getvalue()))
            scene = script["scenes"][i]
            said = " ".join(l["text"] for l in scene["lines"])
            notes.append(f"{label}: {S.picture_prompt(scene, script.get('person_look', ''), script.get('tale_cast'), scene.get('style') or script.get('style'), script.get('style_scenery'))}"
                         + (f"\n   It happens at place_{scene['place']}_{scene['time']}" if place_look(script, scene) else "")
                         + f"\n   Spoken over it (Tamil): {said}")
        try:
            about = (f"The story: {script.get('title_ta', '')} -- {script.get('lesson_ta', '')} "
                     f"(today's problem: {script.get('topic', '')})\n\n")
            result = writer.ask(settings, CHECK_SYSTEM + cast_rules, about + "Meant to show:\n" + "\n".join(notes), CHECK_SCHEMA, images,
                                **({"good": True} if only is not None else {}))
        except RuntimeError as e:
            if only is not None:      # an epic never goes on with pictures nobody looked at
                raise PicturesWait("the picture reader has no free requests left today") from e
            log.warning("  the pictures couldn't be checked (%s); using them as painted", str(e)[:100])
            return bad
        answered = {}
        for r in result.get("images", []):       # the label, however it was written ("Image scene_07b:")
            if m := re.search(r"(scene_\d+[b-f]?|thumb_[a-d])(?![a-z0-9])", r.get("label", "")):
                answered[m[1]] = r
        for p in paths[start:start + batch]:
            r = answered.get(p.stem)
            if r and not r.get("ok"):
                bad[p.stem] = {"issue": r.get("issue", ""), "fix": r.get("fix", "")}
            elif not r and only is not None:      # no answer is not a yes: it is looked at again
                bad[p.stem] = {"unseen": True, "issue": "", "fix": ""}
        if only is not None:
            try:
                bad |= _wrong_feet([(v, p) for v, p in zip(script["scenes"][start:start + batch], paths[start:start + batch]) if p.stem not in bad], settings)
            except RuntimeError as e:
                raise PicturesWait("the picture reader has no free requests left today") from e
    return bad


SEEN_SCHEMA = {"type": "object", "properties": {"pictures": {"type": "array", "items": {"type": "object", "properties": {
    "label": {"type": "string"},
    "people": {"type": "array", "items": {"type": "object", "properties": {
        "who": {"type": "string"}, "box_2d": {"type": "array", "items": {"type": "integer"}}},
        "required": ["who", "box_2d"], "additionalProperties": False}},
    "flames": {"type": "array", "items": {"type": "array", "items": {"type": "integer"}}}},
    "required": ["label", "people", "flames"], "additionalProperties": False}}},
    "required": ["pictures"], "additionalProperties": False}
SEEN_SYSTEM = """For each picture give:
- people: for each cast member named for that picture, who = their id exactly as given ("tale_1"), and for
  up to two other clearly visible people who = "other"; and box_2d, the box around their HEAD
  (hair to chin) as [ymin, xmin, ymax, xmax] in 0-1000. Leave out anyone seen from behind or not found.
- flames: box_2d of every visible painted FLAME (torches, fire bowls, burning fire). Not glowing light,
  sunsets, gold or red cloth. An empty list when there is no fire."""


def see(script: dict, paths: list[Path], settings: dict, batch: int = 6) -> dict:
    """{"scene_07b": {"people": [{"who", "box"}], "flames": [box]}}: where the camera can go closer and
    what burns. Boxes are (left, top, right, bottom) fractions. Empty when no picture reader answers."""
    import io
    from concurrent.futures import ThreadPoolExecutor

    from stories import writer

    out: dict = {}
    script = {**script, "scenes": views(script)}
    by_name = {p.stem: v for p, v in zip(paths, script["scenes"])}
    looks = {t["id"]: f"{t['name']}: {t['look']}" for t in script["tale_cast"]}
    box = lambda b: [b[1] / 1000, b[0] / 1000, b[3] / 1000, b[2] / 1000]
    good = lambda b: len(b) == 4 and all(0 <= v <= 1000 for v in b) and b[2] - b[0] > 15 and b[3] - b[1] > 8

    def read(start: int) -> None:
        images, notes = [], []
        for i in range(start, min(start + batch, len(paths))):
            with Image.open(paths[i]) as im:
                im = im.convert("RGB")
                im.thumbnail((1024, 1024))
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=85)
            images.append((paths[i].stem, buf.getvalue()))
            notes.append(f"{paths[i].stem}: " + ("; ".join(f"{c} = {looks[c]}" for c in script["scenes"][i]["characters"] if c in looks) or "nobody"))
        try:
            answer = writer.ask(settings, SEEN_SYSTEM, "\n".join(notes), SEEN_SCHEMA, images)
        except RuntimeError as e:
            log.warning("  no close-ups for pictures %d-%d (%s)", start + 1, start + batch, str(e)[:100])
            return
        for r in answer.get("pictures", []):
            n = r.get("label", "")
            if n in by_name:
                cast = by_name[n]["characters"]
                people = []
                for p in r["people"]:      # the id, however it was written ("tale_1 = ...", or the name)
                    who = next((c for c in cast if c in looks and (c in p["who"] or looks[c].split(":")[0] in p["who"])), None)
                    who = who or (f"other_{len(people)}" if "other" in p["who"].lower() else None)
                    if who and good(p["box_2d"]) and who not in [q["who"] for q in people]:
                        people.append({"who": who, "box": box(p["box_2d"])})
                out[n] = {"people": people,
                          "flames": [box(b) for b in r["flames"] if good(b)]}

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(read, range(0, len(paths), batch)))
    return out


def _shape(line: LineAudio, style: dict, ffmpeg: Path, cache: Cache) -> LineAudio:
    """The spoken line in its character's voice: pitch and pace changed, word timings kept in step."""
    pitch, pace = 2 ** (style["semitones"] / 12), style["pace"]
    if abs(pitch - 1) < 1e-3 and abs(pace - 1) < 1e-3:
        return line
    out, hit = cache.lookup("story_voice", cache.key("story_voice", line.wav_path, style), ".wav")
    if not hit:
        tmp = out.with_suffix(".tmp.wav")
        subprocess.run([str(ffmpeg), "-y", "-loglevel", "error", "-i", str(line.wav_path), "-af",
                        f"rubberband=pitch={pitch:.5f}:tempo={pace:.5f}:formant={style.get('formant', 'preserved')}"
                        f":pitchq=quality,highpass=f=80,equalizer=f=3400:t=q:w=1.0:g={style.get('clarity_db', 2.0)}",
                        str(tmp)], check=True)
        tmp.replace(out)
    duration = sf.info(out).duration
    words = [Word(w.text, w.start / pace, w.end / pace) for w in line.words]
    return LineAudio(line.text, out, line.sample_rate, duration, words)


def _quicker(line: LineAudio, ffmpeg: Path, cache: Cache) -> LineAudio:
    """The spoken piece told a little faster (EPIC_PACE), its long rests shortened but never gone; the words' times follow.
    Done to the finished clip, so a change of pace never asks for a new voice."""
    out, hit = cache.lookup("story_pace", cache.key("story_pace", line.wav_path, line.duration, EPIC_PACE, REST_S, REST_KEEP, FELT_S), ".wav")
    times = out.with_suffix(".json")
    if not (hit and times.exists()):
        wav, sr = sf.read(line.wav_path, dtype="float32", always_2d=True)
        wav, n = wav.mean(axis=1), sr // 100
        level = np.sqrt((wav[:len(wav) // n * n].reshape(-1, n) ** 2).mean(axis=1))
        quiet = level < max(10 ** (-45 / 20), float(np.percentile(level, 95)) * .02) if len(level) else np.zeros(0, bool)
        edges = np.flatnonzero(np.diff(np.concatenate([[0], quiet.astype(np.int8), [0]])))
        parts, old, new, at, length = [], [0.0], [0.0], 0, 0
        for a, b in zip(edges[::2] * n, edges[1::2] * n):
            before = [w.text for w in line.words if w.start < (a + b) / 2 / sr]
            felt = bool(before) and before[-1].rstrip("\"'”’").endswith(("...", "…", "?"))
            cut = int(((b - a) / sr - (FELT_S if felt else REST_S)) * (1 - REST_KEEP) * sr)
            if cut <= 0:
                continue
            start = (a + b - cut) // 2            # out of the middle: the end of one word and the breath before the next stay whole
            parts.append(wav[at:start])
            length += start - at
            at = start + cut
            old += [start / sr, at / sr]
            new += [length / sr / EPIC_PACE] * 2
        parts.append(wav[at:])
        length += len(wav) - at
        old.append(len(wav) / sr)
        new.append(length / sr / EPIC_PACE)
        raw, tmp = out.with_suffix(".raw.wav"), out.with_suffix(".tmp.wav")
        sf.write(raw, np.concatenate(parts), sr, subtype="PCM_16")
        subprocess.run([str(ffmpeg), "-y", "-loglevel", "error", "-i", str(raw), "-af", f"atempo={EPIC_PACE}", "-ar", str(sr), str(tmp)], check=True)
        raw.unlink()
        times.write_text(json.dumps([old, new]), encoding="utf-8")
        tmp.replace(out)
    old, new = json.loads(times.read_text(encoding="utf-8"))
    info = sf.info(out)
    words = [Word(w.text, *(min(float(np.interp(t, old, new)), info.duration) for t in (w.start, w.end))) for w in line.words]
    return LineAudio(line.text, out, info.samplerate, info.duration, words)


def _paused(spoken: list, scene_of: list[int], speakers: list[str], home: set, script: dict, cache: Cache) -> list:
    """Pauses that follow the sense, on top of the even gap between lines: a beat after a question, a breath when someone else
    answers, a longer rest when the picture changes. People at home answer each other quickly; the narrator, Murugan and the
    tale take their time."""
    film = script.get("series") == "epics" and not script.get("vertical")
    spoken = list(spoken)
    for k in range(len(spoken) - 1):
        chat = speakers[k] in home and speakers[k + 1] in home and scene_of[k + 1] == scene_of[k]
        extra = 0.0 if chat else 0.20
        if spoken[k].text.rstrip().endswith("?"):
            extra += 0.15 if chat else 0.35
        if spoken[k].text.rstrip().endswith(("...", "…")):
            extra += 0.30
        if speakers[k + 1] != speakers[k]:
            extra += 0.05 if chat else 0.15
        if scene_of[k + 1] != scene_of[k]:
            extra += 0.12 if script.get("vertical") else 0.55
            if film:
                extra += 0.25 + (TITLE_S if scene_of[k + 1] == TITLE_AFTER else BREATH_S if _breathes(script["scenes"], scene_of[k]) else 0)
        if extra:
            spoken[k] = _pad(spoken[k], extra, cache)
    return spoken


def voice_gender(speaker: str, script: dict) -> str | None:
    """"man" or "woman" for a grown-up speaker (whose voice must sound like one), None for children,
    Murugan and clips with several speakers."""
    if speaker == "narrator" and script.get("narrator_voice"):
        return "man"                      # the epics' storyteller is an old man
    if speaker in ("narrator", "paatti"):
        return "woman"
    if speaker == "person":
        return "woman" if "woman" in S.person_kind(script) else "man"
    kind = {t.get("id"): t.get("kind") for t in script.get("tale_cast", [])}.get(speaker)
    if kind in ("man", "old_man"):
        return "man"
    if kind in ("woman", "old_woman"):
        return "woman"
    return None


def _hear_back(spoken: list, settings: dict, V, expect: list | None = None, names: list[str] = ()) -> None:
    """Before a story counts as made, every clip is heard back by a listening model that is NOT told
    what to expect (it writes down what it hears). A clip with any English in it (directions read
    aloud, a remark, an English accent heard as English words) is thrown away and spoken again on
    the next run. Clips already heard clean are not heard again."""
    from stories import audit

    want = {id(la): g for la, g in zip(spoken, expect or [])}
    todo = [la for la in spoken if not Path(la.wav_path).with_suffix(".heard").exists()]
    if not todo:
        return
    log.info("  listening to %d clip(s) for anything but Tamil…", len(todo))
    reports = audit.listen([(Path(la.wav_path), "(not given: write down exactly what you hear)") for la in todo], settings)
    bad = 0
    for la, r in zip(todo, reports):
        if r["heard"] is None:
            continue                                   # not heard this time: heard again on the next run
        g, heard_as = want.get(id(la)), r.get("voice")
        wrong_voice = g and heard_as in ("man", "woman") and heard_as != g
        retried = Path(la.wav_path).with_suffix(".revoiced")
        if wrong_voice and retried.exists():
            # spoken again once already and still heard so: the listener may be wrong; keep it
            log.warning("  a %s's line still sounds like a %s after one re-take; kept: %s", g, heard_as, r["heard"][:80])
            wrong_voice = False
        wrong = audit.wrong_words(la.text, r["heard"], list(names)) if names else ""
        if wrong and retried.exists():
            log.warning("  after one re-take still heard: %s; kept: %s", wrong, r["heard"][:80])
            wrong = ""
        english = audit.has_english(r["heard"])
        if english:         # three new takes all heard so: it is the listener, or the word itself; a film must not wait for ever
            count = Path(la.wav_path).with_suffix(".english")
            times = int(count.read_text()) + 1 if count.exists() else 1
            count.write_text(str(times))
            if times > 3:
                log.warning("  still heard as English after three new takes; kept: %s", r["heard"][:120])
                english = False
        if english or wrong_voice or wrong:
            if wrong:
                log.warning("  %s, it will be spoken again: %s", wrong, r["heard"][:80])
                retried.touch()
            elif wrong_voice:
                # Dec 2026: a woman's lines were spoken in a man's voice; such a clip is made again
                log.warning("  a %s's line was spoken in a %s's voice, it will be spoken again: %s", g, heard_as, r["heard"][:80])
                retried.touch()
            else:
                log.warning("  English heard in a clip, it will be spoken again: %s", r["heard"][:120])
            Path(la.wav_path).unlink(missing_ok=True)
            Path(la.wav_path).with_suffix(".words.json").unlink(missing_ok=True)
            Path(la.wav_path).with_suffix(".checked").unlink(missing_ok=True)
            bad += 1
        else:
            Path(la.wav_path).with_suffix(".heard").touch()
    unheard = sum(r["heard"] is None for r in reports)
    if bad or unheard:
        raise V.VoiceLimit(f"{bad} clip(s) had wrong words, a wrong voice or English in them and {unheard} could not be heard yet: "
                           "they are spoken / heard again on the next run, before the story is finished")


def _cast_voices(script: dict, voices: dict, home: set[str]) -> tuple[dict[str, dict], dict[str, str]]:
    """For every speaker of the story: its voice settings, and a plain name for the speech prompt.
    Two characters never share a voice: the second of a kind takes the next of that kind's "alts"."""
    tale = {t["id"]: t for t in script.get("tale_cast", [])}
    roles, names, taken = {}, {}, set()
    order = list(dict.fromkeys(l["speaker"] for sc in script["scenes"] for l in sc["lines"]))
    for n, sp in enumerate(order):
        role = dict(S.voice_for(sp, script.get("tale_cast"), voices, home, script))
        for alt in [role["voice"], *role.get("alts", [])]:
            if alt not in taken:
                role["voice"] = alt
                break
        taken.add(role["voice"])
        roles[sp] = role
        label = {"narrator": "Narrator", "murugan": "Murugan", "paatti": "Paatti", "ilango": "Ilango", "kuzhali": "Kuzhali"}.get(sp)
        if not label:
            raw = (tale[sp].get("name") if sp in tale else script.get("person_look", "").split(",")[0]) or ""
            label = "".join(ch for ch in (raw.split() or [""])[0] if ch.isalpha()) or f"Speaker{n + 1}"
        while label in names.values():
            label += "2"
        names[sp] = label
    return roles, names


def _pad(line: LineAudio, seconds: float, cache: Cache) -> LineAudio:
    """The same line followed by `seconds` of silence (so the pause before the next line is longer)."""
    out, hit = cache.lookup("story_pause", cache.key("story_pause", line.wav_path, round(seconds, 2)), ".wav")
    if not hit:
        wav, sr = sf.read(line.wav_path, dtype="float32")
        sf.write(out, np.concatenate([wav, np.zeros(int(seconds * sr), np.float32)]), sr, subtype="PCM_16")
    return LineAudio(line.text, out, line.sample_rate, line.duration + seconds, line.words)


def speak(script: dict, folder: Path, settings: dict, cfg: dict, cache: Cache) -> tuple[list, list, list, set]:
    """(every spoken piece, its scene, its speaker, the people at home). Finished lines are kept, so
    a story whose free voice lines run out today goes on tomorrow."""
    ff = cfg["paths"]["ffmpeg"]
    # voices: every line by its speaker's voice; remember which scene each line belongs to
    home = S.home_people(script["scenes"])
    spoken, scene_of, speakers = [], [], []
    acting = settings.get("acting", {})
    if acting.get("enabled"):
        # Acted voices: each line spoken as its character with the feeling of the moment (stories/voice.py)
        from stories import voice as V
        from stories.writer import ask

        if V.directions(script, lambda system, user, schema: ask(settings, system, user, schema)):
            (folder / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=1), encoding="utf-8")
        if script.get("series") == "epics":   # their own key if there is one; else the free lines all stories share
            from autopilot.settings import api_key

            if api_key("GEMINI_API_KEY_EPICS"):
                settings = {**settings, "acting": {**settings["acting"], "keys": ["GEMINI_API_KEY_EPICS", *settings["acting"].get("keys", [])]}}
        actor = V.Actor(settings, cache, ff)
        total = sum(len(sc["lines"]) for sc in script["scenes"])
        done = missing = 0
        # How this story's voices are made is fixed when it is written ("voice_per"): a story already
        # being voiced line by line keeps that way, so its finished lines stay in use.
        by_scene = script.get("voice_per", "turn") == "scene"
        if by_scene:
            # A whole scene in one or two requests (two speakers at a time): about half the requests
            # of a story, and the people answer each other in one breath.
            roles, names = _cast_voices(script, acting["voices"], home)
            for i, scene in enumerate(script["scenes"]):
                for chunk in V.chunks(scene["lines"], names):
                    try:
                        spoken.append(actor.speak_scene(chunk, names, roles))
                    except V.VoiceLimit:
                        if not actor.models:
                            raise
                        missing += 1          # no clean take of this piece today: the others are still made
                        continue
                    scene_of.append(i)
                    speakers.append(chunk[-1]["speaker"] if len({l["speaker"] for l in chunk}) == 1 else "several")
                    done += len(chunk)
                log.info("  scene %d of %d spoken (%d of %d lines)", i + 1, len(script["scenes"]), done, total)
        for i, scene in enumerate([] if by_scene else script["scenes"]):
            # One request speaks a character's consecutive lines in the scene (the free allowance is
            # counted in requests, and a thought spoken in one breath sounds more natural anyway).
            turns: list[list[dict]] = []
            for line in scene["lines"]:
                if turns and turns[-1][0]["speaker"] == line["speaker"]:
                    turns[-1].append(line)
                else:
                    turns.append([line])
            for turn in turns:
                role = S.voice_for(turn[0]["speaker"], script.get("tale_cast"), acting["voices"], home, script)
                if len(turn) > 1 and all(actor.made(l["text"], role, l["tone"]) for l in turn):
                    parts = [(l["text"], l["tone"]) for l in turn]          # spoken one by one on an earlier run
                elif len(turn) > 1:
                    parts = [(" ".join(l["text"] for l in turn),
                              " Then: ".join(dict.fromkeys(l["tone"] for l in turn)))]
                else:
                    parts = [(turn[0]["text"], turn[0]["tone"])]
                for text, tone in parts:
                    try:
                        spoken.append(actor.speak(text, role, tone))
                    except V.VoiceLimit:
                        if not actor.models:
                            raise
                        missing += 1          # no clean take of this line today: the others are still made
                        continue
                    scene_of.append(i)
                    speakers.append(turn[0]["speaker"])
                done += len(turn)
            log.info("  scene %d of %d spoken (%d of %d lines)", i + 1, len(script["scenes"]), done, total)
        if missing:
            raise V.VoiceLimit(f"{missing} line(s) still need a clean take")
        _hear_back(spoken, settings, V, [voice_gender(sp, script) if sp != "several" else None for sp in speakers],
                   [t["name"] for t in script.get("tale_cast", [])] if script.get("series") == "epics" else [])
        voice = None
    else:
        voice = tts.FastPitchVoice(cfg["paths"]["checkpoints"], int(cfg["run"]["threads"]))
        for i, scene in enumerate(script["scenes"]):
            for line in scene["lines"]:
                style = S.voice_for(line["speaker"], script.get("tale_cast"), settings["voices"], home, script)
                raw = tts.synthesize_lines([line["text"]], style["speaker"], voice, cache)[0]
                spoken.append(_shape(raw, style, ff, cache))
                scene_of.append(i)
                speakers.append(line["speaker"])
    del voice
    return spoken, scene_of, speakers, home


def _breathes(scenes: list[dict], i: int) -> bool:
    """The music speaks alone after this scene: only where music plays, and never beside the title."""
    s = scenes[i]
    return bool(s.get("breath")) and i + 1 != TITLE_AFTER and bool(s.get("music")) and s["music"][-1]["cue"] != "none"


def _epic_scenes(script: dict, aud, scene_of: list[int], bounds: list[float], images: list, pictures: list[Path], cfg: dict,
                 work: Path, ass: Path) -> list:
    """The epics' finishing: score and strokes into the mix, a depth camera for every picture, titles."""
    from stories import soundtrack

    scenes, W, H = script["scenes"], cfg["video"]["width"], cfg["video"]["height"]
    title = None
    if len(scenes) > TITLE_AFTER and not script.get("vertical"):      # the title stands in the pause before that scene speaks
        first = aud.line_spans[scene_of.index(TITLE_AFTER)][0]
        bounds[TITLE_AFTER] = first - TITLE_S - 0.3
        title = (first - TITLE_S, first - 0.3)
    starts = _line_starts(scenes, aud, scene_of)
    hits = [(s.get("hit", "none"), starts[i][min(max(int(s.get("hit_line", 1)), 1), len(starts[i])) - 1] - 0.35)
            for i, s in enumerate(scenes)]
    if title:
        hits.append(("gong", title[0]))
    breaths = [] if script.get("vertical") else [
        (max(w.end for w in aud.words if scene_of[w.line] == i) + .4, starts[i + 1][0] - .3)
        for i in range(len(scenes) - 1) if _breathes(scenes, i)]
    seed = sum(ord(c) for c in script.get("story_id", "")) + 100
    log.info("  composing the score, the places and %d strokes…", sum(h[0] != "none" for h in hits))
    aud.mix_path = soundtrack.mix(aud.mix_path, scenes, bounds, hits, seed, work / "epic_mix.wav", [*([title] if title else []), *breaths],
                                  soundtrack.by_event(scenes, bounds, starts))
    aud.loudnorm_filter = audio._measure_loudnorm(cfg["paths"]["ffmpeg"], aud.mix_path, cfg["audio"])
    shots, seen_in = [], script.get("seen", {})
    shown = views(script)
    if not script.get("vertical"):
        moves = cinema.vary([v.get("camera", "push_in") for v in shown], [v.get("mood", "") for v in shown])
        shown = [{**v, "camera": c} for v, c in zip(shown, moves)]
    when = [bounds[v["scene"] - 1] if v["line"] == 1 else starts[v["scene"] - 1][v["line"] - 1] - 0.25 for v in shown] + [bounds[-1]]
    for i, (image, p, view) in enumerate(zip(images, pictures, shown)):
        depth = cinema.load_depth(p.with_suffix(".depth.png"), (image.shape[1], image.shape[0]))
        look = seen_in.get(view["name"]) or (seen_in.get(str(view["scene"]), {}) if view["line"] == 1 else {})
        said = starts[view["scene"] - 1][view["line"] - 1:][:len(view["lines"])]
        flames = cinema.flame_mask(image, look.get("flames", []), [q["box"] for q in look.get("people", [])])
        image = cinema.finish(image, view.get("mood", "peace"))
        cuts = cinema.plan_cuts(view, when[i], when[i + 1], said, look, quick=bool(script.get("vertical")))
        depth = cinema.calm(image, depth)
        shots.append(cinema.Scene(image, depth, when[i], when[i + 1], view, W, H, 50 + i, hits, cuts, flames))
        # as in films: another angle in the same place is a clean cut; a new place or time melts in
        root = {p["id"]: p.get("of") or p["id"] for p in script.get("places", [])}       # the hall and its other side are one place
        where = lambda v: (root.get(v.get("place")), v.get("time"))
        shots[-1].hard = i > 0 and bool(view.get("place")) and where(view) == where(shown[i - 1])
    if script.get("vertical"):
        cinema.short_titles(ass, H, W, script["hook_ta"], script.get("source_name_ta", ""), aud.duration)
        return shots
    seen, names = set(), []
    known = {t["id"]: t["name"] for t in script["tale_cast"]}
    for i, s in enumerate(scenes):     # a name when someone is first seen alone or is the one speaking
        for who in dict.fromkeys([*s["characters"], *(l["speaker"] for l in s["lines"] if l["speaker"] in known)]):
            if who not in s["characters"] and i < TITLE_AFTER:
                continue
            speaks = next((starts[i][j] for j, l in enumerate(s["lines"]) if l["speaker"] == who), None)
            if i >= TITLE_AFTER and who not in seen and (speaks or len(s["characters"]) == 1):
                seen.add(who)
                names.append((known[who], speaks or starts[i][0]))
    behind = next((v["name"] for v, s in zip(shown, shots) if title and s.start <= title[1] <= s.end), "")
    faces = [q["box"] for q in script.get("seen", {}).get(behind, {}).get("people", [])]
    low = any(b[1] < .42 for b in faces)
    if title and not low:      # it may stay over the first words; a low title would stand on their captions
        title = (title[0], title[1] + 1.4)
    cinema.titles(ass, H, W, script["title_ta"], script.get("series_name_ta", ""), title, names, aud.duration,
                  script.get("source_name_ta", ""), script.get("author_line_ta", ""), low=low)
    return shots


def _line_starts(scenes: list[dict], aud, scene_of: list[int]) -> list[list[float]]:
    """When each line of each scene begins (a spoken piece can hold several lines: counted in words)."""
    words: list[list[float]] = [[] for _ in scenes]
    for w in aud.words:
        words[scene_of[w.line]].append(w.start)
    out = []
    for s, ws in zip(scenes, words):
        at, row = 0, []
        for line in s["lines"]:
            row.append(ws[min(at, len(ws) - 1)])
            at += len(line["text"].split())
        out.append(row)
    return out


ROUNDS = 4      # paintings of one picture before the empty place is shown instead


def _photo_judged(script: dict, p: Path, why: dict | None, seen: dict) -> None:
    """A thumbnail photograph that is wrong is taken again; after ROUNDS it is given up (the others, or the film's own
    paintings, make the thumbnail)."""
    if not why:
        seen[p.stem] = "right"
        return
    seen[p.stem] = int(seen.get(p.stem, 0)) + 1
    log.info("  %s, photograph %d: %s", p.stem, seen[p.stem], why["issue"][:140])
    p.unlink(missing_ok=True)
    script["photo_try"] = int(script.get("photo_try", 0)) + 1
    script.setdefault("fixes", {})[p.stem] = why["fix"]
    if seen[p.stem] >= ROUNDS:
        script["thumb_pictures"] = [t for t in script["thumb_pictures"] if t["name"] != p.stem]
        seen.pop(p.stem)


def send_back(folder: Path, wrong: str) -> None:
    """The report card failed: what it named is undone, so that the next run makes it anew (other paintings, other offers)."""
    path, state = folder / "script.json", folder / "pictures" / ".right.json"
    script = json.loads(path.read_text(encoding="utf-8"))
    seen = json.loads(state.read_text(encoding="utf-8")) if state.exists() else {}
    script["round"] = int(script.get("round", 0)) + 1
    again = script.pop("empty_places", [])
    if "thumbnail" in wrong:
        old = script.pop("thumbnail", None) or {}
        script["offer_faults"] = [*(old.get("review") or {}).get("faults", []), f"not strong enough: {old.get('youtube_title', '')} / {old.get('line1', '')} {old.get('line2', '')}"]
        script["photo_try"] = int(script.get("photo_try", 0)) + 1
        again += [t["name"] for t in script.get("thumb_pictures") or []]
    for n in again:
        seen.pop(n, None)
        for end in (".png", ".depth.png"):
            (folder / "pictures" / f"{n}{end}").unlink(missing_ok=True)
    if state.exists():
        state.write_text(json.dumps(seen), encoding="utf-8")
    path.write_text(json.dumps(script, ensure_ascii=False, indent=1), encoding="utf-8")


def _approved_pictures(script: dict, folder: Path, work: Path, settings: dict) -> list[Path]:
    """The epics' pictures, each looked at until it is right. What was found right is remembered (pictures/.right.json),
    so a run that ends early loses nothing. A picture still wrong after ROUNDS paintings becomes its empty place: a hut
    without people is always true, a man with three legs never (the owner found one, 26 Dec 2026)."""
    state = folder / "pictures" / ".right.json"
    first = ROUNDS * int(script.get("round", 0))      # another seed when the report card sent the film back
    pictures = paint(script, folder, work, attempt=first)
    seen = json.loads(state.read_text(encoding="utf-8")) if state.exists() else {}      # name -> "right" or paintings so far
    photos = lambda: [p for t in script.get("thumb_pictures") or [] if (p := folder / "pictures" / f"{t['name']}.png").exists()]
    silent = 0
    while todo := [p for p in [*pictures, *photos()] if seen.get(p.stem) != "right"]:
        batch = todo[:6]
        bad = check_pictures(script, [*pictures, *photos()], settings, only={p.stem for p in batch})
        silent = silent + 1 if all(bad.get(p.stem, {}).get("unseen") for p in batch) else 0
        if silent == 3:
            raise PicturesWait("the picture reader gives no answer about some pictures")
        for p in batch:
            why = bad.get(p.stem)
            if why and why.get("unseen"):
                continue
            if p.stem.startswith("thumb_"):
                _photo_judged(script, p, why, seen)
                continue
            tries = int(seen.get(p.stem, 0)) + 1
            view = next(v for v in views(script) if v["name"] == p.stem)
            plate = folder / "places" / f"{view.get('place')}_{view.get('time')}.png"
            if not why:
                seen[p.stem] = "right"
                continue
            log.info("  %s, painting %d: %s", p.stem, tries, why["issue"][:140])
            seen[p.stem] = tries
            p.with_suffix(".depth.png").unlink(missing_ok=True)
            if tries >= ROUNDS and plate.exists():
                shutil.copyfile(plate, p)
                seen[p.stem] = "right"
                script.setdefault("empty_places", []).append(p.stem)
                log.warning("  %s is still wrong after %d paintings: the empty place is shown", p.stem, tries)
            else:
                script.setdefault("fixes", {})[p.stem] = why["fix"]
                p.unlink(missing_ok=True)
        state.write_text(json.dumps(seen), encoding="utf-8")
        (folder / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=1), encoding="utf-8")
        if any(not p.exists() for p in batch):
            pictures = paint(script, folder, work, attempt=first + max([int(t) for t in seen.values() if t != "right"], default=0))
    log.info("  all %d pictures show their scenes", len(pictures))
    return pictures


def make(folder: Path, settings: dict) -> Path:
    script = json.loads((folder / "script.json").read_text(encoding="utf-8"))
    cfg = deep_merge(load_config(), VIDEO)
    cfg["paths"] = {**cfg["paths"]}
    cfg["effects"]["hook"]["text"] = script["title_ta"]
    cfg["effects"]["outro"]["text"] = script["source_line_ta"]
    epic = script.get("series") == "epics"
    if epic:   # its own score, camera and titles (stories/soundtrack.py, stories/cinema.py)
        cfg = deep_merge(cfg, EPIC_VIDEO)
        cfg["paths"]["bgm"] = None
    upright = bool(script.get("vertical"))
    name = f"{folder.parent.name}_short" if upright else folder.name
    if upright:
        cfg = deep_merge(cfg, SHORT_VIDEO)
    cache = Cache(cfg["paths"]["cache"])
    work = cfg["paths"]["cache"] / "work" / f"story_{name}"
    work.mkdir(parents=True, exist_ok=True)
    ff = cfg["paths"]["ffmpeg"]

    strict = epic and script.get("places")
    pictures = _approved_pictures(script, folder, work, settings) if strict else paint(script, folder, work)
    for attempt in () if strict else (1, 2):   # look at every picture; repaint the ones that don't show their scene
        marker = folder / "pictures" / f".checked_{attempt}"
        if marker.exists():
            continue
        bad = check_pictures(script, pictures, settings)
        marker.write_text(json.dumps(bad, ensure_ascii=False, indent=1), encoding="utf-8")
        if not bad:
            log.info("  all %d pictures show their scenes", len(pictures))
            break
        by_name = {p.stem: p for p in pictures}
        for n, why in bad.items():
            if n not in by_name:
                continue
            log.info("  %s repainted: %s", n, why["issue"][:110])
            script.setdefault("fixes", {})[n] = why["fix"]
            by_name[n].unlink(missing_ok=True)
        (folder / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=1), encoding="utf-8")
        pictures = paint(script, folder, work, attempt=attempt)
    for p in pictures:   # a tall or square picture would be cropped to a strip: refuse it
        with Image.open(p) as im:
            if not upright and im.width < im.height * 1.6:
                raise RuntimeError(f"{p.name} is {im.width}x{im.height}: story pictures must be wide (16:9)")

    if epic:
        try:
            depth.maps(pictures)
        except Exception as e:  # noqa: BLE001 -- the camera is only flatter without them
            log.warning("  no depth maps (%s)", str(e).splitlines()[0][:160])
    if epic and not script.get("seen"):
        script["seen"] = see(script, pictures, settings)
        (folder / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=1), encoding="utf-8")
    spoken, scene_of, speakers, home = speak(script, folder, settings, cfg, cache)
    if epic:
        spoken = [_quicker(line, ff, cache) for line in spoken]
    spoken = _paused(spoken, scene_of, speakers, home, script, cache)
    aud = audio.make_audio(spoken, cfg, work)
    log.info("  %.0f s of story, %d lines, %d scenes", aud.duration, len(spoken), len(pictures))

    ass = captions.write_ass(work / "captions.ass", aud.words, aud.duration, cfg, script["title_ta"])

    # each picture is on screen from just before its first line to just before the next scene's
    effects = enabled_effects(cfg["effects"])
    images = [visuals.bake_image(p, cfg, effects, cache) for p in pictures]
    starts = []
    for i in range(len(script["scenes"])):
        first = scene_of.index(i)
        starts.append(0.0 if i == 0 else (aud.line_spans[first - 1][1] + aud.line_spans[first][0]) / 2)
    bounds = [*starts, aud.duration]
    if epic:
        segments = _epic_scenes(script, aud, scene_of, bounds, images, pictures, cfg, work, ass)
    # where each scene starts in the video (the epics' teaser Shorts are cut from it: stories/teaser.py)
    (folder / "timeline.json").write_text(json.dumps({"scene_starts": bounds}), encoding="utf-8")
    kb, rng = cfg["effects"]["kenburns"], np.random.default_rng(7)
    segments = segments if epic else []
    for i, image in enumerate([] if epic else images):
        zoom_in = i % 2 == 0
        z0, z1 = (1.0, 1.0 + kb["zoom"]) if zoom_in else (1.0 + kb["zoom"], 1.0)
        direction = rng.uniform(-1, 1, 2) * (kb["pan"] / max(kb.get("headroom", visuals.HEADROOM) - 1, 1e-6))
        segments.append(visuals.Segment(image, bounds[i], bounds[i + 1], z0, z1, (float(direction[0]), float(direction[1]))))

    out = settings["paths"]["output"] / f"{name}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    render.render(segments, effects, ass, aud, cfg, work, out)
    shutil.copyfile(out, folder / "video.mp4")
    if upright:
        log.info("✅ %s (%.0f s)", out, aud.duration)
        return out
    try:   # the thumbnail: pictures, crops and words chosen from the story itself (stories/thumbnail.py)
        from stories import thumbnail
        from stories.writer import ask

        thumbnail.for_story(folder, script, [p for p, v in zip(pictures, views(script)) if v["line"] == 1], lambda sy, us, sc, im: ask(settings, sy, us, sc, im, good=epic), ff)
        log.info("  thumbnail: %s", folder / "thumbnail.jpg")
    except Exception as e:  # noqa: BLE001 -- the video is made; the thumbnail can be drawn on the next run
        if epic:      # an epic publishes itself: never without a thumbnail that was judged
            raise PicturesWait(f"the thumbnail is not judged yet: {str(e).splitlines()[0][:160]}") from e
        log.warning("  the thumbnail was not made (%s)", str(e).splitlines()[0][:160])
    log.info("✅ %s (%.0f s)", out, aud.duration)
    return out
