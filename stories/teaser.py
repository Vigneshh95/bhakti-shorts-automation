"""The one Short of each epic (the owner, 26 Dec 2026: "one is enough... it should make people click the full video").

Not a piece cut out of the film, as before, but a small upright film of its own: 6-7 new pictures painted tall with the
film's own faces and places, a cold open on the most impossible moment, and a stop just before the answer. It is written from
the finished film's script (write), made by the same steps as the film (stories/make.py, script["vertical"]) in
<film folder>/short, and goes public the morning after the film, so that the whole story is there when a viewer looks for it."""
from __future__ import annotations

import copy
import json
import os
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from shorts.config import ROOT, load_config
from shorts.log import log
from stories import check
from stories import script as S

IST = timezone(timedelta(hours=5, minutes=30))
TIME, DAYS_AFTER = "07:00", 1        # Friday's film -> Saturday morning, far from the daily 18:30 Short
SCENES, LETTERS, FIRST = (5, 7), (230, 420), 60      # about 30 to 50 seconds; the first line is one breath
SEEDS = ROOT / ".cache" / "assets_repo" / "story_episodes"

SYSTEM = """You write ONE YouTube Short in Tamil that makes a stranger who is swiping stop, and then want the whole film.
You get the script of the finished film (a story of {epic} told from the book). The Short is its own small story, not a summary.

- Scene 1, the first second: the most impossible or most painful moment of the film, in one short line (at most {first} letters).
  A person and what is at stake. No greeting, no "ஒரு ஊரில்", no name nobody knows ("ஒரு முனிவர்" is better).
- Then only what is needed to feel it: who, what was done to them, why it is unjust or impossible. Every line adds a new
  fact and leads to the next with "but" or "therefore". Plain spoken words, short lines, one thought in each.
- One line at least is spoken by a person of the story, at the hottest moment.
- STOP at the edge: the last line is the one question that only the film answers, and that the film truly answers. Never tell or hint the
  answer, the curse's result or how it ends. A viewer must be unable to guess it. The film's title, its thumbnail words and its first two
  scenes must not already answer the question either; the film answers it in its second half.
- {smin} to {smax} scenes, one or two lines in each, {lmin} to {lmax} Tamil letters in all. Tamil script only, no digits.
- True to the film: only its events and people, nothing added, nothing promised that the film does not give.
- picture: a TALL upright picture (English, one full sentence): one or two people, LARGE, faces with a strong clear feeling,
  one action, everyone's arms and legs simple to see. Nothing important in the lowest third (the words stand there). No writing. The
  pictures differ in size and angle: a face, a whole figure, a hand. Do not describe faces or clothes: their portraits do that.
- characters: ids of the film's cast seen in it. place and time: ONLY these pairs, already painted: {pairs}
- mood, music, ambience, hit, hit_line, fx, camera: as in the film. Music from the first moment; one stroke at the shock.
- hook_ta: 2 to 4 words that stand large over the first seconds, other words than the first line.
- title: at most 60 Tamil letters, the viewer's own question or the impossible fact, without the answer, no hashtag.
Nothing disrespectful to any god, sage, faith or group; no blood, nothing sexual."""

REVIEW = """You are a strict judge of YouTube Shorts for Tamil families. You get a film's script and a Short made for it. ok=false if: the
Short gives away or lets one guess the answer to its last question or the film's ending; the film never answers that question; the film's title, thumbnail words or first two scenes already answer it; it
says anything the film does not say; the first line is not a shock or an open wound that stops a swiping thumb; a line is needless or is
hard to understand without the film; the Tamil is stiff or wrong; a picture does not fit its line or asks for something
impossible. Give each fault in issues with a better line. Small matters of taste: ok=true."""


def _schema() -> dict:
    from stories.epics import SCHEMA

    scene = copy.deepcopy(SCHEMA["properties"]["scenes"]["items"])
    for key in ("shots", "breath"):
        scene["properties"].pop(key)
        scene["required"].remove(key)
    return {"type": "object", "properties": {"hook_ta": {"type": "string"}, "title": {"type": "string"},
                                             "scenes": {"type": "array", "items": scene}},
            "required": ["hook_ta", "title", "scenes"], "additionalProperties": False}


def pairs(film: dict) -> set[tuple[str, str]]:
    """(place, time) of every picture of the film."""
    from stories.make import views

    return {(v.get("place", ""), v.get("time", "")) for v in views(film)}


