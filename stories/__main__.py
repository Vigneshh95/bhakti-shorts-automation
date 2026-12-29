"""The story pipeline: one command that takes a series from "nothing" to "scheduled on YouTube".

  python -m stories run --series adults       continue the story in progress, or start the next one
  python -m stories run --series kids --no-upload
  python -m stories approve --series adults   you watched the finished story and are happy: upload it
  python -m stories status                    what is made, scheduled and waiting
  python -m stories signin --series kids      sign in to that series' YouTube channel (opens the browser)

A story is made in steps that can each stop and be picked up on the next run (the free speech
models allow a limited number of lines a day; pictures take over an hour on Kaggle):
  write the script -> paint and check the pictures -> act the voices -> render -> thumbnail
  -> YOU WATCH IT AND APPROVE ([pipeline] review_first) -> upload into the next release slot
`run` does as many steps as it can today. It starts a NEW story only when the series has fewer than
[pipeline] stories_ahead stories waiting to go public, so there is always one ready for the next
release slot (stories.toml: [youtube.<series>] days + time) and never a pile of them."""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from shorts.log import log, setup_logging
from stories import check
from stories import publish as P
from stories import writer


def episodes(settings: dict, series: str) -> list[Path]:
    """The series' pipeline stories, oldest first (samples and pilots are not part of it)."""
    return sorted(p for p in settings["paths"]["episodes"].glob(f"{series}-*") if p.is_dir())


def _records(settings: dict, series: str) -> list[dict]:
    out = []
    for folder in episodes(settings, series):
        script, published = folder / "script.json", folder / "published.json"
        out.append({"folder": folder,
                    "script": json.loads(script.read_text(encoding="utf-8")) if script.exists() else None,
                    "published": json.loads(published.read_text(encoding="utf-8")) if published.exists() else None,
                    "video": (folder / "video.mp4").exists()})
    return out


# Where today's story happens: villages and towns and cities in turn, so the stories show all of
# Tamil life in India (the user's wish, Dec 2026). Each entry: what the place really looks like.
SETTINGS = {
    "rural": [
        "a farming village in the Cauvery delta: paddy fields, a canal, a temple tank, a tea shop, a bus twice a day",
        "a dry village near Ramanathapuram or Sivaganga: palmyra trees, a well, goats, a small kirana shop",
        "a hill village near Kodaikanal or the Nilgiris: tea gardens, mist, steep paths, a small school",
        "a coastal fishing village near Nagapattinam or Thoothukudi: boats, nets, the sea, the market at dawn",
        "a village near Madurai: jasmine fields, a banyan tree, the panchayat office, a village festival",
        "a small town near Salem or Dharmapuri: a weekly market, a bus stand, a mill, mango groves",
    ],
    "urban": [
        "a flat in Chennai: lifts and parking, traffic, office trains, a corner temple, the beach on Sunday",
        "a house in Coimbatore: textile and IT jobs, two-wheelers, a busy main road, a Murugan temple on the hill",
        "a rented home in Madurai city: crowded streets near the Meenakshi temple, shops, autos",
        "a Tamil family in Bengaluru: an IT job, an apartment complex, long commutes, grandparents far away",
        "a Tamil family in Mumbai or Delhi: a small city flat, a different language outside, Tamil at home",
        "a new house in Tiruchirappalli or Tirunelveli: a growing town, a factory job, an online class",
    ],
}


def _kind(records: list[dict]) -> str:
    """"rural" or "urban": villages and cities in turn (the side told less often goes next)."""
    told = [r["script"].get("setting_kind") for r in records if r["script"]]
    return "urban" if told.count("rural") > told.count("urban") else "rural"


def _setting(series: str, records: list[dict], kind: str | None = None) -> str:
    """A place of that kind (village / town, or city); within it, the place told longest ago."""
    told = [r["script"].get("setting", "") for r in records if r["script"]]
    if kind is None:
        kind = "urban" if sum(t in SETTINGS["rural"] for t in told) > sum(t in SETTINGS["urban"] for t in told) else "rural"
    places = SETTINGS[kind]
    return min(places, key=lambda p: max([i for i, t in enumerate(told) if t == p], default=-1))


