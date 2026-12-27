"""A job an earlier try left on Kaggle is used, not queued again (offline: the kaggle tool is faked)."""
import base64
import io
import json
import subprocess
import zipfile
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from PIL import Image

from shorts.config import load_config
from shorts.stages import kaggle_talk as K

FF = load_config()["paths"]["ffmpeg"]


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def _jpg(shade=120, quality=95) -> str:
    ramp = np.clip(np.linspace(0, 100, 128)[None, :, None] + shade, 0, 255).astype(np.uint8)
    b = io.BytesIO()
    Image.fromarray(np.broadcast_to(ramp, (128, 128, 3)).copy()).save(b, "JPEG", quality=quality)
    return _b64(b.getvalue())


def _ogg(tmp_path, pitch=220, seconds=2.0, noise=0.0) -> str:
    t = np.arange(int(24000 * seconds)) / 24000
    wav = .3 * np.sin(2 * np.pi * pitch * t) + noise * np.random.default_rng(1).normal(size=len(t))
    sf.write(tmp_path / "v.wav", wav, 24000)
    subprocess.run([str(FF), "-y", "-loglevel", "error", "-i", str(tmp_path / "v.wav"), "-c:a", "libopus", "-b:a", "32k", str(tmp_path / "v.ogg")], check=True)
    return _b64((tmp_path / "v.ogg").read_bytes())


def _zip(newline: bytes, when) -> str:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(zipfile.ZipInfo("sadtalker/a.py", when), b"x = 1" + newline)
    return _b64(b.getvalue())


def _script(program="run()", **inputs) -> str:
    return f"import os\nINPUTS = {json.dumps(inputs, ensure_ascii=False)}\n{program}\n"


class FakeKaggle:
    def __init__(self, state, last, output=None):
        self.states, self.last, self.output, self.pushes = [state], last, output or {}, 0

    def __call__(self, *args, cwd=None, timeout=0):
        if args[1] == "status":
            state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
            return f'me/complete-queue has status "KernelWorkerStatus.{state}"'
        if args[1] == "pull":
            (cwd / "script.py").write_text(self.last, encoding="utf-8")
        elif args[1] == "output":
            for name, data in self.output.items():
                (cwd / name).write_bytes(data)
        elif args[1] == "push":
            self.pushes += 1
            self.states, self.output = ["COMPLETE"], {"voice.zip": b"new"}
        return ""


@pytest.fixture
def world(monkeypatch, tmp_path):
    monkeypatch.setattr(K, "KAGGLE", Path(__file__))
    monkeypatch.setattr(K, "username", lambda: "me")
    monkeypatch.setattr(K.time, "sleep", lambda s: None)

    def go(kaggle, script):
        monkeypatch.setattr(K, "_kaggle", kaggle)
        return (K.run_kernel("slug", script, tmp_path, 1, ffmpeg=FF, result="voice.zip") / "voice.zip").read_bytes()

    return go


VOICE = dict(lines=["வணக்கம்."], ref_text="r", speed=1.0)


def test_a_finished_result_is_taken_whatever_the_seed(world, tmp_path):
    k = FakeKaggle("COMPLETE", _script(**VOICE, seed=1, hf_token="secret"), {"voice.zip": b"old"})
    assert world(k, _script(**VOICE, seed=2, hf_token="other")) == b"old" and k.pushes == 0
    assert not (tmp_path / "kaggle_last_job").exists()          # the key inside isn't left lying about


def test_a_job_still_in_the_queue_is_waited_for(world):
    k = FakeKaggle("QUEUED", _script(**VOICE, seed=1), {"voice.zip": b"old"})
    k.states = ["QUEUED", "QUEUED", "RUNNING", "COMPLETE"]
    assert world(k, _script(**VOICE, seed=2)) == b"old" and k.pushes == 0


@pytest.mark.parametrize("state, last, output", [
    ("COMPLETE", _script(**{**VOICE, "lines": ["நேற்று."]}, seed=1), {"voice.zip": b"old"}),     # yesterday's words
    ("COMPLETE", _script("changed()", **VOICE, seed=1), {"voice.zip": b"old"}),                  # another program
    ("COMPLETE", _script(**VOICE, seed=1), {"run_log.txt": b"x"}),                               # finished without the voice
    ("ERROR", _script(**VOICE, seed=1), {"voice.zip": b"old"}),
    ("COMPLETE", "not a script", {"voice.zip": b"old"}),
])
def test_anything_else_is_sent_anew(world, state, last, output):
    k = FakeKaggle(state, last, output)
    assert world(k, _script(**VOICE, seed=2)) == b"new" and k.pushes == 1


def test_same_picture_and_voice_from_another_machine(tmp_path):
    assert K._same_input("face.jpg", _jpg(quality=95), _jpg(quality=94), FF)
    assert not K._same_input("face.jpg", _jpg(), _jpg(shade=135), FF)
    voice = _ogg(tmp_path)
    assert K._same_input("voice.ogg", voice, _ogg(tmp_path, noise=.002), FF)
    assert not K._same_input("voice.ogg", voice, _ogg(tmp_path, pitch=260), FF)
    assert not K._same_input("voice.ogg", voice, _ogg(tmp_path, seconds=2.1), FF)
    assert K._same_input("sadtalker.zip", _zip(b"\n", (2026, 1, 1, 0, 0, 0)), _zip(b"\r\n", (2026, 2, 2, 0, 0, 0)), FF)
    assert not K._same_input("steps", 30, 32, FF)
