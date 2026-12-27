"""Paints a Short on Cloudflare's free allowance and looks at every picture (Gemini's eyes): only a picture without
faults is used. What was wrong goes back to the painter; a picture that never comes right is left out and the one
before it stays, as long as enough good ones remain."""
from __future__ import annotations

import io
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

from autopilot.variety import make as M
from autopilot.variety.write import LIGHT, MODELS, Wait, _I, _S, _list, _obj, ask
from shorts.config import ROOT
from shorts.log import log

SIZE, ROUNDS, EACH = (768, 1344), 4, 2


class BadPictures(RuntimeError):
    """Too few pictures came right: this Short is given up."""


LOOK_SYSTEM = """You are the last pair of eyes before thousands of people see these paintings in a devotional Tamil Short. For each picture you get its label and the
ORDER the painter was given: judge the picture only by its order and the list below. References of the people come first (labels ref_...).
Look at every picture slowly. First count, for every person: arms, hands, fingers on each visible hand, legs, feet, heads. Then judge. ok=false for ANY of these:
- a person with more or fewer than two arms, two hands or two legs; a third hand anywhere (also one resting on something, or holding a spear); a hand clearly with
  more or fewer than five fingers; a melted, doubled or cross-eyed face;
- the wrong people: someone missing, an extra person, the same person twice, a child with a moustache, a man without the moustache of his reference, clothes of
  clearly other colours than the reference;
- Murugan not a child of about five with curly black hair, three horizontal white ash lines and a red dot; or his spear's blade not plain gold, or drawings on it
  (when he is asked for as a plain cowherd boy he has no jewels, no spear and no marks);
- something modern or foreign that was not asked for: electric light, switch, wire, sink, tap, iron stove, chimney, trousers, wrist watch, cross, church, dome, snow;
- readable or fake writing, a signature, a logo;
- things that cannot be: hanging from nothing, held by no hand, passing through something, a floating face or figure in the sky;
- a temple that is not South Indian where a South Indian one is meant; anything disrespectful, bloody, or a woman or god improperly dressed;
- the main action or object is not the one asked for.
Small differences of pose, plants, light, background, forehead marks, folds or how much of a person is seen are fine.
score 1-10 = how beautiful, clear and right it is. fault = what is wrong ("" if ok). fix = one sentence for the painter, in positive words only, that describes what must be
seen instead (never name the unwanted thing)."""
LOOK_SCHEMA = _obj(pictures=_list(_obj(label=_S, counts=_S, ok={"type": "boolean"}, score=_I, fault=_S, fix=_S)))


def _jpeg(p: Path, side: int) -> bytes:
    with Image.open(p) as im:
        im = im.convert("RGB")
        im.thumbnail((side, side))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=86)
    return b.getvalue()


def _murugan() -> Image.Image:
    ref = Image.open(ROOT / "daily_images" / "murugan10.png").convert("RGB")
    w, h = ref.size
    return ref.crop((int(w * .27), int(h * .32), int(w * .86), int(h * .73)))


HANDS_SYSTEM = """You find hands in paintings; some paintings have a mistake: a person with three hands. Never assume two. Search the picture region by region (face, chest,
lap, knees, pots, poles, the ground, edges, behind things) and list EVERY visible human hand separately, also half hidden ones: whose it is, what it touches, and its box
[ymin, xmin, ymax, xmax] in 0-1000. Then list every foot the same way."""
HANDS_SCHEMA = _obj(people=_I, hands=_list(_obj(whose=_S, touches=_S, box=_list(_I))), feet=_list(_obj(whose=_S, box=_list(_I))))


def extra_hand(p: Path) -> str:
    """Asked only to count, the models answer "two" without looking; made to point at each hand they find a third one."""
    jpeg, found = _jpeg(p, 1024), []
    while len(found) < 2 or (len(found) == 2 and bool(found[0]) != bool(found[1])):       # two answers, a third when they differ
        r = ask(HANDS_SYSTEM, "List every hand and foot.", HANDS_SCHEMA, [("1", jpeg)], LIGHT)
        two = 2 * max(1, r["people"])
        found.append("a person has a third hand (" + ", ".join(f"{h['whose']}: {h['touches']}" for h in r["hands"])[:120] + ")" if len(r["hands"]) > two
                     else "a person has a third foot" if len(r["feet"]) > two else "")
    bad = [f for f in found if f]
    return bad[0] if len(bad) >= 2 else ""