def _used_lines(settings: dict, series: str) -> set[int]:
    """Aathichoodi numbers this series has told, and the other series' last six (so the two channels
    don't tell the same line in the same weeks). When all 109 are used, the oldest come free again."""
    def told(s: str) -> list[int]:
        out = []
        for f in sorted(settings["paths"]["episodes"].glob(f"{s}-*/script.json")):
            n = json.loads(f.read_text(encoding="utf-8")).get("source_number")
            if isinstance(n, int):
                out.append(n)
        return out

    mine = told(series)
    mine = mine[-100:]                         # leave at least nine lines free
    other = told("kids" if series == "adults" else "adults")[-6:]
    return set(mine) | set(other)


def _next_topic(settings: dict, series: str, records: list[dict], kind: str | None = None) -> str:
    """The first topic of the list not told yet; when all are told, the one told longest ago.
    kind: "rural" / "urban" takes the series' list of village or city problems."""
    topics = settings["topics"].get(f"{series}_{kind}") or settings["topics"][series]
    used = [r["script"]["topic"] for r in records if r["script"] and r["script"].get("topic")]
    fresh = [t for t in topics if t not in used]
    if fresh:
        return fresh[0]
    return min(topics, key=lambda t: max(i for i, u in enumerate(used) if u == t))


def run(series: str, upload: bool = True, interactive: bool = True) -> str:
    """Does today's share of the work for the series. Returns one line saying where it stands."""
    from stories import make
    from stories.voice import VoiceLimit

    from autopilot import sync

    settings = writer.load_settings()
    sync.pull()   # the shared record: what the laptop or the cloud has already written and scheduled
    try:
        return _run(series, upload, interactive, settings, make, VoiceLimit)
    finally:
        sync.push(pictures=False)


def _here() -> str:
    import os

    return "cloud" if os.environ.get("GITHUB_ACTIONS") else "laptop"


def _made(folder: Path) -> bool:
    """Finished, and its film is here. (Never delete made.json to undo it: sync would bring back the stored copy.)"""
    try:
        return bool(json.loads((folder / "made.json").read_text(encoding="utf-8")).get("made_at")) and (folder / "video.mp4").exists()
    except (OSError, ValueError):
        return False


def _finished(folder: Path) -> bool:
    """As _made, also when the other machine has the film."""
    try:
        return bool(json.loads((folder / "made.json").read_text(encoding="utf-8")).get("made_at"))
    except (OSError, ValueError):
        return False


def _unmake(folder: Path, why: str) -> None:
    (folder / "made.json").write_text(json.dumps({"made_at": "", "again": why}, ensure_ascii=False), encoding="utf-8")


CARD_TRIES = 3


def _card_failed(series: str, folder: Path, wrong: str, make) -> str:
    """A film that failed its report card is mended on the next run; after CARD_TRIES it is set aside, so that one bad film
    never stops the series (before 26 Dec 2026 it did: it stayed "in progress" for ever)."""
    path = folder / "card_tries.json"
    tries = [*(json.loads(path.read_text(encoding="utf-8")) if path.exists() else []), wrong]
    path.write_text(json.dumps(tries, ensure_ascii=False), encoding="utf-8")
    if len(tries) >= CARD_TRIES:
        (folder / "published.json").write_text(json.dumps({"rejected": True, "video_id": "", "slot": "", "why": wrong}, ensure_ascii=False), encoding="utf-8")
        return (f"{series}: {folder.name} is set aside after {CARD_TRIES} attempts and the next story is taken; "
                f"these steps failed the report card: {wrong}")
    make.send_back(folder, wrong)
    _unmake(folder, wrong)
    return f"{series}: {folder.name} is made but NOT uploaded, it is mended on the next run; these steps failed the report card: {wrong}"


def _maker(folder: Path) -> str | None:
    try:
        return json.loads((folder / "maker.json").read_text(encoding="utf-8")).get("where")
    except (OSError, ValueError):
        return None


