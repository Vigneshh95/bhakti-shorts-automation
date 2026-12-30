"""Makes kits, on the laptop:  python -m autopilot.variety.make <step> <id> [<id> ...]

  voice   speaks the script (Gemini's free speech, kept once made), hears it back, edits and mixes
  paint   paints two versions of every shot of all the named scripts in ONE Kaggle run
  repaint a few shots again, kept beside the first versions:  repaint 03_idumban:b,d
  sheet   contact sheets of the painted versions, to choose by eye
  kit     puts the chosen versions, sound and words into murugan_kits/<id>/
  film    renders the kit to .cache/variety/<id>/film.mp4 and checks size, loudness and captions

Working files stay in .cache/variety/<id>/; choices are in pick.json there: {"a": 2} = version 2."""
from __future__ import annotations

import base64
import io
import json
import re
import subprocess
import sys
import time
import tomllib
import zipfile
from pathlib import Path

import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw

from shorts.config import ROOT
from shorts.log import log, setup_logging

HERE = Path(__file__).parent
WORK = ROOT / ".cache" / "variety"
KITS = ROOT / "murugan_kits"
MUSIC = ROOT / ".cache" / "assets_repo" / "epic_music"
FFMPEG = ROOT / "tools" / "ffmpeg" / "bin" / "ffmpeg.exe"
SR, TEMPO, PAUSE = 48000, 1.05, 0.28
KERNEL = "murugan-variety-pictures"
LIVE_JOBS = ("murugan-talking", "periyava-talking", "periyava-voice")   # the daily Shorts' own Kaggle jobs go first

STYLE = (" Rich detailed South Indian devotional painting, soft painterly finish, natural light, vivid colours, tall vertical picture, old Tamil "
         "country. {figures} The lower quarter of the picture is calm. No text, no letters, no symbols in the sky, no electric lights, no modern things.")
FIGURES = ("The main figure's face is in the upper half. Correct anatomy: every person has exactly two arms, two hands, two legs and five "
           "fingers on each hand.")
NOBODY = "A landscape without any main figure: no portrait, no face, no head and no god anywhere in the picture or in the sky."
# everyday problems happen now: their phones, autos and offices must not be forbidden
TODAY = (" Rich detailed South Indian painting, soft painterly finish, natural light, vivid colours, tall vertical picture, everyday life in India "
         "today, simple and true. {figures} The lower quarter of the picture is calm. No text, no letters, no numbers, no logos, no symbols in the sky, only the things "
         "that are described.")
EMPTY = "There is no human being, no human face and no god anywhere in the picture or in the sky."
PART = "Only this detail: no face and no god anywhere in the picture or in the sky."
GOD = ("the child god Murugan from image {n} (same face, same curly black hair, about five years old, orange and gold clothes, gold necklaces and "
       "armlets, three white sacred ash lines and a small red dot on his forehead, no crown)")
BOY = ("the little boy from image {n} (same face, same curly black hair), about five years old, dressed as a poor cowherd: only a plain short "
       "cream cotton dhoti, bare chest, bare feet, no crown, no jewellery, no spear")
VEL = " His vel is one tall golden spear whose plain leaf-shaped blade is entirely smooth gold, with nothing painted on it."


def spec(name: str) -> dict:
    by_hand = HERE / "scripts" / f"{name}.toml"
    s = tomllib.loads(by_hand.read_text(encoding="utf-8")) if by_hand.exists() else json.loads((WORK / name / "script.json").read_text(encoding="utf-8"))
    s["id"] = name
    (WORK / name).mkdir(parents=True, exist_ok=True)
    return s


# ---------------------------------------------------------------- sound

class BadTake(RuntimeError):
    """The voice did not say what is written, twice."""


