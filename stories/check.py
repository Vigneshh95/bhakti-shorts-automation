"""The report card of a finished epic: every step is checked on its own, because a film can look fine while one step
behind it went wrong. `python -m stories check --folder <folder>` prints one line per step and saves
check.json; a story with a failed step is never uploaded.

stamp() is the fingerprint of what the owner watched: an approval counts only for exactly that video, thumbnail and text."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path


def stamp(folder: Path) -> dict[str, str]:
    """One fingerprint per part that goes to YouTube. A part that is not on this machine is left out."""
    out = {}
    for name in ("video.mp4", "thumbnail.jpg", "script.json", "made.json"):
        path = folder / name
        if not path.exists():
            continue
        h = hashlib.sha256()
        if path.suffix == ".json":      # by content: git may change the line ends on its way to the other machine
            h.update(json.dumps(json.loads(path.read_text(encoding="utf-8")), sort_keys=True).encode())
        else:
            with path.open("rb") as f:
                while block := f.read(1 << 20):
                    h.update(block)
        out[name] = h.hexdigest()[:16]
    return out


def changed_since_approval(folder: Path) -> list[str]:
    """The parts that are not what was approved. (Approvals from before Dec 2026 carry no fingerprint.)"""
    try:
        approved = json.loads((folder / "approved.json").read_text(encoding="utf-8")).get("stamp") or {}
    except (OSError, ValueError):
        return []
    now = stamp(folder)
    return [name for name, value in approved.items() if name in now and now[name] != value]


def _story(script: dict) -> str:
    from stories import epics as E

    entry = next((s for s in E.STORIES if s[0] == script.get("story_id")), None)
    if not entry:
        return f"{script.get('story_id')!r} is not in the list of stories"
    text = E.source_text(entry)
    if entry[6].lower() not in text.lower():
        return f"the chapters do not mention {entry[6]}"
    bad = [str(t.get("name")) for t in script.get("thumb_pictures", []) if t.get("book_moment") and not E.in_book(t["book_moment"], text)]
    return f"thumbnail moments that are not in the chapters: {', '.join(bad)}" if bad else ""


def _people(script: dict) -> str:
    from stories import epics as E

    off = [t["name"] for t in script["tale_cast"] if t.get("canon") in E.CANON and t["look"] != E.CANON[t["canon"]][2]]
    return f"does not look as in characters.md: {', '.join(off)}" if off else ""


def _words(script: dict) -> str:
    from stories import epics as E
    from stories import script as S

    names = ("வியாச", "மகாபாரத") if script["epic"] == "mahabharata" else ("வால்மீகி", "ராமாயண")
    said = [" ".join(x["text"] for x in sc["lines"]) for sc in script["scenes"]]
    if not all(w in said[0] for w in names):
        return "scene 1 does not say which epic this is"
    entry = next((s for s in E.STORIES if s[0] == script.get("story_id")), None)
    spoken = E.citation(entry)[0] if entry else script["source_line_ta"]       # as it must be said today, not as once stored
    if S._plain(spoken)[:-2] not in S._plain(" ".join(said[-4:])):
        return "the book and chapter are not said near the end"
    bad = [str(i) for i, t in enumerate(said, 1) if re.search(r"[A-Za-z]", t)]
    return f"English letters in scenes {', '.join(bad)}" if bad else ""


def _pictures(script: dict, folder: Path) -> str:
    from stories import make

    names = [v["name"] for v in make.views(script)]
    lost = [n for n in names if not (folder / "pictures" / f"{n}.png").exists()]
    flat = [n for n in names if n not in lost and not (folder / "pictures" / f"{n}.depth.png").exists()]
    empty = script.get("empty_places", [])
    return "; ".join(x for x in (f"missing: {', '.join(lost)}" if lost else "",
                                 f"only an empty place is seen in {len(empty)} pictures: {', '.join(empty)}" if len(empty) > 4 else "",
                                 f"without a depth map (the camera cannot move): {', '.join(flat)}" if flat else "") if x)


def _older(script: dict, folder: Path) -> str:
    """A picture painted after the film was put together is not in it."""
    from stories import make

    film = (folder / "video.mp4").stat().st_mtime
    new = [v["name"] for v in make.views(script) if (p := folder / "pictures" / f"{v['name']}.png").exists() and p.stat().st_mtime > film + 60]
    return f"newer than the film, build it again: {', '.join(new)}" if new else ""


def read_sound(text: str) -> dict:
    """What ffmpeg's loudness, silence and stream report says."""
    first = lambda pattern: (m[-1] if (m := re.findall(pattern, text)) else None)
    clock = re.search(r"Duration: (\d+):(\d+):([\d.]+)", text)
    size = re.search(r"Video: .*?\b(\d{3,4})x(\d{3,4})\b", text)
    return {"seconds": int(clock[1]) * 3600 + int(clock[2]) * 60 + float(clock[3]) if clock else 0,
            "size": (int(size[1]), int(size[2])) if size else None,
            "lufs": float(x) if (x := first(r"I:\s+(-?[\d.]+) LUFS")) else None,
            "silent": [float(s) for s in re.findall(r"silence_start: ([\d.]+)", text)]}