def _retry_thumbnails(series: str, settings: dict, records: list[dict], interactive: bool) -> None:
    """A story uploaded before its channel could take custom thumbnails (YouTube allows them only on
    phone-verified channels) gets its thumbnail as soon as the channel can take it."""
    for r in records:
        rec = r["published"]
        thumb = r["folder"] / "thumbnail.jpg"
        if not rec or rec.get("rejected") or rec.get("thumbnail") or not thumb.exists():
            continue
        try:
            from googleapiclient.discovery import build
            from googleapiclient.http import MediaFileUpload

            from autopilot import youtube as Y

            yt = build("youtube", "v3", credentials=Y._credentials(P.channel(series, settings["youtube"][series]), interactive),
                       cache_discovery=False)
            yt.thumbnails().set(videoId=rec["video_id"], media_body=MediaFileUpload(str(thumb))).execute()
            rec["thumbnail"] = True
            (r["folder"] / "published.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
            log.info("  thumbnail set now for https://youtu.be/%s", rec["video_id"])
        except Exception as e:  # noqa: BLE001 -- still not allowed: tried again on the next run
            log.info("  thumbnail for https://youtu.be/%s still can't be set (%s)", rec["video_id"], str(e)[:120])


def _run(series: str, upload: bool, interactive: bool, settings: dict, make, VoiceLimit) -> str:
    records = _records(settings, series)
    if series == "epics" and _here() == "cloud":
        from stories import cloud_paint

        if not cloud_paint.ready():
            return ("epics: waiting for the two secrets CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN "
                    "(GitHub > Settings > Secrets and variables > Actions)")
    if upload:
        for r in records:
            if (r["published"] or {}).get("waiting"):
                r["published"] = P.refresh(r["folder"], settings, interactive)
        _retry_thumbnails(series, settings, records, interactive)
        if series == "epics":
            _teasers(settings, records, interactive)
    open_ones = [r for r in records if not r["published"]]
    mine = [r for r in open_ones if _maker(r["folder"]) in (None, _here())]
    if open_ones and not mine:
        # being made on the other machine (its pictures and voice lines are there): leave it alone,
        # and don't start another story of this series beside it
        other = open_ones[0]["folder"]
        return f"{series}: {other.name} is being made on the {_maker(other)}; nothing to do here"
    if mine:
        current = mine[0]
        folder = current["folder"]
    else:
        waiting = [r for r in records if r["published"] and not r["published"].get("rejected")
                   and (r["published"].get("waiting") or datetime.fromisoformat(r["published"]["slot"]) > datetime.now(P.IST))]
        ahead = int(settings["youtube"][series].get("ahead") or settings.get("pipeline", {}).get("stories_ahead", 2))
        if len(waiting) >= ahead:
            return f"{series}: {len(waiting)} stories are already scheduled; nothing to make today"
        folder = settings["paths"]["episodes"] / f"{series}-{datetime.now(P.IST):%Y-%m-%d}"
        folder.mkdir(parents=True, exist_ok=True)
        current = {"folder": folder, "script": None, "video": False}

    if not (folder / "maker.json").exists():
        (folder / "maker.json").write_text(json.dumps({"where": _here()}), encoding="utf-8")
    if not (folder / "script.json").exists() and series == "epics":
        from stories import epics

        log.info("▶ writing a new epic story")
        # a story the reviewer refuses on three runs is left for later: it must not stop the weekly film
        path = folder / "write_tries.json"
        tries = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        told = [r["script"].get("story_id") for r in records if r["script"]] + [k for k, n in tries.items() if n >= 3]
        try:
            script = epics.write(settings, told, folder / "refused_draft.json")
        except writer.GoodModelsUsedUp as e:
            return f"{series}: the next story is waiting to be written tomorrow ({e})"
        except epics.NotGoodEnough:
            refused = epics.next_story(told)[0]
            tries[refused] = tries.get(refused, 0) + 1
            path.write_text(json.dumps(tries), encoding="utf-8")
            raise
        script["voice_per"] = settings.get("acting", {}).get("per", "turn")
        (folder / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=1), encoding="utf-8")
        log.info("  \"%s\" (%d scenes)", script["title_ta"], len(script["scenes"]))
    if not (folder / "script.json").exists():
        kind = _kind(records)
        topic = _next_topic(settings, series, records, kind)
        log.info("▶ writing a new %s story: %s", series, topic)
        titles = [r["script"]["title_ta"] for r in records if r["script"]]
        setting = _setting(series, records, kind)
        log.info("  where (%s): %s", kind, setting)
        script = writer.write(series, topic, settings, titles, _used_lines(settings, series), setting, kind)
        script["voice_per"] = settings.get("acting", {}).get("per", "turn")
        (folder / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=1), encoding="utf-8")
        log.info("  \"%s\" (%d scenes)", script["title_ta"], len(script["scenes"]))

    _apply_rework(folder)
    if not _made(folder):      # (a finished story is not rendered again on every run)
        try:
            log.info("▶ pictures, voices and video for %s", folder.name)
            make.make(folder, settings)
        except VoiceLimit as e:
            return f"{series}: {folder.name} is waiting for tomorrow's free allowance ({e})"
        (folder / "made.json").write_text(json.dumps({"made_at": datetime.now(P.IST).isoformat()}), encoding="utf-8")

    if not upload:
        return f"{series}: {folder.name} is made ({folder / 'video.mp4'}); not uploaded"
    if series == "epics" and (wrong := _failed_steps(folder)):
        return _card_failed(series, folder, wrong, make)
    if other := check.changed_since_approval(folder):
        (folder / "approved.json").replace(folder / "approved_old.json")
        log.warning("  changed since you approved it: %s", ", ".join(other))
    first = settings["youtube"][series].get("review_first", settings.get("pipeline", {}).get("review_first", True))
    if first and first != "youtube" and not (folder / "approved.json").exists():
        # Watch first: nothing goes to YouTube until you have seen it and approved it.
        if interactive:
            _open(folder / "video.mp4")
            _open(folder / "thumbnail.jpg")
        return (f"{series}: {folder.name} is made and waiting for your approval. Watch {folder / 'video.mp4'} "
                f"and, if you are happy, run story_approve_{series}.bat to schedule it on YouTube")
    record = P.publish(folder, settings, interactive)
    if record is None:
        return f"{series}: {folder.name} is made, but this series' YouTube channel is not signed in yet"
    if record.get("waiting"):
        return (f"WATCH: {folder.name} is in YouTube Studio as a PRIVATE video: https://studio.youtube.com/video/{record['video_id']}/edit . "
                f"If it is good, choose Visibility > Schedule > {datetime.fromisoformat(record['slot']):%a %d %b, 7:00 PM}. Its Short follows the next morning")
    return (f"{series}: {folder.name} uploaded https://youtu.be/{record['video_id']} -- public "
            f"{datetime.fromisoformat(record['slot']):%a %d %b %H:%M} IST")


