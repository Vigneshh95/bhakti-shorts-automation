"""Runs ON KAGGLE (free GPUs), pushed there by stories/make.py for stories whose people must look the
same in every scene. FLUX.2 Klein 4B (Apache-2.0, no sign-in) first paints one portrait of each
person, then every scene FROM those portraits. All texts are read first, then the text reader leaves
memory and both T4 cards paint at once. Output in /kaggle/working: pictures.zip (cast_<id>.png,
scene_NN.png, scene_NN.depth.png) and run_log.txt."""
import os

os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
import base64
import copy
import gc
import io
import queue
import subprocess
import sys
import threading
import time
import zipfile

JOBS = {}  # {"sheets": [{id, prompt, from (base64 or "")}], "portraits": {id: base64}, "scenes": [{name, prompt, cast, place, seed}],
           #  "plates": [{id, prompt, from (id of another plate, or "")}], "places": {id: base64}}: a place is painted empty
           #  once, at each time of day from the same picture, and every scene there is painted from it
WIDTH, HEIGHT = 1344, 768
SHEET = (640, 832)

T0 = time.time()
OUT = "/kaggle/working"
LOG = open(os.path.join(OUT, "run_log.txt"), "w")
lock = threading.Lock()


def log(*parts):
    with lock:
        line = f"[{time.time() - T0:6.1f}s] " + " ".join(str(p) for p in parts)
        print(line, flush=True)
        LOG.write(line + "\n")
        LOG.flush()


res = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", "diffusers>=0.37", "transformers>=4.57", "accelerate",
                      "sentencepiece"], capture_output=True, text=True)
if res.returncode != 0:
    log(res.stderr[-2000:])
    raise SystemExit("pip install failed")
subprocess.run([sys.executable, "-m", "pip", "uninstall", "-q", "-y", "torchao"], capture_output=True, text=True)

import numpy as np  # noqa: E402
import torch  # noqa: E402
import torch.nn.functional as F  # noqa: E402
from diffusers import Flux2KleinPipeline  # noqa: E402
from PIL import Image  # noqa: E402

pipe = Flux2KleinPipeline.from_pretrained("black-forest-labs/FLUX.2-klein-4B", torch_dtype=torch.bfloat16)
pipe.text_encoder.to("cuda:0")
FINE = {   # close repainting of what a painter gets wrong when it is small in a picture (six fingers, uneven eyes: Dec 2026)
    "face": "The same picture as image 1, the same person, the same pose, expression, hair, clothing, light, colours and painting style, "
            "every line in the same position. The face is finished by a master portrait painter: two natural matching human eyes, level "
            "with each other, both looking in the same direction, round dark brown irises, clean eyelids, a straight nose, natural lips. "
            "Eyes that are closed stay closed. A head seen from behind stays seen from behind.",
    "hand": "The same picture as image 1, the same person, the same pose, clothing, light, colours and painting style, every line in the "
            "same position. The hands are finished by a master painter with correct anatomy: each hand has one thumb and four fingers, "
            "natural length, natural joints, clearly separated."}
prompts = [*FINE.values()] + [s["prompt"] for s in JOBS["sheets"]] + [s["prompt"] for s in JOBS["scenes"]] + [s["prompt"] for s in JOBS.get("plates", [])]
words = {}
with torch.no_grad():
    for p in prompts:
        words[p] = pipe.encode_prompt(prompt=p, device="cuda:0")[0].cpu()
pipe.text_encoder = None
gc.collect()
torch.cuda.empty_cache()
log(len(prompts), "texts read;", torch.cuda.device_count(), torch.cuda.get_device_name(0))

# The T4 has no fast bfloat16 attention: the plain kind needs gigabytes and the memory-saving kind
# crashes the card (illegal memory access, 2026-12-23). So: attend in float16, a slice at a time.
plain = F.scaled_dot_product_attention


def light(query, key, value, attn_mask=None, dropout_p=0.0, is_causal=False, scale=None, **kw):
    q, k, v = query, key, value
    if q.dtype != torch.bfloat16 or is_causal:
        return plain(q, k, v, attn_mask=attn_mask, dropout_p=dropout_p, is_causal=is_causal, scale=scale, **kw)
    kind, size = q.dtype, scale or q.shape[-1] ** -0.5
    q, k, v = q.half() * size, k.half().transpose(-1, -2), v.half()
    out = torch.empty(*q.shape[:-1], v.shape[-1], dtype=kind, device=q.device)
    for a in range(0, q.shape[-2], 1024):
        w = q[..., a:a + 1024, :] @ k
        if attn_mask is not None:
            m = attn_mask if attn_mask.shape[-2] == 1 else attn_mask[..., a:a + 1024, :]
            w = w.masked_fill(~m, -65000) if m.dtype == torch.bool else w + m.to(w.dtype)
        out[..., a:a + 1024, :] = (torch.softmax(w, -1) @ v).to(kind)
    return out


