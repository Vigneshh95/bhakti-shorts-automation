"""Teaser Shorts for the epics series: two or three moments of the week's story (chosen by the writer:
script.json "teasers"), cut from the finished video into a vertical 1080x1920 Short, ending on an
unanswered question, released at 07:00 India time on the days after the full story goes public
(so the link in the description already works), far from the daily 18:30 Short.

The picture: the story's 16:9 video (with its captions) in the middle, the same video blurred and
filling the frame behind it, the teaser's hook line above, "full story" below."""
from __future__ import annotations

import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from shorts.config import ROOT
from shorts.log import log

IST = timezone(timedelta(hours=5, minutes=30))
MAX_SECONDS = 58
TIME = "07:00"
DAYS_AFTER = [1, 3, 5]        # Friday's story -> Saturday, Monday, Wednesday mornings
PER_RUN = 1                   # one upload a run: YouTube's daily upload allowance is shared with the daily Short


def clip(folder: Path, n: int, teaser: dict, ffmpeg: Path) -> Path:
    """<folder>/teaser_<n>.mp4 from video.mp4 and timeline.json."""
    out = folder / f"teaser_{n}.mp4"
    if out.exists():
        return out
    starts = json.loads((folder / "timeline.json").read_text(encoding="utf-8"))["scene_starts"]
    a = max(0.0, starts[teaser["first_scene"] - 1] - 0.1)
    b = min(starts[teaser["last_scene"]], a + MAX_SECONDS)
    ass = folder / f"teaser_{n}.ass"
    hook = teaser["hook_ta"].replace("\n", " ")
    ass.write_text(f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Hook,Mukta Malar ExtraBold,92,&H0000E6FF,&H0000E6FF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,7,4,8,60,60,330,1
Style: Foot,Mukta Malar ExtraBold,62,&H00FFFFFF,&H00FFFFFF,&H001010B0,&H64000000,-1,0,0,0,100,100,0,0,3,8,0,2,60,60,300,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:01:00.00,Hook,,0,0,0,,{hook}
Dialogue: 0,0:00:00.00,0:01:00.00,Foot,,0,0,0,,முழுக் கதை: BrahmaNadagam
""", encoding="utf-8")
    rel = lambda p: Path(p).resolve().relative_to(ROOT).as_posix()   # noqa: E731 -- libass paths: no drive colon
    fonts = (ROOT / "assets" / "fonts").relative_to(ROOT).as_posix()
    graph = ("[0:v]split[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=28:2,"
             "eq=brightness=-0.12[bg];[b]scale=1080:-2[fg];[bg][fg]overlay=0:(H-h)/2,"
             f"ass={rel(ass)}:fontsdir={fonts}[v];[0:a]afade=t=out:st={max(0.0, b - a - 0.6):.2f}:d=0.6[au]")
    subprocess.run([str(ffmpeg), "-y", "-loglevel", "error", "-ss", f"{a:.2f}", "-to", f"{b:.2f}", "-i", rel(folder / "video.mp4"),
                    "-filter_complex", graph, "-map", "[v]", "-map", "[au]", "-c:v", "libx264", "-preset", "medium",
                    "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-r", "30", rel(out)],
                   check=True, cwd=ROOT)
    return out


def slots(story_slot: str) -> list[datetime]:
    day = datetime.fromisoformat(story_slot).astimezone(IST).date()
    h, m = (int(x) for x in TIME.split(":"))
    return [datetime(d.year, d.month, d.day, h, m, tzinfo=IST) for d in (day + timedelta(days=k) for k in DAYS_AFTER)]


def publish(folder: Path, settings: dict, interactive: bool = False) -> list[dict]:
    """Makes and uploads this story's teasers not uploaded yet (folder/teasers.json keeps what is up:
    a teaser is never uploaded twice). Needs the full story uploaded first (published.json)."""
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    from autopilot import youtube as Y
    from shorts.config import load_config
    from stories import publish as P

    script = json.loads((folder / "script.json").read_text(encoding="utf-8"))
    story = json.loads((folder / "published.json").read_text(encoding="utf-8"))
    record_path = folder / "teasers.json"
    done = json.loads(record_path.read_text(encoding="utf-8")) if record_path.exists() else []
    todo = [(n, t) for n, t in enumerate(script.get("teasers", [])[:len(DAYS_AFTER)], 1) if n not in {d["n"] for d in done}]
    if not todo or not (folder / "timeline.json").exists() or not (folder / "video.mp4").exists():
        (folder / "teasers_done").write_text("", encoding="utf-8")   # nothing more to cut: the video may go
        return done
    todo = todo[:PER_RUN]
    ffmpeg = load_config()["paths"]["ffmpeg"]
    cfg = settings["youtube"]["epics"]
    yt = build("youtube", "v3", credentials=Y._credentials(P.channel("epics", cfg), interactive), cache_discovery=False)
    times = slots(story["slot"])
    for n, t in todo:
        path = clip(folder, n, t, ffmpeg)
        when = times[n - 1]
        if when - datetime.now(IST) < timedelta(hours=1):
            when = datetime.now(IST).replace(hour=7, minute=0, second=0, microsecond=0) + timedelta(days=1)
        title = t["title"] if "#Shorts" in t["title"] else f"{t['title'][:85]} #Shorts"
        desc = "\n".join([f"{t['hook_ta']}… முழுக் கதை: https://youtu.be/{story['video_id']}", "",
                          f"மூலம்: {script['source_name_ta']} — {script['source_meaning_ta']}", "",
                          "The pictures and voices were made with AI.", "",
                          " ".join(dict.fromkeys([*script.get("hashtags", []), "#Shorts"]))])
        body = {"snippet": {"title": title[:100], "description": desc[:4900], "tags": script.get("tags", [])[:20],
                            "categoryId": "22", "defaultLanguage": "ta", "defaultAudioLanguage": "ta"},
                "status": {"privacyStatus": "private", "publishAt": when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                           "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}}
        response = yt.videos().insert(part="snippet,status", body=body,
                                      media_body=MediaFileUpload(str(path), resumable=True)).execute()
        done.append({"n": n, "video_id": response["id"], "slot": when.isoformat(), "title": title})
        record_path.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
        log.info("  teaser %d uploaded https://youtu.be/%s -- public %s", n, response["id"], when.strftime("%a %d %b %H:%M IST"))
    return done
