"""Which ready kit is posted next (kits: see __init__.py)."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from autopilot.script import Script


def next_kit(day: date, settings: dict, history) -> Path | None:
    """The first kit in the shelf's order not posted yet, passing over the kind of the last one
    posted when another kind is ready. None: switched off, a festival (the usual Short speaks about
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
    last = posted[-1].get("kind") if posted else None
    return next((k for k in ready if load(k)["kind"] != last), ready[0])


def load(kit: Path) -> dict:
    return json.loads((kit / "kit.json").read_text(encoding="utf-8"))


def left(settings: dict, history) -> int:
    folder = settings["paths"].get("kits")
    posted = {r["kit"] for r in history.runs if r.get("kit") and r.get("video_id")}
    return sum(p.parent.name not in posted for p in folder.glob("*/kit.json")) if folder and folder.is_dir() else 0


def as_script(info: dict) -> Script:
    """The kit's words for YouTube, in the form the uploader takes."""
    return Script(image_id="", lines=info["lines"], keywords=[], hook_title=info["hook"], youtube_title=info["title"],
                  youtube_description=f"{info['description']}\n\n{info['note']}", hashtags=info["hashtags"], tags=info["tags"],
                  provider="kit")