def _speak(s: dict, strict: bool = False) -> list[dict]:
    """One request per chunk; the clips with word timings. strict: a clip heard wrongly is spoken once more, then BadTake."""
    from shorts.cache import Cache
    from stories import audit, voice, writer

    settings = writer.load_settings()
    settings["acting"]["keys"] = ["GEMINI_API_KEY"]        # the stories keep their own key's speech for their film
    actor = voice.Actor(settings, Cache(WORK / "cache"), FFMPEG)
    names = {k: c["name"] for k, c in s["cast"].items()}
    clips = []
    # one clip a request: heard together, clips got mixed up
    ears = {"models": {"gemini_text": "gemini-3.5-flash-lite", "gemini_text_fallback": ["gemini-3.1-flash-lite", "gemini-3.5-flash"]}}
    for chunk in sorted({l.get("chunk", 0) for l in s["lines"]}):
        for take in range(2):
            lines = [dict(speaker=l["who"], text=l["text"], tone=l["tone"] + " " * take) for l in s["lines"] if l.get("chunk", 0) == chunk]
            a = actor.speak_scene(lines, names, s["cast"])
            r = audit.listen([(a.wav_path, a.text)], ears)[0]
            wrong = "nobody could listen to it" if r["heard"] is None else audit.wrong_words(a.text, r["heard"], []) or ("more was said than written" if r["extra"] else "")
            log.info("  %s heard: %s%s", s["id"], r["heard"], f"   !! {wrong}" if wrong else "")
            if strict and r["heard"] is None:
                raise voice.VoiceLimit("nobody could listen to the take now")          # not its fault: the next run listens
            if not (wrong and strict):
                break
        if wrong and strict:
            raise BadTake(f"{wrong}: {a.text[:60]}")
        clips.append(dict(wav=str(a.wav_path), dur=a.duration, words=[(w.text, w.start, w.end) for w in a.words], text=a.text))
    return clips