def _film(sound: dict) -> str:
    out = []
    if not 7 * 60 <= sound["seconds"] <= 12 * 60:
        out.append(f"{sound['seconds'] / 60:.1f} minutes long (wanted: 8 to 10)")
    if sound["size"] != (1920, 1080):
        out.append(f"picture size {sound['size']}, wanted 1920x1080")
    return "; ".join(out)


def _sound(sound: dict) -> str:
    out = []
    if sound["lufs"] is None or abs(sound["lufs"] + 14) > 1:
        out.append(f"loudness {sound['lufs']} LUFS, wanted -14")
    gaps = [s for s in sound["silent"] if s < sound["seconds"] - 5]
    if gaps:
        out.append("silent for more than 2 s at " + ", ".join(f"{int(s) // 60}:{int(s) % 60:02d}" for s in gaps[:6]))
    return "; ".join(out)


def _thumbnail(folder: Path) -> str:
    from PIL import Image

    path = folder / "thumbnail.jpg"
    if not path.exists():
        return "missing"
    size = Image.open(path).size
    if size[0] < 1280 or abs(size[0] / size[1] - 16 / 9) > .01:
        return f"size {size}, wanted at least 1280x720"
    return "larger than YouTube's 2 MB" if path.stat().st_size > 2_000_000 else ""


def _worth(script: dict, folder: Path) -> str:
    """The strict viewer's verdict on title and thumbnail. An untrue one never goes out; a weak one is made again twice,
    then a fair one is enough, so that the Friday is kept."""
    review = (script.get("thumbnail") or {}).get("review")
    if (folder / "published.json").exists() or not script.get("offers"):
        return ""
    if not review:
        return "nobody judged it"
    if not review["true"]:
        return "it promises something the film does not show"
    try:
        tries = len(json.loads((folder / "card_tries.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        tries = 0
    least = 6 if tries < 2 else 4
    return f"only {review['points']:.1f} of 10 points ({'; '.join(review['faults'])[:200]})" if review["points"] < least else ""


def short(folder: Path, ffmpeg: str | Path) -> str:
    """What is wrong with a finished Short ("" = nothing): it goes public by itself too."""
    script = json.loads((folder / "script.json").read_text(encoding="utf-8"))
    sound = _listen(folder / "video.mp4", ffmpeg)
    out = [_sound(sound)]
    if not 18 <= sound["seconds"] <= 75:
        out.append(f"{sound['seconds']:.0f} seconds long")
    if sound["size"] != (1080, 1920):
        out.append(f"picture size {sound['size']}, wanted 1080x1920")
    if len(script.get("empty_places", [])) > 1:
        out.append(f"{len(script['empty_places'])} pictures show only an empty place")
    return "; ".join(x for x in out if x)


def _title(script: dict) -> str:
    title = script.get("youtube_title", "")
    return "missing" if not title else f"{len(title)} letters, YouTube allows 100: it would be cut" if len(title) > 100 else ""


def _listen(film: Path, ffmpeg: str | Path) -> dict:
    got = subprocess.run([str(ffmpeg), "-hide_banner", "-nostdin", "-i", str(film), "-vn", "-af", "ebur128,silencedetect=n=-45dB:d=2",
                          "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if got.returncode:
        raise RuntimeError("the film cannot be read")
    return read_sound(got.stderr)


def report(folder: Path, ffmpeg: str | Path) -> list[dict]:
    """[{step, ok, why}] for every step, also saved as <folder>/check.json. One broken step never hides the others."""
    script = json.loads((folder / "script.json").read_text(encoding="utf-8"))
    sound: dict = {}

    def listen() -> dict:
        if not sound:
            sound.update(_listen(folder / "video.mp4", ffmpeg))
        return sound

    steps = [("story", lambda: _story(script)), ("people", lambda: _people(script)), ("words", lambda: _words(script)),
             ("pictures", lambda: _pictures(script, folder)), ("film has the newest pictures", lambda: _older(script, folder)),
             ("film", lambda: _film(listen())), ("sound", lambda: _sound(listen())),
             ("thumbnail", lambda: _thumbnail(folder) or _worth(script, folder)), ("title", lambda: _title(script))]
    rows = []
    for step, look in steps:
        try:
            why = look()
        except Exception as e:  # noqa: BLE001 -- a check that cannot run is a failed check, with its reason
            why = f"could not be checked ({type(e).__name__}: {str(e)[:120]})"
        rows.append({"step": step, "ok": not why, "why": why})
    (folder / "check.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return rows


def failures(rows: list[dict]) -> str:
    return "; ".join(f"{r['step']}: {r['why']}" for r in rows if not r["ok"])