def _judge(s: dict, todo: list[tuple[str, str]], people: dict[str, Path]) -> dict[str, dict]:
    """todo: (label, what it should show)."""
    folder, out = M.WORK / s["id"] / "pics", {}
    for k in range(0, len(todo), 6):
        part = todo[k:k + 6]
        images = [(f"ref_{w}", _jpeg(p, 480)) for w, p in people.items()] + [(n, _jpeg(folder / f"{n}.png", 1344)) for n, _ in part]
        got = ask(LOOK_SYSTEM, "Judge these pictures: " + ", ".join(n for n, _ in part) + "\n\n" + "\n\n".join(f"{n}: {t}" for n, t in part), LOOK_SCHEMA, images, LIGHT)
        said = {r["label"].replace("Image", "").strip(" :"): r for r in got["pictures"]}
        out |= {n: said[n] for n, _ in part if n in said}          # no answer is not a yes
    with ThreadPoolExecutor(2) as pool:
        fine = [n for n, r in out.items() if r["ok"] and (folder / f"{n}.png").exists()]
        for n, why in zip(fine, pool.map(lambda n: extra_hand(folder / f"{n}.png"), fine)):
            if why:
                out[n] |= dict(ok=False, fault=why, fix="Exactly one left hand and one right hand for each person, both clearly joined to their arms.")
    return out


def _portraits(s: dict) -> dict[str, Image.Image]:
    from stories import cloud_paint as C

    folder = M.WORK / s["id"] / "pics"
    wanted = sorted({c for x in s["shots"] for c in x.get("cast", []) if c not in ("god", "kid")})
    for turn in range(3):
        todo = [w for w in wanted if not (folder / f"cast_{w}.png").exists()]
        if not todo:
            break
        # tried under another name first: a face that was not looked at is never used
        C.many([(f"try_{w}", s["cast"][w]["look"] + M.STYLE.format(figures=M.FIGURES), [], C.SHEET, 7 + 50 * turn) for w in todo], folder)
        seen = _judge(s, [(f"try_{w}", "one person alone, full length: " + s["cast"][w]["look"]) for w in todo if (folder / f"try_{w}.png").exists()], {})
        for w in todo:
            if seen.get(f"try_{w}", {}).get("ok"):
                (folder / f"try_{w}.png").replace(folder / f"cast_{w}.png")
    left = [w for w in wanted if not (folder / f"cast_{w}.png").exists()]
    if left:
        if not list(folder.glob("try_*.png")):
            raise Wait("the painter has no free allowance left today")
        raise BadPictures(f"no good portrait of {', '.join(left)}")
    return {w: Image.open(folder / f"cast_{w}.png").convert("RGB") for w in wanted}