F.scaled_dot_product_attention = light

painters = []
for card in range(torch.cuda.device_count()):
    p = pipe if card == torch.cuda.device_count() - 1 else copy.copy(pipe)
    if p is not pipe:
        p = Flux2KleinPipeline(**{**pipe.components, "transformer": copy.deepcopy(pipe.transformer).to(f"cuda:{card}"),
                                  "vae": copy.deepcopy(pipe.vae).to(f"cuda:{card}"), "scheduler": copy.deepcopy(pipe.scheduler)})
    else:
        p.transformer.to(f"cuda:{card}")
        p.vae.to(f"cuda:{card}")
    p.set_progress_bar_config(disable=True)
    painters.append(p)
log(len(painters), "painter(s) ready")

folder = os.path.join(OUT, "painted")
os.makedirs(folder, exist_ok=True)


def picture(data):
    return Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB")


def run(todo):
    """Each card takes the next picture until none is left."""
    q = queue.Queue()
    for t in todo:
        q.put(t)

    def work(card):
        while True:
            try:
                name, prompt, images, size, seed = q.get_nowait()
            except queue.Empty:
                return
            t = time.time()
            for s in (seed, seed + 77):
                try:
                    im = painters[card](prompt=None, prompt_embeds=words[prompt].to(f"cuda:{card}"), image=images or None, width=size[0],
                                        height=size[1], guidance_scale=1.0, num_inference_steps=4,
                                        generator=torch.Generator("cpu").manual_seed(s)).images[0]
                except Exception as e:  # noqa: BLE001 -- one bad picture shouldn't lose the rest
                    log(f"{name}: failed ({type(e).__name__}: {str(e)[:300]})")
                    torch.cuda.empty_cache()
                    continue
                if np.asarray(im.convert("L")).std() < 6:
                    log(f"{name}: came out blank")
                    continue
                im.save(os.path.join(folder, name + ".png"))
                log(f"{name} ({time.time() - t:.0f} s, card {card})")
                break

    threads = [threading.Thread(target=work, args=(c,)) for c in range(len(painters))]
    [t.start() for t in threads]
    [t.join() for t in threads]


run([("cast_" + s["id"], s["prompt"], [picture(s["from"])] if s.get("from") else [], SHEET, 7) for s in JOBS["sheets"]])
if JOBS["sheets"] and not os.listdir(folder):
    raise SystemExit("no portrait could be painted")
portraits = {k: picture(v) for k, v in JOBS["portraits"].items()}
for s in JOBS["sheets"]:
    f = os.path.join(folder, f"cast_{s['id']}.png")
    if os.path.exists(f):
        portraits[s["id"]] = Image.open(f).convert("RGB")