def _pcm(source, af: str | None = None) -> np.ndarray:
    """A file or samples, as mono 48 kHz, optionally through an ffmpeg filter."""
    raw = isinstance(source, np.ndarray)
    cmd = [str(FFMPEG), "-loglevel", "error", *(["-f", "f32le", "-ar", str(SR), "-ac", "1"] if raw else []), "-i", "-" if raw else str(source)]
    p = subprocess.run([*cmd, *(["-af", af] if af else []), "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                       input=source.astype("<f4").tobytes() if raw else None, capture_output=True, check=True)
    return np.frombuffer(p.stdout, "<f4").copy()


def sound(s: dict, strict: bool = False) -> float:
    """Dead air out, each speaker equally loud and at their own pitch, the script's own pauses, music
    and place under it. Writes voice.wav, mix.wav and words.json."""
    folder, clips = WORK / s["id"], _speak(s, strict)
    lead, tail = float(s.get("lead", .12)), 1.0
    voice, t, words, spans = [np.zeros(int(lead * SR), "f4")], lead, [], []
    pos = {}
    for li, line in enumerate(s["lines"]):
        clip = clips[sorted({l.get("chunk", 0) for l in s["lines"]}).index(line.get("chunk", 0))]
        i = pos.get(clip["wav"], 0)
        n = len(line["text"].split())
        ws, before = clip["words"][i:i + n], clip["words"][i - 1][2] if i else 0
        after = clip["words"][i + n][1] if i + n < len(clip["words"]) else clip["dur"]
        pos[clip["wav"]] = i + n
        x = clip.setdefault("pcm", _pcm(clip["wav"]))
        a = max(ws[0][1] - .07, (before + ws[0][1]) / 2 if before else 0)
        b = min(ws[-1][2] + .2, (after + ws[-1][2]) / 2 if after - ws[-1][2] > .1 else ws[-1][2] + .05)
        cuts, start = [], a
        for (_, _, e0), (_, s1, _) in zip(ws, ws[1:]):
            if s1 - e0 > PAUSE:
                cuts.append((start, e0 + PAUSE / 2))
                start = s1 - PAUSE / 2
        cuts.append((start, b))
        parts, times, base = [], [], 0.0
        for c0, c1 in cuts:
            y = x[int(c0 * SR):int(c1 * SR)].copy()
            k = int(.012 * SR)
            y[:k] *= np.linspace(0, 1, k)
            y[-k:] *= np.linspace(1, 0, k)
            parts.append(y)
            times += [(w, base + max(0, w0 - c0), base + w1 - c0) for w, w0, w1 in ws if c0 <= w0 + 1e-6 < c1 or (w0 < c0 <= w1 and not times)]
            base += len(y) / SR
        semis = float(s["cast"][line["who"]].get("pitch", 0))
        y = _pcm(np.concatenate(parts), f"rubberband=pitch={2 ** (semis / 12):.5f}:tempo={TEMPO}:"
                                        f"formant={'shifted' if semis > 0 else 'preserved'}:pitchq=quality,highpass=f=70")
        y *= .12 / np.sqrt(np.mean(y[np.abs(y) > .01] ** 2))
        words += [dict(text=w, start=t + w0 / TEMPO, end=t + w1 / TEMPO, line=li) for w, w0, w1 in times]
        spans.append((t, t + len(y) / SR))
        gap = float(line.get("gap", .22))
        voice += [y, np.zeros(int(gap * SR), "f4")]
        t += len(y) / SR + gap
    voice = np.concatenate([*voice, np.zeros(int(tail * SR), "f4")])
    dur = len(voice) / SR
    sf.write(folder / "voice.wav", voice, SR)
    (folder / "words.json").write_text(json.dumps(dict(words=words, spans=spans, dur=dur), ensure_ascii=False), encoding="utf-8")

    bed = np.zeros((len(voice), 2), "f4")
    starts = [0.0] + [max(0.0, spans[li][0] - .3) for _, li in s["music"][1:]] + [dur]
    for (track, _), a, b in zip(s["music"], starts, starts[1:]):
        m, sr = sf.read(MUSIC / f"{track}.ogg", dtype="float32", always_2d=True)
        if sr != SR:
            m = np.stack([_resample(m[:, c], sr) for c in range(m.shape[1])], 1)
        m = np.repeat(m, 2, 1) if m.shape[1] == 1 else m[:, :2]
        n = min(len(bed) - int(a * SR), int((b - a + (.8 if b < dur else 0)) * SR))
        m = np.tile(m, (n // len(m) + 1, 1))[:n].copy()
        m *= .055 / (np.sqrt(np.mean(m ** 2)) + 1e-9)
        m *= _fades(n, .5 if a else .05, 1.0 if b < dur else 1.6)[:, None]
        bed[int(a * SR):int(a * SR) + n] += m
    for li in s.get("quiet", []):                          # silence is part of the joke
        a, b = spans[li][0] - .15, spans[li][1] + float(s["lines"][li].get("gap", .22)) - .1
        hush = np.ones(len(bed), "f4")
        hush[int(a * SR):int(b * SR)] = 0
        k = int(.12 * SR)
        bed *= np.convolve(np.pad(hush, (k, k), mode="edge"), np.ones(2 * k + 1) / (2 * k + 1), "valid")[:len(bed), None].astype("f4")
    if s.get("ambience"):
        from stories import soundtrack

        amb = np.asarray(soundtrack.ambience(s["ambience"], dur, 7), "f4")[:len(bed)]
        bed[:len(amb)] += amb * (.02 / (np.sqrt(np.mean(amb ** 2)) + 1e-9)) * _fades(len(amb), .4, 1.2)[:, None]
    sf.write(folder / "bed.wav", bed, SR)
    subprocess.run([str(FFMPEG), "-y", "-loglevel", "error", "-i", str(folder / "voice.wav"), "-i", str(folder / "bed.wav"), "-filter_complex",
                    "[0:a]asplit=2[v][k];[1:a][k]sidechaincompress=threshold=0.03:ratio=3:attack=20:release=400[d];"
                    "[v][d]amix=inputs=2:duration=first:normalize=0,aformat=channel_layouts=stereo[out]",
                    "-map", "[out]", "-c:a", "pcm_f32le", str(folder / "mix.wav")], check=True)
    log.info("✅ %s: %.1f s of sound", s["id"], dur)
    return dur


def _resample(x: np.ndarray, sr: int) -> np.ndarray:
    p = subprocess.run([str(FFMPEG), "-loglevel", "error", "-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", "-", "-f", "f32le", "-ar", str(SR), "-"],
                       input=x.astype("<f4").tobytes(), capture_output=True, check=True)
    return np.frombuffer(p.stdout, "<f4").copy()


def _fades(n: int, up: float, down: float) -> np.ndarray:
    e = np.ones(n, "f4")
    u, d = min(n, int(up * SR)), min(n, int(down * SR))
    e[:u] *= np.linspace(0, 1, u)
    e[n - d:] *= np.linspace(1, 0, d)
    return e


# ---------------------------------------------------------------- pictures

def style(s: dict, figures: str = FIGURES) -> str:
    return (TODAY if s.get("kind") == "problem" else STYLE).format(figures=figures)


def _prompt(s: dict, shot: dict) -> str:
    text, uses = shot["prompt"].replace("rain tree", "shade tree"), shot.get("cast", [])       # the painter paints rain around a "rain tree"
    for n, who in enumerate(uses, 1):
        if who in ("god", "kid"):
            text = text.replace("{god}", GOD.format(n=n)).replace("{boy}", BOY.format(n=n))
        else:
            look = s["cast"][who]["look"].split(":", 1)[1].split(". Plain pale")[0].strip()
            text = text.replace("{" + who + "}", f"the person from image {n} ({look})")
    if "vel" in text:
        text += VEL if "god" in uses else ""
    if re.search(r"\{\w+\}", text):
        raise ValueError(f"{s['id']} shot {shot['pic']}: someone in the prompt is not in its cast")
    # asked for a face, the painter puts one into the sky of an empty landscape
    return text + style(s, FIGURES if shot.get("cast") else NOBODY if s.get("kind") != "problem" else EMPTY if "no people" in text.lower() else PART)


def _b64(im: Image.Image, side: int = 704) -> str:
    im = im.copy()
    im.thumbnail((side, side))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=90)
    return base64.b64encode(b.getvalue()).decode()


def paint(specs: list[dict], only: dict[str, set[str]] | None = None, seed: int = 40) -> None:
    from shorts.stages import kaggle_talk as K

    ref = Image.open(ROOT / "daily_images" / "murugan10.png").convert("RGB")
    w, h = ref.size
    kid = ref.crop((int(w * .27), int(h * .32), int(w * .86), int(h * .73)))
    sheets, scenes, portraits = [], [], {"kid": _b64(kid)}
    for s in specs:
        shots = [x for x in s["shots"] if not x.get("again") and (not only or x["pic"] in only.get(s["id"], ()))]
        for who in sorted({c for x in shots for c in x.get("cast", []) if c not in ("god", "kid")}):
            done = WORK / s["id"] / "pics" / f"cast_{who}.png"
            if done.exists():                              # the same person as in the shots already painted
                portraits[f"{s['id']}-{who}"] = _b64(Image.open(done).convert("RGB"))
            else:
                sheets.append(dict(id=f"{s['id']}-{who}", prompt=s["cast"][who]["look"] + style(s)))
        scenes += [dict(name=f"{s['id']}-{x['pic']}", prompt=_prompt(s, x), seed=seed,
                        cast=["kid" if c in ("god", "kid") else f"{s['id']}-{c}" for c in x.get("cast", [])],
                        people=bool(re.search(r"workers|pilgrims", x["prompt"]))) for x in shots]
    jobs = dict(sheets=sheets, portraits=portraits, scenes=scenes, size=(768, 1344), variants=2)
    code = (ROOT / "shorts" / "vendor" / "kaggle_cast_pictures.py").read_text(encoding="utf-8").replace("JOBS = {}", "JOBS = " + repr(jobs), 1)
    user, fails, end = K.username(), [], time.time() + 6 * 3600
    while busy := [j for j in LIVE_JOBS if not any(x in K.status(f"{user}/{j}", fails).lower() for x in ("complete", "error", "cancel"))]:
        log.info("  a daily Short is on Kaggle first (%s)", ", ".join(busy))
        if time.time() > end:
            raise RuntimeError("the daily Shorts' Kaggle jobs are still busy after 6 hours")
        time.sleep(180)
    log.info("  painting %d shots, two versions each", len(scenes))
    out = K.run_kernel(KERNEL, code, WORK / "kaggle", 300, doing="painting")
    with zipfile.ZipFile(out / "pictures.zip") as z:
        for n in z.namelist():
            stem = Path(n).name.replace("cast_", "", 1)
            if ".raw." in stem or "-" not in stem:
                continue
            sid, rest = stem.split("-", 1)
            shot, _, ver = rest[:-4].partition("~")
            name = f"cast_{shot}.png" if n.startswith("cast_") else f"{shot}{int(ver or 1) + _shift(sid, shot, only)}.png"
            (WORK / sid / "pics").mkdir(parents=True, exist_ok=True)
            (WORK / sid / "pics" / name).write_bytes(z.read(n))
    log.info("✅ painted")


def _shift(sid: str, shot: str, only) -> int:
    """A repaint is kept beside the first versions (a3, a4 ...)."""
    if not only:
        return 0
    if (sid, shot) not in _SHIFTS:
        _SHIFTS[sid, shot] = len(list((WORK / sid / "pics").glob(f"{shot}[0-9]*.png")))
    return _SHIFTS[sid, shot]


_SHIFTS: dict = {}


def sheet(s: dict) -> list[Path]:
    folder, out = WORK / s["id"], []
    files = sorted((folder / "pics").glob("[a-z][0-9]*.png"))
    for k in range(0, len(files), 6):
        page = Image.new("RGB", (6 * 400, 716))
        for i, f in enumerate(files[k:k + 6]):
            page.paste(Image.open(f).convert("RGB").resize((396, 693)), (400 * i, 22))
            ImageDraw.Draw(page).text((400 * i + 5, 5), f.stem, fill="white")
        page.save(p := folder / f"sheet{k // 6}.jpg", quality=88)
        out.append(p)
    log.info("  %s", ", ".join(str(p) for p in out))
    return out


# ---------------------------------------------------------------- kit

def kit(s: dict) -> Path:
    """Everything the daily run needs, small enough for the private files (about 3 MB)."""
    work, out = WORK / s["id"], KITS / s["id"]
    pick = json.loads((work / "pick.json").read_text()) if (work / "pick.json").exists() else {}
    timing = json.loads((work / "words.json").read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=True)
    shots = []
    for x in s["shots"]:
        line, word = x["at"] if isinstance(x["at"], list) else (x["at"], 0)
        ws = [w for w in timing["words"] if w["line"] == line]
        at = 0.0 if line < 0 or not shots else (ws[word]["start"] - .12 if word < len(ws) else timing["spans"][line][1]) + float(x.get("after", 0))
        Image.open(work / "pics" / f"{x['pic']}{pick.get(x['pic'], 1)}.png").convert("RGB").save(out / f"{x['pic']}.jpg", quality=92)
        shots.append([f"{x['pic']}.jpg", round(max(0.0, at), 2)])
    subprocess.run([str(FFMPEG), "-y", "-loglevel", "error", "-i", str(work / "mix.wav"), "-c:a", "aac", "-b:a", "224k", str(out / "sound.m4a")], check=True)
    info = {k: s[k] for k in ("id", "kind", "title", "description", "note", "hashtags", "tags", "source") if k in s}
    info.update(hook=s.get("hook", ""), tag=s.get("tag", ""), shots=shots, **timing, lines=[l["text"] for l in s["lines"]])
    if s.get("tag"):
        info["tag_span"] = timing["spans"][s.get("tag_line", 1)]
    (out / "kit.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    log.info("✅ kit %s: %.1f MB, %d pictures", s["id"], sum(f.stat().st_size for f in out.iterdir()) / 2**20, len(shots))
    return out


def main(argv: list[str]) -> None:
    setup_logging(False)
    step = argv[0] if argv else ""
    specs = [spec(n) for n in argv[1:]] if step != "film" else []
    if step == "voice":
        [sound(s) for s in specs]
    elif step == "paint":
        paint(specs)
    elif step == "sheet":
        [sheet(s) for s in specs]
    elif step == "kit":
        [kit(s) for s in specs]
    elif step == "film":
        from autopilot.variety import film

        for name in argv[1:]:
            film.render(KITS / name, WORK / name / "film.mp4", WORK / name / "render")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    if sys.argv[1:2] == ["repaint"]:
        setup_logging(False)
        want = {a.split(":")[0]: set(a.split(":")[1].split(",")) for a in sys.argv[2:]}
        paint([spec(n) for n in want], want, seed=int(time.time()) % 9000)
    else:
        main(sys.argv[1:])