def paint(s: dict) -> dict[str, int]:
    """Paints, looks, paints again. Writes pick.json; {shot: version}. Pictures that never came right are taken out of the script."""
    from stories import cloud_paint as C

    if not C.ready():
        raise Wait("the Cloudflare keys are not set")
    folder = M.WORK / s["id"] / "pics"
    folder.mkdir(parents=True, exist_ok=True)
    notes_file = folder / "seen.json"
    seen: dict[str, dict] = json.loads(notes_file.read_text(encoding="utf-8")) if notes_file.exists() else {}
    kid, people = _murugan(), _portraits(s)
    refs = {w: folder / f"cast_{w}.png" for w in people}
    kid.save(folder / "cast_god.png")
    good = lambda pic: {n: r for n, r in seen.items() if n[0] == pic and n[1:].isdigit() and r["ok"]}

    for turn in range(ROUNDS):
        missing = [x for x in s["shots"] if not good(x["pic"])]
        if not missing:
            break
        jobs, labels = [], []
        for x in missing:
            have = [p for p in folder.glob(f"{x['pic']}[0-9]*.png")]
            unseen = [p.stem for p in have if p.stem not in seen]              # painted before a run stopped
            fixes = [r["fix"] for n, r in seen.items() if n[0] == x["pic"] and n[1:].isdigit() and not r["ok"] and r["fix"]][-2:]
            prompt = M._prompt(s, x) + (" Important: " + " ".join(fixes) if fixes else "")
            images = [kid if c in ("god", "kid") else people[c] for c in x.get("cast", [])]
            first = max([int(p.stem[1:]) for p in have], default=0) + 1
            if not unseen:
                new = [f"{x['pic']}{first + i}" for i in range(EACH)]
                jobs += [(n, prompt, images, SIZE, 100 + 131 * (first + i)) for i, n in enumerate(new)]
                unseen = new
            labels += [(n, x["prompt"]) for n in unseen]
        t0 = time.time()
        painted = C.many(jobs, folder) if jobs else []
        labels = [(n, t) for n, t in labels if (folder / f"{n}.png").exists()]
        log.info("  %s: round %d, %d pictures painted in %.0f s, %d to look at", s["id"], turn + 1, len(painted), time.time() - t0, len(labels))
        if jobs and not painted:
            raise Wait("the painter has no free allowance left today")
        seen |= _judge(s, labels, refs | ({"god": folder / "cast_god.png"} if any(c in ("god", "kid") for x in missing for c in x.get("cast", [])) else {}))
        notes_file.write_text(json.dumps(seen, ensure_ascii=False, indent=1), encoding="utf-8")
        for x in missing:
            if not good(x["pic"]):
                log.info("  %s not right yet: %s", x["pic"], "; ".join(r["fault"] for n, r in seen.items() if n[0] == x["pic"] and n[1:].isdigit() and not r["ok"])[-200:])

    lost = [x["pic"] for x in s["shots"] if not good(x["pic"])]
    if len(lost) > 2 or len(s["shots"]) - len(lost) < 5 or s["shots"][-1]["pic"] in lost:
        raise BadPictures(f"pictures {', '.join(lost)} never came right")
    if lost:
        log.warning("  %s: left out picture %s", s["id"], ", ".join(lost))
        s["shots"] = [x for x in s["shots"] if x["pic"] not in lost]
        s["shots"][0]["at"] = [0, 0]
        (M.WORK / s["id"] / "script.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    pick = {x["pic"]: int(max(good(x["pic"]).items(), key=lambda r: r[1]["score"])[0][1:]) for x in s["shots"]}
    (M.WORK / s["id"] / "pick.json").write_text(json.dumps(pick), encoding="utf-8")
    return pick


FILM_SYSTEM = """You watch a finished Tamil devotional Short as the channel's owner would, before it goes out under their name. You get its frames in order (left to right, top to bottom, about
one every few seconds, captions included) and its whole script. Say ok=false only for something viewers would really notice: a person drawn with a wrong number of arms, hands
or legs; the same person clearly changing face or clothes between frames; a picture that contradicts the words being said; a caption that covers a face or runs out of the
picture; writing or modern things that do not belong; anything disrespectful to a god, saint or temple. faults: each with the frame number."""
FILM_SCHEMA = _obj(ok={"type": "boolean"}, faults=_list(_S))


def watch(s: dict, film: Path) -> list[str]:
    """The finished film's faults (none = it may go out)."""
    import subprocess

    dur = json.loads((M.WORK / s["id"] / "words.json").read_text(encoding="utf-8"))["dur"]
    sheet = film.with_name("frames.jpg")
    subprocess.run([str(M.FFMPEG), "-y", "-loglevel", "error", "-ss", "0.7", "-i", str(film), "-vf", f"fps=16/{dur:.2f},scale=384:-1,tile=8x2", "-frames:v", "1", "-q:v", "3", str(sheet)], check=True)
    words = "\n".join(f"{a:.0f}-{b:.0f} s {l['who']}: {l['text']}" for l, (a, b) in zip(s["lines"], json.loads((M.WORK / s["id"] / "words.json").read_text(encoding="utf-8"))["spans"]))
    r = ask(FILM_SYSTEM, f"{dur:.0f} seconds, 16 frames.\nTitle: {s['title']}\n{words}\nPictures were meant to show:\n" + "\n".join(x.get("prompt", "") for x in s["shots"]),
            FILM_SCHEMA, [("frames", sheet.read_bytes())], MODELS + LIGHT)
    return [] if r["ok"] else (r["faults"] or ["it was not approved"])