def validate(data: dict, film: dict) -> list[str]:
    errors, scenes = [], data.get("scenes", [])
    lines = [l for s in scenes for l in s.get("lines", [])]
    ids, letters = {t["id"] for t in film["tale_cast"]}, sum(len(l["text"]) for l in lines)
    if not SCENES[0] <= len(scenes) <= SCENES[1]:
        errors.append(f"{SCENES[0]} to {SCENES[1]} scenes, not {len(scenes)}")
    if not LETTERS[0] <= letters <= LETTERS[1]:
        errors.append(f"{letters} letters in all: {LETTERS[0]} to {LETTERS[1]} are wanted")
    if lines and len(lines[0]["text"]) > FIRST:
        errors.append(f"the first line is longer than {FIRST} letters")
    if lines and "?" not in lines[-1]["text"]:
        errors.append("the last line must be the open question")
    if not any(l["speaker"] != "narrator" for l in lines):
        errors.append("one line must be spoken by a person of the story")
    for i, s in enumerate(scenes, 1):
        if not 1 <= len(s.get("lines", [])) <= 2:
            errors.append(f"scene {i}: one or two lines")
        if (s.get("place"), s.get("time")) not in pairs(film):
            errors.append(f"scene {i}: {s.get('place')} at {s.get('time')} is not one of the painted places")
        if len(s.get("picture", "")) < 30 or S._WRITING.search(s.get("picture", "")):
            errors.append(f"scene {i}: a full picture description without any writing in it")
        for who in [*s.get("characters", []), *(l["speaker"] for l in s.get("lines", []) if l["speaker"] != "narrator")]:
            if who not in ids:
                errors.append(f"scene {i}: {who} is not in the film's cast")
        for l in s.get("lines", []):
            if not S._TAMIL.match(l["text"].strip()):
                errors.append(f"scene {i}: only Tamil script: {l['text']}")
    if not 1 <= len(data.get("hook_ta", "").split()) <= 4 or len(data.get("hook_ta", "")) > 26:
        errors.append("hook_ta: 2 to 4 words, at most 26 letters")
    if not 10 <= len(data.get("title", "")) <= 66 or "#" in data.get("title", ""):
        errors.append("title: 10 to 60 letters, without a hashtag")
    return errors


def to_script(data: dict, film: dict) -> dict:
    """The upright film's script: its own scenes, everything else (people, voices, places, style) from the film."""
    keep = ("series", "epic", "story_id", "topic", "lesson_ta", "tale_cast", "person_look", "person_kind", "source_line_ta", "source_name_ta",
            "style", "style_scenery", "narrator_voice", "voice_per", "places", "title_ta")
    out = {k: film[k] for k in keep if k in film}
    for k in ("style", "style_scenery"):
        out[k] = out[k].replace("wide 16:9 composition", "tall upright 9:16 composition, the people large in the upper two thirds")
    return {**out, "vertical": True, "hook_ta": data["hook_ta"], "short_title": data["title"],
            "scenes": [{"shots": [], **s} for s in data["scenes"]]}


def write(film: dict, settings: dict) -> dict:
    from stories.writer import MAX_DRAFTS, ask

    system = SYSTEM.format(epic=film.get("source_name_ta", ""), smin=SCENES[0], smax=SCENES[1], lmin=LETTERS[0], lmax=LETTERS[1], first=FIRST,
                           pairs="; ".join(f"{p} at {t}" for p, t in sorted(pairs(film))))
    cast = "\n".join(f"{t['id']} = {t['name']}: {t['look']}" for t in film["tale_cast"])
    told = "\n".join(f"{i}. [{s['place']}, {s['time']}] " + " ".join(f"{l['speaker']}: {l['text']}" for l in s["lines"])
                     for i, s in enumerate(film["scenes"], 1))
    words = " ".join((film.get("thumbnail") or {}).get(k, "") for k in ("line1", "line2"))
    base = user = f"THE CAST\n{cast}\n\nTHE FILM: {film.get('youtube_title', '')}\nIts thumbnail words: {words}\n{told}"
    for draft in range(1, MAX_DRAFTS + 1):
        log.info("  writing the Short, draft %d", draft)
        data = ask(settings, system, user, _schema(), good=True)
        problems = validate(data, film)
        if not problems:
            review = ask(settings, REVIEW, base + "\n\nTHE SHORT\n" + json.dumps(data, ensure_ascii=False, indent=1), S.REVIEW_SCHEMA, good=True)
            if review.get("ok"):
                return to_script(data, film)
            problems = review.get("issues") or ["the judge would swipe on"]
        log.warning("  the Short's draft was rejected: %s", "; ".join(problems)[:300])
        user = (base + "\n\nYour previous Short had these problems; fix all of them:\n- " + "\n- ".join(problems)
                + "\nPrevious answer:\n" + json.dumps(data, ensure_ascii=False))
    raise RuntimeError(f"no Short passed after {MAX_DRAFTS} drafts")


