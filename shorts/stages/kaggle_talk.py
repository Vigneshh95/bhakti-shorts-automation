"""Talking face on Kaggle's free GPU ([talking] method = "kaggle").

SadTalker on this laptop's CPU takes about an hour per Short; on a free Kaggle GPU the same
animation takes minutes. This stage sends only today's picture + voice (~5 MB) to your private
Kaggle notebook, runs SadTalker there (shorts/vendor/kaggle_sadtalker.py), and downloads the
talking video. Everything on Kaggle is private to your account.

Setup once: run  .venv\\Scripts\\kaggle.exe auth login  and approve in the browser (or put an
API token in %USERPROFILE%\\.kaggle\\access_token). Uses the official `kaggle` command-line tool.
If Kaggle isn't set up, fails, or takes too long, the caller falls back to the laptop."""
from __future__ import annotations

import json
import re
import os
import shutil
import subprocess
import time
from pathlib import Path

from shorts.config import ROOT
from shorts.log import log

def _kaggle_tool() -> Path:
    """The kaggle command: the project's own .venv on the laptop; elsewhere (the cloud runner has
    no .venv) the one installed next to the running Python, or on PATH."""
    import sys

    local = ROOT / ".venv" / "Scripts" / "kaggle.exe"
    if local.exists():
        return local
    beside = Path(sys.executable).parent
    for cand in (beside / "Scripts" / "kaggle.exe", beside / "kaggle.exe", beside / "kaggle"):
        if cand.exists():
            return cand
    found = shutil.which("kaggle")
    return Path(found) if found else local


KAGGLE = _kaggle_tool()
RUNNER = Path(__file__).resolve().parent.parent / "vendor" / "kaggle_sadtalker.py"
KERNEL_SLUG = "murugan-talking"
# Every notebook runs on this exact Kaggle environment (Python 3.12), the one all the runners were
# built and tested on. Without it a NEW notebook gets Kaggle's newest image (Python 3.13 since
# October 2026), where the pinned packages no longer install -- while older notebooks keep theirs.
# When moving to a newer image: test each runner on it first, then change this one line.
KAGGLE_IMAGE = "gcr.io/kaggle-private-byod/python@sha256:37c64f7dd9c54116ecd1bcc88817c5469b88387388fade02bfa8bf3fc647d461"
ENVIRONMENT = {"docker_image": KAGGLE_IMAGE, "docker_image_pinning_type": "original"}


class KaggleUnavailable(RuntimeError):
    pass