places = {k: picture(v) for k, v in JOBS.get("places", {}).items()}
waiting = list(JOBS.get("plates", []))
while waiting:      # the places first, then their other times of day and other sides, each from its picture
    todo = [p for p in waiting if not p.get("from") or p["from"] in places] or waiting
    waiting = [p for p in waiting if p not in todo]
    for p in [p for p in todo if p.get("mirror") and p.get("from") in places]:
        # the hall away from its throne: the half without it, twice (asked in words, the painter kept the throne)
        im = places[p["from"]]
        half = im.crop((0, 0, im.width // 2, im.height)) if p["mirror"] == "left" else im.crop((im.width // 2, 0, im.width, im.height))
        flip = half.transpose(Image.FLIP_LEFT_RIGHT)
        both = Image.new("RGB", (half.width * 2, im.height))
        both.paste(half if p["mirror"] == "left" else flip, (0, 0))
        both.paste(flip if p["mirror"] == "left" else half, (half.width, 0))
        both.save(os.path.join(folder, f"place_{p['id']}.png"))
    run([("place_" + p["id"], p["prompt"], [places[p["from"]]] if p.get("from") in places else [], (WIDTH, HEIGHT), 11) for p in todo
         if not os.path.exists(os.path.join(folder, f"place_{p['id']}.png"))])
    for p in todo:
        f = os.path.join(folder, f"place_{p['id']}.png")
        if os.path.exists(f):
            places[p["id"]] = Image.open(f).convert("RGB")
small = {k: v.resize((896, 512), Image.LANCZOS) for k, v in places.items()}
head = lambda im: im.crop((int(im.width * .22), 0, int(im.width * .78), int(im.height * .36)))      # as in stories/cloud_paint.py
again = int(JOBS.get("variants", 1))       # name.png, name~2.png ...: several to choose from
run([(s["name"] + (f"~{k + 1}" if k else ""), s["prompt"], [portraits[c] for c in s["cast"] if c in portraits] + ([small[s["place"]]] if s.get("place") in small else [])
      + ([head(portraits[s["head"]])] if s.get("head") in portraits else []),
      tuple(JOBS.get("size", (WIDTH, HEIGHT))), s["seed"] + 131 * k) for k in range(again) for s in JOBS["scenes"]])


def details(todo):
    """Finds the faces and hands of each picture and repaints each one large, from itself, then sets it back.
    The picture before that is kept as <name>.raw.png."""
    try:
        from transformers import pipeline as hf_pipeline
        find = hf_pipeline("zero-shot-object-detection", model="google/owlv2-base-patch16-ensemble", device=-1)
    except Exception as e:  # noqa: BLE001 -- the pictures then stay as they are
        return log(f"no detail pass: {str(e)[:200]}")
    parts, whole = [], {}
    for name in todo:
        f = os.path.join(folder, name + ".png")
        if not os.path.exists(f):
            continue
        im = whole[name] = Image.open(f).convert("RGB")
        kept = []
        for d in sorted(find(im, candidate_labels=["a human face", "a human hand"], threshold=.1), key=lambda d: -d["score"]):
            b, kind = d["box"], d["label"].split()[-1]
            w, h = b["xmax"] - b["xmin"], b["ymax"] - b["ymin"]
            cx, cy = (b["xmin"] + b["xmax"]) / 2, (b["ymin"] + b["ymax"]) / 2
            if max(w, h) < (26 if kind == "face" else 30) or max(w, h) > .22 * im.height:      # a large face is good already: painted again its eyes became uneven
                continue
            if any(k == kind and abs(cx - x) < .6 * max(w, s) and abs(cy - y) < .6 * max(h, s) for k, x, y, s in kept):
                continue
            kept.append((kind, cx, cy, max(w, h)))
        for i, (kind, cx, cy, s) in enumerate(sorted(kept, key=lambda k: k[0])[:7]):
            side = int(min(max(s * 2.1, 150), im.height))
            x, y = int(min(max(cx - side / 2, 0), im.width - side)), int(min(max(cy - side / 2, 0), im.height - side))
            parts.append((f"part_{name}_{i}", kind, name, (x, y, side), s))
        log(name, [(k[0], int(k[3])) for k in kept])
    for only in ("face", "hand"):          # hands after faces: a hand near a face is cut from the finished picture
        some = [p for p in parts if p[1] == only]
        run([(n, FINE[k], [whole[p].crop((x, y, x + a, y + a)).resize((768, 768), Image.LANCZOS)], (768, 768), 21) for n, k, p, (x, y, a), s in some])
        for n, k, p, (x, y, a), s in some:
            f = os.path.join(folder, n + ".png")
            if not os.path.exists(f):
                continue
            new = np.asarray(Image.open(f).convert("RGB").resize((a, a), Image.LANCZOS)).astype(np.float32)
            os.remove(f)
            old = np.asarray(whole[p].crop((x, y, x + a, y + a))).astype(np.float32)
            g = np.linspace(-1, 1, a)
            edge = np.maximum(np.abs(g)[None, :], np.abs(g)[:, None])
            ring = edge > .82
            if np.abs(new[ring] - old[ring]).mean() > 26:
                log(f"{n}: moved too far, left as it was")
                continue
            new += (old[ring].mean(0) - new[ring].mean(0))
            m = np.clip((.86 - edge) / .22, 0, 1)[..., None]
            whole[p].paste(Image.fromarray(np.clip(old * (1 - m) + new * m, 0, 255).astype(np.uint8)), (x, y))
            log(f"{n}: {k} finished")
    for name, im in whole.items():
        f = os.path.join(folder, name + ".png")
        if any(p[2] == name for p in parts):
            os.replace(f, os.path.join(folder, name + ".raw.png"))
            im.save(f)


if JOBS.get("details", True):
    details([s["name"] + (f"~{k + 1}" if k else "") for k in range(again) for s in JOBS["scenes"] if s["cast"] or s.get("people")])

painters.clear()
pipe = None
gc.collect()
torch.cuda.empty_cache()
F.scaled_dot_product_attention = plain
try:   # depth maps for the moving camera (Depth Anything V2 Small, Apache-2.0)
    from transformers import pipeline as hf_pipeline

    estimate = hf_pipeline("depth-estimation", model="depth-anything/Depth-Anything-V2-Small-hf", device="cpu")
    for n in sorted(os.listdir(folder)):
        if n.startswith("scene_") and ".raw." not in n:
            estimate(Image.open(os.path.join(folder, n)).convert("RGB"))["depth"].convert("L").save(os.path.join(folder, n[:-4] + ".depth.png"))
    log("depth maps ready")
except Exception as e:  # noqa: BLE001 -- the video then only zooms
    log(f"no depth maps: {str(e)[:300]}")

with zipfile.ZipFile(os.path.join(OUT, "pictures.zip"), "w", zipfile.ZIP_STORED) as z:
    for name in sorted(os.listdir(folder)):
        z.write(os.path.join(folder, name), name)
import shutil  # noqa: E402

shutil.rmtree(folder)
log(f"done in {time.time() - T0:.0f} s")