def slot(story_slot: str) -> datetime:
    """The morning after the film goes public."""
    day = datetime.fromisoformat(story_slot).astimezone(IST).date() + timedelta(days=DAYS_AFTER)
    h, m = (int(x) for x in TIME.split(":"))
    return datetime(day.year, day.month, day.day, h, m, tzinfo=IST)


def make_short(folder: Path, settings: dict) -> Path | None:
    """<folder>/short/video.mp4; None when this machine does not have what it is made from. May need several days
    (free painting and voices): what is finished is kept, VoiceLimit says that it goes on tomorrow."""
    from stories import make

    short, seed = folder / "short", SEEDS / folder.name / "short"
    if not (short / "script.json").exists() and (seed / "script.json").exists():
        shutil.copytree(seed, short, dirs_exist_ok=True)      # written elsewhere, with its portraits and places
    here = "cloud" if os.environ.get("GITHUB_ACTIONS") else "laptop"
    if (short / "maker.json").exists() and json.loads((short / "maker.json").read_text(encoding="utf-8")).get("where") != here:
        return None
    if (short / "video.mp4").exists():
        return short / "video.mp4"
    if not (short / "script.json").exists():
        if not (folder / "cast").is_dir() or not (folder / "places").is_dir():
            return None
        film = json.loads((folder / "script.json").read_text(encoding="utf-8"))
        script = write(film, settings)
        for name in ("cast", "places"):
            shutil.copytree(folder / name, short / name, dirs_exist_ok=True)
        (short / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=1), encoding="utf-8")
    log.info("▶ the Short of %s", folder.name)
    make.make(short, settings)
    if wrong := check.short(short, load_config()["paths"]["ffmpeg"]):      # mended twice, then the film goes on without a Short
        tries = short / "card_tries"
        count = int(tries.read_text()) + 1 if tries.exists() else 1
        tries.write_text(str(count))
        (short / "video.mp4").replace(short / "refused.mp4")
        make.send_back(short, wrong)
        if count >= 3:
            log.warning("  no Short for %s: %s", folder.name, wrong)
            (folder / "teasers_done").write_text(wrong, encoding="utf-8")
            return None
        raise RuntimeError(f"the Short is made again: {wrong}")
    return short / "video.mp4"


def publish(folder: Path, settings: dict, interactive: bool = False) -> list[dict]:
    """Makes the film's Short and, once the film itself is public or has its date, uploads it (folder/teasers.json keeps what is
    up: never twice)."""
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    from autopilot import youtube as Y
    from stories import publish as P

    story = json.loads((folder / "published.json").read_text(encoding="utf-8"))
    record_path = folder / "teasers.json"
    done = json.loads(record_path.read_text(encoding="utf-8")) if record_path.exists() else []
    if done or story.get("rejected"):
        (folder / "teasers_done").write_text("", encoding="utf-8")   # nothing more to make: the film's files may go
        return done
    path = make_short(folder, settings)
    if path is None or story.get("waiting"):
        return done
    film = json.loads((folder / "script.json").read_text(encoding="utf-8"))
    script = json.loads((folder / "short" / "script.json").read_text(encoding="utf-8"))
    when = slot(story["slot"])
    if when - datetime.now(IST) < timedelta(hours=1):
        when = datetime.now(IST).replace(hour=7, minute=0, second=0, microsecond=0) + timedelta(days=1)
    title = f"{script['short_title'][:88]} #Shorts"
    desc = "\n".join([f"முழுக் கதை: இந்த Short-இல் சேனல் பெயருக்குக் கீழே உள்ள படத்தின் பெயரைத் தொடுங்கள், அல்லது BrahmaNadagam சேனலில்: {film['youtube_title']}",
                      f"https://youtu.be/{story['video_id']}", "",
                      f"மூலம்: {film['source_name_ta']} — {film['source_meaning_ta']}", "",
                      "The pictures, voices and music were made with AI.", "",
                      " ".join(dict.fromkeys([*film.get("hashtags", []), "#Shorts"]))])
    body = {"snippet": {"title": title[:100], "description": desc[:4900], "tags": film.get("tags", [])[:20],
                        "categoryId": "22", "defaultLanguage": "ta", "defaultAudioLanguage": "ta"},
            "status": {"privacyStatus": "private", "publishAt": when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}}
    yt = build("youtube", "v3", credentials=Y._credentials(P.channel("epics", settings["youtube"]["epics"]), interactive), cache_discovery=False)
    response = yt.videos().insert(part="snippet,status", body=body, media_body=MediaFileUpload(str(path), resumable=True)).execute()
    done.append({"video_id": response["id"], "slot": when.isoformat(), "title": title})
    record_path.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "teasers_done").write_text("", encoding="utf-8")
    log.info("✅ the Short is uploaded https://youtu.be/%s -- public %s", response["id"], when.strftime("%a %d %b %H:%M IST"))
    return done