def _kaggle(*args: str, cwd: Path | None = None, timeout: int = 600) -> str:
    """Runs the kaggle tool. Paths are passed as "." with cwd set, because on Windows the tool
    builds temp-file names from the folder path and breaks on anything else."""
    try:
        res = subprocess.run([str(KAGGLE), "-W", *args], capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=timeout, cwd=cwd,
                             env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"})
    except (OSError, subprocess.TimeoutExpired) as e:
        raise KaggleUnavailable(f"kaggle {' '.join(args[:2])}: {e}") from e
    out = (res.stdout or "") + (res.stderr or "")
    failed = res.returncode != 0
    if args[:2] == ("kernels", "push") and "successfully pushed" not in out.lower():
        failed = True  # the tool can print an HTTP error and still exit 0
    if failed:
        raise KaggleUnavailable(f"kaggle {' '.join(args[:2])} failed: {out.strip().splitlines()[-1] if out.strip() else res.returncode}")
    return out


def status(ref: str, failures: list[float]) -> str:
    """The run's status, lower-case; "" while the laptop's internet blips. Gives up only after
    10 minutes without any answer from Kaggle."""
    try:
        out = _kaggle("kernels", "status", ref, timeout=120).lower()
        failures.clear()
        return out
    except KaggleUnavailable as e:
        failures.append(time.time())
        if time.time() - failures[0] > 600:
            raise
        log.debug("Kaggle status check failed (will retry): %s", e)
        return ""


def username() -> str:
    out = _kaggle("config", "view")
    for line in out.splitlines():
        key, _, value = line.strip().lstrip("-").partition(":")
        if key.strip().lower() == "username" and value.strip() and value.strip().lower() != "none":
            return value.strip()
    raise KaggleUnavailable(r"not signed in to Kaggle -- run: .venv\Scripts\kaggle.exe auth login")


def _face_crop(picture: "np.ndarray", points: "np.ndarray", max_side: int = 512):
    """Square around the face with room for hair and head motion. Returns (crop, (x0, y0, side), scale)."""
    import numpy as np

    H, W = picture.shape[:2]
    (fx0, fy0), (fx1, fy1) = points.min(axis=0), points.max(axis=0)
    fw, fh = fx1 - fx0, fy1 - fy0
    side = int(min(W, H, 2.4 * max(fw, fh)))
    cx, cy = (fx0 + fx1) / 2, (fy0 + fy1) / 2 - 0.12 * fh  # a little above centre: include forehead/hair
    x0 = int(np.clip(cx - side / 2, 0, W - side))
    y0 = int(np.clip(cy - side / 2, 0, H - side))
    crop = picture[y0:y0 + side, x0:x0 + side]
    scale = min(1.0, max_side / side)
    return crop, (x0, y0, side), scale


def _code_zip(sadtalker: Path) -> bytes:
    """The laptop's working SadTalker code (no model weights; ~200 KB). The original frame loop
    is used: the GPU doesn't need the CPU speed-ups."""
    import io
    import zipfile

    skip = {"checkpoints", "gfpgan", "results", ".git", "docs", "examples"}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in sorted(sadtalker.rglob("*")):
            rel = p.relative_to(sadtalker)
            if p.is_dir() or rel.parts[0] in skip or "__pycache__" in rel.parts or p.suffix in (".orig", ".ipynb"):
                continue
            src = p
            if rel.as_posix() == "src/facerender/modules/make_animation.py" and p.with_name("make_animation.py.orig").exists():
                src = p.with_name("make_animation.py.orig")
            z.write(src, "sadtalker/" + rel.as_posix())
    return buf.getvalue()


def _script_with_inputs(face_jpg: bytes, voice_ogg: bytes, code_zip: bytes) -> str:
    import base64

    inputs = {"face.jpg": base64.b64encode(face_jpg).decode(), "voice.ogg": base64.b64encode(voice_ogg).decode(),
              "sadtalker.zip": base64.b64encode(code_zip).decode()}
    runner = RUNNER.read_text(encoding="utf-8")
    marker = "INPUTS = {}"
    if marker not in runner:
        raise KaggleUnavailable("Kaggle runner template is missing its INPUTS marker")
    script = runner.replace(marker, "INPUTS = " + json.dumps(inputs), 1)
    if len(script) > 900_000:  # Kaggle rejects notebooks around 2 MB; stay well under
        raise KaggleUnavailable(f"inputs too large for a Kaggle notebook ({len(script) // 1024} KB)")
    return script


# ---- a job an earlier try left on Kaggle -------------------------------------------------------
# Kaggle's free queue can be slower than the time a try waits (26-27 Dec 2026: four tries in a row gave
# up while their job was still queued, and each new try threw the old job away and queued again). So
# before sending anything, look at what the notebook was last given: if it is this same work, wait for
# that job, or take its finished result.

IGNORED_INPUTS = {"seed", "hf_token"}      # another seed or key is still the same work


def _split_inputs(script: str) -> tuple[dict, str]:
    """(the embedded inputs, the program around them)."""
    at = script.index("INPUTS = {") + len("INPUTS = ")
    inputs, end = json.JSONDecoder().raw_decode(script[at:])
    return inputs, "\n".join((script[:at] + script[at + end:]).split())


def _same_input(name: str, a, b, ffmpeg: Path) -> bool:
    """Equal, or for pictures and sound: equal to the eye and ear (another machine's encoder writes
    slightly different files for the same picture and voice)."""
    import base64
    import io
    import zipfile

    import numpy as np

    if a == b:
        return True
    kind = Path(name).suffix
    if kind not in (".jpg", ".ogg", ".flac", ".zip") or not (isinstance(a, str) and isinstance(b, str)):
        return False
    a, b = base64.b64decode(a), base64.b64decode(b)
    if kind == ".zip":
        def files(data: bytes) -> dict:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                return {n: z.read(n).replace(b"\r\n", b"\n") for n in z.namelist()}

        return files(a) == files(b)
    if kind == ".jpg":
        import cv2

        x, y = (cv2.imdecode(np.frombuffer(d, np.uint8), cv2.IMREAD_COLOR) for d in (a, b))
        return x is not None and y is not None and x.shape == y.shape and float(np.abs(x.astype(int) - y).mean()) < 1.0

    def sound(data: bytes) -> "np.ndarray":
        res = subprocess.run([str(ffmpeg), "-loglevel", "error", "-i", "pipe:0", "-ac", "1", "-ar", "16000",
                              "-f", "f32le", "pipe:1"],
                             input=data, capture_output=True, check=True)
        return np.frombuffer(res.stdout, np.float32)

    x, y = sound(a), sound(b)
    if not len(x) or abs(len(x) - len(y)) > 160:      # 0.01 s: the lips must fit the words
        return False
    n = min(len(x), len(y))
    # the same recording lines up with itself (measured on a real Short: 1.0); other words don't (0.0)
    return float(np.corrcoef(x[:n], y[:n])[0, 1]) > 0.9


def left_from_earlier(ref: str, script: str, work: Path, ffmpeg: Path) -> str:
    """"complete", "running" or "queued" if the notebook's last job is this same work, else "".
    Never raises: on any doubt the work is simply sent as usual."""
    folder = work / "kaggle_last_job"
    try:
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        state = _kaggle("kernels", "status", ref, timeout=120).lower()
        state = next((w for w in ("complete", "running", "queued") if w in state.rpartition("status")[2]), "")
        if not state:       # it failed, or was cancelled
            return ""
        _kaggle("kernels", "pull", ref, "-p", ".", cwd=folder, timeout=300)
        theirs, their_program = _split_inputs(next(folder.glob("*.py")).read_text(encoding="utf-8"))
        ours, our_program = _split_inputs(script)
        if their_program != our_program or theirs.keys() - IGNORED_INPUTS != ours.keys() - IGNORED_INPUTS:
            return ""
        if not all(_same_input(k, theirs[k], ours[k], ffmpeg) for k in ours.keys() - IGNORED_INPUTS):
            return ""
        return state
    except Exception as e:  # noqa: BLE001
        log.debug("couldn't look at the notebook's last job: %s", type(e).__name__)
        return ""
    finally:
        shutil.rmtree(folder, ignore_errors=True)      # it holds the inputs, a private key among them


def _take_up(ref: str, script: str, work: Path, ffmpeg: Path, result: str, dest: Path) -> bool:
    """True: an earlier try's job for this same work is there to wait for (or is finished and holds `result`)."""
    state = left_from_earlier(ref, script, work, ffmpeg)
    if state == "complete" and not (_fetch_output(ref, dest) / result).exists():
        return False
    if state:
        log.info("  an earlier try already gave Kaggle this same work (%s): %s", state,
                 "taking its result" if state == "complete" else "waiting for that job instead of queueing again")
    return bool(state)


def animate(picture_png: Path, voice_wav: Path, points, ffmpeg: Path, work: Path, out: Path,
            timeout_min: int = 40, slug: str = KERNEL_SLUG) -> Path:
    """Runs SadTalker on Kaggle for the face region and blends the animated face back into the
    full picture. Returns `out` (full-size talking video) or raises KaggleUnavailable."""
    import cv2

    if not KAGGLE.exists():
        raise KaggleUnavailable("the kaggle tool isn't installed (pip install kaggle)")
    user = username()
    t0 = time.time()
    picture = cv2.imread(str(picture_png))
    crop, box, scale = _face_crop(picture, points)
    if scale < 1:
        crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    ok, jpg = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 95])
    ogg = work / "voice_for_kaggle.ogg"
    subprocess.run([str(ffmpeg), "-y", "-loglevel", "error", "-i", str(voice_wav), "-ac", "1", "-c:a", "libopus",
                    "-b:a", "32k", str(ogg)], check=True)

    kernel = work / "kaggle_kernel"
    shutil.rmtree(kernel, ignore_errors=True)
    kernel.mkdir(parents=True)
    sadtalker = ROOT / "SadTalker"
    script = _script_with_inputs(jpg.tobytes(), ogg.read_bytes(), _code_zip(sadtalker))
    (kernel / "kaggle_sadtalker.py").write_text(script, encoding="utf-8")
    log.debug("Kaggle notebook size: %d KB", len(script) // 1024)
    (kernel / "kernel-metadata.json").write_text(json.dumps({
        "id": f"{user}/{slug}", "title": slug, "code_file": "kaggle_sadtalker.py",
        "language": "python", "kernel_type": "script", "is_private": True, "enable_gpu": True,
        "enable_internet": True, "dataset_sources": [], "competition_sources": [], "kernel_sources": [], **ENVIRONMENT}),
        encoding="utf-8")
    ref = f"{user}/{slug}"
    taken_up = _take_up(ref, script, work, ffmpeg, "talking.mp4", work)
    if not taken_up:
        log.info("  sending the face and voice to your private Kaggle notebook and starting the free GPU…")
        _kaggle("kernels", "push", "-p", ".", cwd=kernel, timeout=900)

    end = time.time() + timeout_min * 60
    last_note = 0.0
    failures: list[float] = []
    if not taken_up:
        time.sleep(30)
    while True:
        state = status(ref, failures)
        if "complete" in state:
            break
        if "error" in state or "cancel" in state:
            dest = _fetch_output(ref, work)
            raise KaggleUnavailable(f"the Kaggle run failed: {_tail(dest)}")
        if time.time() > end:
            raise KaggleUnavailable(f"the Kaggle run took longer than {timeout_min} minutes")
        if time.time() - last_note > 180:
            last_note = time.time()
            log.info("  …Kaggle GPU working (%d min so far)", (time.time() - t0) // 60)
        time.sleep(20)

    dest = _fetch_output(ref, work)
    face_video = dest / "talking.mp4"
    if not face_video.exists():
        raise KaggleUnavailable(f"the Kaggle run finished but produced no video: {_tail(dest)}")
    log.info("  face animated on Kaggle in %.1f min (%s); blending it into the full picture…",
             (time.time() - t0) / 60, _tail(dest))
    _composite(picture, face_video, box, points, ffmpeg, out)
    return out


def _composite(picture, face_video: Path, box, points, ffmpeg: Path, out: Path) -> None:
    """Pastes each animated face frame back into the full-resolution picture through a soft oval
    mask around the face, so everything outside the face stays pixel-identical to the picture."""
    import cv2
    import numpy as np

    x0, y0, side = box
    H, W = picture.shape[:2]
    (fx0, fy0), (fx1, fy1) = points.min(axis=0), points.max(axis=0)
    fw, fh = fx1 - fx0, fy1 - fy0
    mask = np.zeros((side, side), np.float32)
    centre = (int((fx0 + fx1) / 2 - x0), int((fy0 + fy1) / 2 - y0))
    cv2.ellipse(mask, centre, (int(0.72 * fw), int(0.85 * fh)), 0, 0, 360, 1.0, -1, cv2.LINE_AA)
    sigma = max(3.0, 0.07 * fw)
    mask = cv2.GaussianBlur(mask, (0, 0), sigma)[..., None]
    base = picture.astype(np.float32)
    region = base[y0:y0 + side, x0:x0 + side]

    cap = cv2.VideoCapture(str(face_video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    enc = subprocess.Popen([str(ffmpeg), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
                            "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
                            "-crf", "14", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    frame_full = picture.copy()
    try:
        while True:
            ok, face = cap.read()
            if not ok:
                break
            face = cv2.resize(face, (side, side), interpolation=cv2.INTER_CUBIC).astype(np.float32)
            frame_full[y0:y0 + side, x0:x0 + side] = np.clip(region * (1 - mask) + face * mask, 0, 255).astype(np.uint8)
            enc.stdin.write(frame_full.tobytes())
    finally:
        enc.stdin.close()
        enc.wait()
        cap.release()
    if enc.returncode != 0 or not out.exists():
        raise KaggleUnavailable("couldn't assemble the full-size talking video")


def _fetch_output(ref: str, work: Path) -> Path:
    """Downloads the notebook's output files. Kaggle can report a run complete a little before
    its files can be fetched (seen 2026-10-05: an empty download, the video there a minute
    later), so an empty result is asked for again a few times."""
    dest = work / "kaggle_output"
    for attempt in range(5):
        shutil.rmtree(dest, ignore_errors=True)
        dest.mkdir(parents=True)
        try:
            _kaggle("kernels", "output", ref, "-p", ".", "-o", cwd=dest, timeout=900)
        except KaggleUnavailable as e:
            log.debug("couldn't fetch Kaggle output: %s", e)
        if any(p.suffix != ".log" for p in dest.iterdir()):
            break
        if attempt < 4:
            time.sleep(20)
    return dest


def run_kernel(slug: str, script: str, work: Path, timeout_min: int, doing: str = "working",
               ffmpeg: Path | None = None, result: str = "") -> Path:
    """Pushes `script` as the private GPU notebook <you>/<slug>, waits for it, and returns the
    folder its /kaggle/working output was downloaded to. Raises KaggleUnavailable on failure,
    with the notebook's own error message. With `ffmpeg` and `result` (the file a finished job must
    have made), a job an earlier try left there for the same work is used instead of a new one."""
    if not KAGGLE.exists():
        raise KaggleUnavailable("the kaggle tool isn't installed (pip install kaggle)")
    user = username()
    kernel = work / f"kaggle_{slug}"
    shutil.rmtree(kernel, ignore_errors=True)
    kernel.mkdir(parents=True)
    (kernel / "script.py").write_text(script, encoding="utf-8")
    (kernel / "kernel-metadata.json").write_text(json.dumps({
        "id": f"{user}/{slug}", "title": slug, "code_file": "script.py", "language": "python",
        "kernel_type": "script", "is_private": True, "enable_gpu": True, "enable_internet": True,
        "dataset_sources": [], "competition_sources": [], "kernel_sources": [], **ENVIRONMENT}), encoding="utf-8")
    ref = f"{user}/{slug}"
    taken_up = bool(ffmpeg and result) and _take_up(ref, script, work, ffmpeg, result, work / f"kaggle_{slug}_out")
    for wait in () if taken_up else (120, 240, 300, 300, 300, 300, 0):
        # Kaggle runs at most 2 GPU notebooks at once (a story painting and a Short can overlap):
        # a third waits its turn instead of failing. Other push errors (weekly quota) stop at once.
        try:
            _kaggle("kernels", "push", "-p", ".", cwd=kernel, timeout=900)
            break
        except KaggleUnavailable as e:
            if "session count" not in str(e).lower() or not wait:
                raise
            log.info("  two Kaggle GPU notebooks are already running; waiting %d min for one to finish…", wait // 60)
            time.sleep(wait)
    t0 = time.time()
    failures, last_note = [], time.time()
    if not taken_up:
        time.sleep(30)
    while True:
        state = status(ref, failures)
        if "complete" in state:
            return _fetch_output(ref, work / f"kaggle_{slug}_out")
        if "error" in state or "cancel" in state:
            raise KaggleUnavailable(f"the Kaggle run failed: {_tail(_fetch_output(ref, work / f'kaggle_{slug}_out'))}")
        if time.time() - t0 > timeout_min * 60:
            raise KaggleUnavailable(f"the Kaggle run took longer than {timeout_min} minutes")
        if time.time() - last_note > 180:
            last_note = time.time()
            log.info("  …Kaggle GPU %s (%d min so far)", doing, (time.time() - t0) // 60)
        time.sleep(20)


def _tail(folder: Path) -> str:
    """The notebook's own error (SystemExit / exception line) if it has one, else the last
    line of the run's own log, else of Kaggle's notebook log."""
    for kl in folder.glob("*.log"):
        try:
            events = json.loads(kl.read_text(encoding="utf-8", errors="replace"))
            text = "".join(e.get("data", "") for e in events if e.get("stream_name") == "stderr")
            errors = [l for l in text.splitlines() if re.match(r"^(SystemExit|\w+(Error|Exception))\b", l.strip())]
            if errors:
                return errors[-1].strip()[:300]
        except (ValueError, AttributeError):
            continue
    ours = folder / "run_log.txt"
    if ours.exists():
        lines = [l for l in ours.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
        if lines:
            return lines[-1][:300]
    for kl in folder.glob("*.log"):
        try:
            events = json.loads(kl.read_text(encoding="utf-8", errors="replace"))
            text = "".join(e.get("data", "") for e in events if e.get("stream_name") in ("stdout", "stderr"))
            lines = [l for l in text.splitlines() if l.strip() and "Warning" not in l]
            if lines:
                return lines[-1][:300]
        except (ValueError, AttributeError):
            continue
    return "(no log)"