def _failed_steps(folder: Path) -> str:
    from shorts.config import load_config

    return check.failures(check.report(folder, load_config()["paths"]["ffmpeg"]))


def _teasers(settings: dict, records: list[dict], interactive: bool) -> None:
    """The epics' one Short each (stories/teaser.py) for every uploaded film that still lacks it."""
    from stories import teaser

    for r in records:
        if not r.get("published") or (r["folder"] / "teasers_done").exists():
            continue
        try:
            teaser.publish(r["folder"], settings, interactive)
        except Exception as e:  # noqa: BLE001 -- the story is up; the teasers are tried again on the next run
            log.warning("  the Short of %s is not finished yet (%s)", r["folder"].name, str(e).splitlines()[0][:160])


def _rework_pending(folder: Path) -> bool:
    """A rework was asked for and the story has not been finished again since."""
    try:
        rid = json.loads((folder / "rework.json").read_text(encoding="utf-8"))["id"]
    except (OSError, ValueError, KeyError):
        return False
    try:
        made = json.loads((folder / "made.json").read_text(encoding="utf-8")).get("made_at", "")
    except (OSError, ValueError):
        return True
    made_id = made[:19].replace("-", "").replace(":", "").replace("T", "")
    return not made_id or made_id < rid


def _apply_rework(folder: Path) -> None:
    """A finished story sent back (rework.json, from `python -m stories rework` on any machine):
    the named pictures are repainted with their fix notes, every picture is checked again, every
    voice line is heard again, and the story waits for approval again."""
    req = folder / "rework.json"
    if not req.exists():
        return
    request = json.loads(req.read_text(encoding="utf-8"))
    done_path = folder / "rework_done.json"
    done = json.loads(done_path.read_text(encoding="utf-8")) if done_path.exists() else []
    if request["id"] in done:
        return
    script = json.loads((folder / "script.json").read_text(encoding="utf-8"))
    for n, fix in request.get("scenes", {}).items():
        script["scenes"][int(n) - 1]["fix"] = fix
        (folder / "pictures" / f"scene_{int(n):02d}.png").unlink(missing_ok=True)
        script.setdefault("fixes", {})[f"scene_{int(n):02d}"] = fix
    right = folder / "pictures" / ".right.json"
    if right.exists():       # the repainted pictures are looked at again
        seen = json.loads(right.read_text(encoding="utf-8"))
        right.write_text(json.dumps({k: v for k, v in seen.items() if k not in {f"scene_{int(n):02d}" for n in request.get("scenes", {})}}), encoding="utf-8")
    (folder / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=1), encoding="utf-8")
    for marker in [*(folder / "pictures").glob(".checked_*"), folder / "approved.json"]:
        marker.unlink(missing_ok=True)
    _unmake(folder, request.get("why", "rework"))
    for heard in Path(".cache/story_actor").glob("*.heard"):     # every line is heard again
        heard.unlink()
    done.append(request["id"])
    done_path.write_text(json.dumps(done), encoding="utf-8")
    log.info("▶ reworking %s: %s", folder.name, request.get("why", ""))


