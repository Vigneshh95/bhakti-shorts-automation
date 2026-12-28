"""Which ready kit is posted next (kits: see __init__.py)."""
from __future__ import annotations

import json
from collections import Counter
from datetime import date
from pathlib import Path

from autopilot.script import Script

PROBLEMS_BETWEEN = 4          # everyday problems between two Shorts that tell a checked fact (temple, question, old line, story)


def next_kit(day: date, settings: dict, history) -> Path | None:
    """The first everyday problem not posted yet; after PROBLEMS_BETWEEN of them the first of another
    kind. When what is due is not ready, the other is taken, never two alike running if it can be helped. None: switched off, a festival (the usual Short speaks about
    it), or the shelf is empty."""
    from autopilot.planner import festival_for

    if not settings.get("variety", {}).get("enabled") or festival_for(day, settings.get("festivals", [])):
        return None
    folder = settings["paths"].get("kits")
    if not folder or not folder.is_dir():
        return None
    posted = [r for r in history.runs if r.get("kit") and r.get("video_id")]
    ready = [p.parent for p in sorted(folder.glob("*/kit.json")) if p.parent.name not in {r["kit"] for r in posted}]
    if not ready:
        return None
    said = [r.get("kind") for r in posted]
    fact_is_due = len(said) >= PROBLEMS_BETWEEN and set(said[-PROBLEMS_BETWEEN:]) == {"problem"}
    due = [k for k in ready if (load(k)["kind"] != "problem") == fact_is_due]
    return due[0] if due else next((k for k in ready if load(k)["kind"] != (said or [None])[-1]), ready[0])


def load(kit: Path) -> dict:
    return json.loads((kit / "kit.json").read_text(encoding="utf-8"))


def kinds(settings: dict, history) -> Counter:
    """How many ready Shorts of each kind wait."""
    folder = settings["paths"].get("kits")
    posted = {r["kit"] for r in history.runs if r.get("kit") and r.get("video_id")}
    return Counter(load(p.parent)["kind"] for p in folder.glob("*/kit.json") if p.parent.name not in posted) if folder and folder.is_dir() else Counter()


def left(settings: dict, history) -> int:
    return sum(kinds(settings, history).values())


def as_script(info: dict) -> Script:
    """The kit's words for YouTube, in the form the uploader takes."""
    return Script(image_id="", lines=info["lines"], keywords=[], hook_title=info["hook"], youtube_title=info["title"],
                  youtube_description=f"{info['description']}\n\n{info['note']}", hashtags=info["hashtags"], tags=info["tags"],
                  provider="kit")
