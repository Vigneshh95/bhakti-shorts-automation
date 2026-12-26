"""How far away each point of a painting is, for the moving camera (stories/cinema.py): <picture>.depth.png beside each picture.

Depth Anything V2 Small (Apache-2.0) on the ordinary processor, a few seconds a picture. Kaggle's painter made these maps with
its pictures; Cloudflare's painter does not, and the weekly film must not wait for Kaggle's queue (26 Dec 2026: hours)."""
from __future__ import annotations

from pathlib import Path

from PIL import Image

from shorts.log import log

MODEL = "depth-anything/Depth-Anything-V2-Small-hf"


def maps(pictures: list[Path]) -> int:
    """Makes the missing depth maps; how many were made. A film without them only has a flatter camera."""
    todo = [p for p in pictures if not p.with_suffix(".depth.png").exists()]
    if not todo:
        return 0
    from transformers import pipeline

    estimate = pipeline("depth-estimation", model=MODEL, device="cpu")
    for p in todo:
        with Image.open(p) as im:
            estimate(im.convert("RGB"))["depth"].convert("L").save(p.with_suffix(".depth.png"))
    log.info("  %d depth map(s) made", len(todo))
    return len(todo)
