"""Paints with FLUX.2 Klein on Cloudflare's Workers AI instead of Kaggle's GPUs (the same painter).

Free: 10,000 "neurons" a day on the free plan, about 80 pictures with portraits; it renews at 00:00 UTC
(05:30 IST). Over it, Cloudflare refuses (nothing is charged on the free plan) and Kaggle is used instead.
Keys in .env: CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN. Reference pictures must be under 512 x 512."""
from __future__ import annotations

import base64
import io
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from PIL import Image

from autopilot.settings import api_key
from shorts.log import log

MODEL = "@cf/black-forest-labs/flux-2-klein-4b"
SCENE, SHEET = (1344, 768), (640, 832)
AT_ONCE = 4


class OutOfQuota(RuntimeError):
    """Today's free allowance is used up."""


def ready() -> bool:
    return bool(api_key("CLOUDFLARE_ACCOUNT_ID") and api_key("CLOUDFLARE_API_TOKEN"))


def _reference(im: Image.Image) -> bytes:
    im = im.convert("RGB")
    im.thumbnail((510, 510), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=95)
    return buf.getvalue()


def picture(prompt: str, images: list[Image.Image], size: tuple[int, int], seed: int) -> Image.Image:
    """One picture; `images` are named "image 1", "image 2"... in the prompt, as on Kaggle."""
    url = f"https://api.cloudflare.com/client/v4/accounts/{api_key('CLOUDFLARE_ACCOUNT_ID').strip()}/ai/run/{MODEL}"
    form = [("prompt", (None, prompt)), ("width", (None, str(size[0]))), ("height", (None, str(size[1]))), ("seed", (None, str(seed)))]
    form += [(f"input_image_{i}", (f"{i}.jpg", _reference(im), "image/jpeg")) for i, im in enumerate(images[:4])]
    why = ""
    for wait in (0, 5, 20):
        time.sleep(wait)
        try:
            r = requests.post(url, headers={"Authorization": "Bearer " + api_key("CLOUDFLARE_API_TOKEN").strip()}, files=form, timeout=120)
        except requests.RequestException as e:
            why = type(e).__name__          # never the message: it holds the account's address
            continue
        if r.ok:
            data = r.json()
            return Image.open(io.BytesIO(base64.b64decode((data.get("result") or data)["image"]))).convert("RGB")
        why = f"{r.status_code} {r.text[:300]}"
        if "neurons" in r.text.lower() or "4006" in r.text:
            raise OutOfQuota(why)
        if r.status_code in (400, 401, 403, 404):
            break
    raise RuntimeError(f"Cloudflare did not paint: {why}")


def many(todo: list[tuple[str, str, list[Image.Image], tuple[int, int], int]], folder: Path) -> list[str]:
    """[(name, prompt, images, size, seed)] -> <folder>/<name>.png; the names that were painted."""
    folder.mkdir(parents=True, exist_ok=True)

    def one(t):
        try:
            t0 = time.time()
            picture(*t[1:]).save(folder / f"{t[0]}.png")
            log.info("  %s painted by Cloudflare (%.0f s)", t[0], time.time() - t0)
            return t[0]
        except RuntimeError as e:
            log.warning("  %s: %s", t[0], str(e)[:300])
            return None
    with ThreadPoolExecutor(AT_ONCE) as pool:
        return [n for n in pool.map(one, todo) if n]


def _open(data: str) -> Image.Image:
    return Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB")


def head(portrait: Image.Image) -> Image.Image:
    """Head and shoulders of a full-length portrait."""
    w, h = portrait.size
    return portrait.crop((int(w * .22), 0, int(w * .78), int(h * .36)))


def cast_and_scenes(jobs: dict, out: Path) -> None:
    """The jobs of shorts/vendor/kaggle_cast_pictures.py, painted here: portraits, then empty places, then the
    scenes from both. Files are named as in its pictures.zip (cast_<id>, place_<id>, <scene>, <scene>~2...)."""
    out.mkdir(parents=True, exist_ok=True)
    many([("cast_" + s["id"], s["prompt"], [_open(s["from"])] if s.get("from") else [], SHEET, 7) for s in jobs["sheets"]], out)
    portraits = {k: _open(v) for k, v in jobs["portraits"].items()}
    portraits.update({s["id"]: Image.open(p).convert("RGB") for s in jobs["sheets"] if (p := out / f"cast_{s['id']}.png").exists()})
    places = {k: _open(v) for k, v in jobs.get("places", {}).items()}
    waiting = list(jobs.get("plates", []))
    while waiting:      # a place first, then its other times of day and other sides, each from its picture
        todo = [p for p in waiting if not p.get("from") or p["from"] in places]
        if not todo:        # the place they are painted from was refused: they wait with it
            break
        waiting = [p for p in waiting if p not in todo]
        rest = []
        for p in todo:
            im = places.get(p.get("from"))
            if p.get("mirror") and im:        # the half without the throne, twice (as on Kaggle)
                left = p["mirror"] == "left"
                half = im.crop((0, 0, im.width // 2, im.height) if left else (im.width // 2, 0, im.width, im.height))
                flip = half.transpose(Image.FLIP_LEFT_RIGHT)
                both = Image.new("RGB", (half.width * 2, im.height))
                both.paste(half if left else flip, (0, 0))
                both.paste(flip if left else half, (half.width, 0))
                both.save(out / f"place_{p['id']}.png")
            else:
                rest.append(("place_" + p["id"], p["prompt"], [im] if im else [], SCENE, 11))
        many(rest, out)
        places.update({p["id"]: Image.open(f).convert("RGB") for p in todo if (f := out / f"place_{p['id']}.png").exists()})
    # "image 1", "image 2" in a prompt count on every reference: with one missing, a face would land on another person
    ready_now = [s for s in jobs["scenes"] if all(c in portraits for c in s["cast"]) and (not s.get("place") or s["place"] in places)]
    if len(ready_now) < len(jobs["scenes"]):
        log.warning("  %d picture(s) wait for a portrait or place that was not painted", len(jobs["scenes"]) - len(ready_now))
    many([(s["name"] + (f"~{k + 1}" if k else ""), s["prompt"], [portraits[c] for c in s["cast"]]
           + ([places[s["place"]]] if s.get("place") else []) + ([head(portraits[s["head"]])] if s.get("head") else []), tuple(jobs.get("size", SCENE)), s["seed"] + 131 * k)
          for k in range(int(jobs.get("variants", 1))) for s in ready_now], out)