def rework(series: str, scenes: dict[int, str], why: str) -> str:
    """Sends the series' finished (not yet uploaded) story back: pictures to repaint with what they
    should show, and every voice line to be heard again. The machine making it does the work."""
    from autopilot import sync

    settings = writer.load_settings()
    sync.pull()
    try:
        ready = [r for r in _records(settings, series) if not r["published"]]
        if not ready:
            return f"{series}: no unpublished story to rework"
        folder = ready[0]["folder"]
        rid = datetime.now(P.IST).strftime("%Y%m%d%H%M%S")
        (folder / "rework.json").write_text(json.dumps({"id": rid, "why": why, "scenes": {str(k): v for k, v in scenes.items()}},
                                                       ensure_ascii=False, indent=1), encoding="utf-8")
        (folder / "approved.json").unlink(missing_ok=True)
        if _maker(folder) in (None, _here()):
            _apply_rework(folder)
        return f"{series}: {folder.name} sent back for rework ({why}); it waits for your approval again when done"
    finally:
        sync.push(pictures=False)


def _open(path: Path) -> None:
    import os

    if path.exists() and hasattr(os, "startfile"):
        try:
            os.startfile(path)  # noqa: S606 -- the user's own video, in their own player
        except OSError:
            pass


def approve(series: str, interactive: bool = True) -> str:
    """Marks the series' finished, unapproved story as approved and uploads it into the next slot."""
    from autopilot import sync

    settings = writer.load_settings()
    sync.pull()
    try:
        ready = [r for r in _records(settings, series) if not r["published"] and _finished(r["folder"])]
        if not ready:
            return f"{series}: no finished story is waiting for approval"
        folder = ready[0]["folder"]
        if _rework_pending(folder):
            return f"{series}: {folder.name} is still being reworked; approve it when the new version is ready"
        if series == "epics" and (folder / "video.mp4").exists() and (wrong := _failed_steps(folder)):
            return f"{series}: {folder.name} cannot be approved yet, these steps failed the report card: {wrong}"
        # the yes is for exactly this video, thumbnail and text (check.changed_since_approval)
        (folder / "approved.json").write_text(json.dumps({"approved_at": datetime.now(P.IST).isoformat(),
                                                          "stamp": check.stamp(folder)}), encoding="utf-8")
        if _maker(folder) not in (None, _here()):
            # made on the other machine: its video is there, so it uploads it on its next run
            return (f"{series}: {folder.name} is approved; the {_maker(folder)} has its video and will schedule it on "
                    f"its next run (the cloud's story runs start about 1 AM and 7 AM)")
        record = P.publish(folder, settings, interactive)
        if record is None:
            return f"{series}: {folder.name} is approved, but this series' YouTube channel is not signed in yet"
        return (f"{series}: {folder.name} uploaded https://youtu.be/{record['video_id']} -- public "
                f"{datetime.fromisoformat(record['slot']):%a %d %b %H:%M} IST (private until then)")
    finally:
        sync.push(pictures=False)


def status() -> list[str]:
    settings, lines = writer.load_settings(), []
    for series in ("adults", "kids", "epics"):
        for r in _records(settings, series):
            title = r["script"]["title_ta"] if r["script"] else "(not written yet)"
            if r["published"] and r["published"].get("rejected"):
                state = f"set aside: {r['published'].get('why', 'rejected by its owner')}"
            elif r["published"]:
                state = f"scheduled {datetime.fromisoformat(r['published']['slot']):%a %d %b %H:%M}  https://youtu.be/{r['published']['video_id']}"
            else:
                made, ok = _finished(r["folder"]), (r["folder"] / "approved.json").exists()
                where = f" (on the {_maker(r['folder'])})" if _maker(r["folder"]) else ""
                state = ("approved, uploads on the next run" if made and ok else
                         "MADE: waiting for your approval" if made else f"in progress{where}")
            lines.append(f"{series:7} {r['folder'].name:22} {title}  --  {state}")
    return lines or ["no pipeline stories yet"]


def main(argv: list[str] | None = None) -> int:
    setup_logging(False)
    ap = argparse.ArgumentParser(prog="python -m stories", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--series", choices=["adults", "kids", "epics"], required=True)
    r.add_argument("--no-upload", action="store_true")
    r.add_argument("--scheduled", action="store_true", help="unattended: never open a browser")
    sub.add_parser("status")
    ck = sub.add_parser("check", help="the report card of a finished epic: one line per step")
    ck.add_argument("--folder", type=Path, required=True)
    ok = sub.add_parser("approve")
    ok.add_argument("--series", choices=["adults", "kids", "epics"], required=True)
    rw = sub.add_parser("rework", help="send a finished story back: repaint pictures, hear every voice line again")
    rw.add_argument("--series", choices=["adults", "kids", "epics"], required=True)
    rw.add_argument("--scene", action="append", default=[], help='N=what the picture should show (repeatable)')
    rw.add_argument("--why", default="changes after review")
    s = sub.add_parser("signin")
    s.add_argument("--series", choices=["adults", "kids", "epics"], required=True)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "run":
            log.info("✅ %s", run(args.series, upload=not args.no_upload, interactive=not args.scheduled))
        elif args.cmd == "rework":
            scenes = {int(x.split("=", 1)[0]): x.split("=", 1)[1] for x in args.scene}
            log.info("✅ %s", rework(args.series, scenes, args.why))
        elif args.cmd == "approve":
            log.info("✅ %s", approve(args.series))
        elif args.cmd == "check":
            _failed_steps(args.folder)
            rows = json.loads((args.folder / "check.json").read_text(encoding="utf-8"))
            for row in rows:
                log.info("%s %s%s", "✅" if row["ok"] else "❌", row["step"], f": {row['why']}" if row["why"] else "")
            return 0 if all(row["ok"] for row in rows) else 1
        elif args.cmd == "status":
            for line in status():
                log.info("%s", line)
        elif args.cmd == "signin":
            log.info("✅ %s", P.sign_in(args.series, writer.load_settings()))
    except Exception as exc:  # noqa: BLE001 -- one readable line for the console and the log
        log.error("The story pipeline stopped: %s", re.sub(r"\s+", " ", str(exc))[:600])
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
