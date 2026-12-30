"""The Shorts made in advance (autopilot/variety): offline, no keys."""
import json
import tomllib
from datetime import date
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from PIL import Image

from autopilot import run as run_mod
from autopilot.planner import History
from autopilot.variety import film, make, shelf
from shorts.config import load_config
from test_autopilot import _fake_world, settings  # noqa: F401 -- fixture

KINDS = {"story", "question", "problem", "temple", "old_line"}
DAY = date(2026, 12, 29)


def _kit(settings, name, kind="story", dur=30.0):
    folder = settings["paths"]["kits"] / name
    folder.mkdir(parents=True)
    for n, c in (("a", "orange"), ("b", "navy")):
        Image.new("RGB", (768, 1344), c).save(folder / f"{n}.jpg")
    words = [dict(text=w, start=1 + i, end=1.8 + i, line=0) for i, w in enumerate("முருகன் வந்தான்.".split())]
    (folder / "kit.json").write_text(json.dumps(dict(
        id=name, kind=kind, title=f"முருகன் {name}", description="d", note="n", hashtags=["#முருகன்", "#Murugan", "#Tamil"], tags=["Murugan"],
        hook="ஹூக்", tag="", shots=[["a.jpg", 0.0], ["b.jpg", 7.0]], words=words, spans=[[1, 3]], dur=dur, lines=["முருகன் வந்தான்."])),
        encoding="utf-8")
    return folder


def test_four_everyday_problems_then_one_fact(settings, tmp_path):
    h, told = History(tmp_path / "h.json"), []
    settings["variety"]["usual_between"] = 0
    for i in range(12):
        _kit(settings, f"p{i:02}", "problem")
    for i in range(3):
        _kit(settings, f"a{i}", "temple")
    for _ in range(10):
        k = shelf.next_kit(DAY, settings, h)
        told.append(shelf.load(k)["kind"])
        h.add({"date": "2026-12-28", "kit": k.name, "kind": told[-1], "video_id": k.name})
    assert told == (["problem"] * 4 + ["temple"]) * 2


def test_shelf_goes_in_order_but_not_the_same_kind_twice_running(settings, tmp_path):
    settings["variety"]["usual_between"] = 0
    h = History(tmp_path / "h.json")
    assert shelf.next_kit(DAY, settings, h) is None                       # no shelf at all
    for name, kind in (("01", "story"), ("02", "story"), ("03", "temple")):
        _kit(settings, name, kind)
    assert shelf.next_kit(DAY, settings, h).name == "01"
    h.add({"date": "2026-12-28", "kit": "01", "kind": "story"})            # a preview: not used up
    assert shelf.next_kit(DAY, settings, h).name == "01"
    h.add({"date": "2026-12-28", "kit": "01", "kind": "story", "video_id": "x"})
    assert shelf.next_kit(DAY, settings, h).name == "03" and shelf.left(settings, h) == 2
    h.add({"date": "2026-12-28", "kit": "03", "kind": "temple", "video_id": "y"})
    h.add({"date": "2026-12-28", "kit": "02", "kind": "story", "video_id": "z"})
    assert shelf.next_kit(DAY, settings, h) is None


def test_no_kit_on_a_festival_or_when_switched_off(settings, tmp_path):
    _kit(settings, "01")
    h = History(tmp_path / "h.json")
    assert shelf.next_kit(date(2026, 11, 25), settings, h) is None         # Karthigai Deepam
    settings["variety"]["enabled"] = False
    assert shelf.next_kit(DAY, settings, h) is None


def test_the_usual_short_and_the_ready_made_ones_take_turns(settings, tmp_path):
    h = History(tmp_path / "h.json")
    for n in ("01", "02"):
        _kit(settings, n, "problem")
    assert shelf.next_kit(DAY, settings, h).name == "01"
    h.add({"date": "2026-12-29", "kit": "01", "kind": "problem", "video_id": "x"})
    assert shelf.next_kit(DAY, settings, h) is None
    h.add({"date": "2026-12-31", "image": "b.png"})                         # a preview: the usual one's turn is not over
    assert shelf.next_kit(DAY, settings, h) is None
    h.add({"date": "2026-12-31", "image": "b.png", "video_id": "y"})
    assert shelf.next_kit(DAY, settings, h).name == "02"


def test_murugan_is_seen_first_and_named_in_the_title(settings, tmp_path):
    h = History(tmp_path / "h.json")
    _fake = settings["paths"]["image_folder"]
    _fake.mkdir(parents=True)
    for n in ("a.png", "b.png", "c.png"):
        Image.new("RGB", (90, 160), "gold").save(_fake / n)
    h.runs = [{"image": "a.png"}, {"opening": "b.png"}]
    assert shelf.opening(settings, h).name == "c.png"                        # never shown
    h.runs.append({"image": "c.png"})
    assert shelf.opening(settings, h).name == "a.png"                        # not shown for longest
    # he stays until the first words are said, not longer than 2.6 s; a picture left with under a second goes
    shots = [["a.jpg", 0.0], ["b.jpg", 3.0], ["c.jpg", 9.0]]
    assert film.with_opening(shots, 4.0) == [(None, 0.0), ("b.jpg", 3.0), ("c.jpg", 9.0)]
    assert film.with_opening([["a.jpg", 0.0], ["b.jpg", 7.0]], 1.0) == [(None, 0.0), ("a.jpg", 1.8), ("b.jpg", 7.0)]
    assert shelf.title(dict(id="x", kind="problem", title="முருகா, உதவு")) == "முருகா, உதவு"
    for kind in KINDS:
        assert "முருகன்" in shelf.title(dict(id="x", kind=kind, title="பையன் பேசல"))


def test_daily_run_posts_the_kit_once(settings, monkeypatch):
    st = _fake_world(monkeypatch, settings)
    _kit(settings, "01")
    monkeypatch.setattr(film, "render", lambda kit, out, work, opening=None: out.parent.mkdir(parents=True, exist_ok=True) or out.write_bytes(b"mp4"))
    rec = run_mod.run(DAY, interactive=False)
    assert rec["kit"] == "01" and rec["opening"] == "a.png" and rec["image_digest"] and rec["video_id"] == "VID123" and st["renders"] == 0 and len(st["uploads"]) == 1
    run_mod.run(DAY, interactive=False)
    assert len(st["uploads"]) == 1                                         # never twice a day


def test_a_broken_kit_gives_the_usual_short(settings, monkeypatch):
    st = _fake_world(monkeypatch, settings)
    (_kit(settings, "01") / "a.jpg").unlink()
    rec = run_mod.run(DAY, interactive=False)
    assert "kit" not in rec and rec["image"] == "b.png" and st["renders"] == 1 and len(st["uploads"]) == 1


def test_a_failed_upload_does_not_post_a_second_short(settings, monkeypatch):
    st = _fake_world(monkeypatch, settings)
    _kit(settings, "01")
    monkeypatch.setattr(film, "render", lambda kit, out, work, opening=None: out.parent.mkdir(parents=True, exist_ok=True) or out.write_bytes(b"mp4"))
    monkeypatch.setattr("autopilot.youtube.upload", lambda *a: (_ for _ in ()).throw(RuntimeError("network")))
    with pytest.raises(RuntimeError, match="network"):
        run_mod.run(DAY, interactive=False)
    assert st["renders"] == 0


def test_film_from_a_kit_is_the_right_size_length_and_loudness(settings, tmp_path):
    folder, t = _kit(settings, "01"), np.arange(48000 * 30) / 48000
    tone = .1 * np.sin(2 * np.pi * 300 * t) * (.6 + .4 * np.sin(2 * np.pi * 1.5 * t))
    sf.write(tmp_path / "s.wav", np.stack([tone, tone], 1), 48000)
    from shorts import ffmpeg

    ffmpeg.run(load_config()["paths"]["ffmpeg"], ["-i", str(tmp_path / "s.wav"), "-c:a", "aac", str(folder / "sound.m4a")])
    out = film.render(folder, tmp_path / "film.mp4", tmp_path / "work", folder / "b.jpg")    # raises unless check() is satisfied
    assert out.stat().st_size > 20_000


@pytest.mark.parametrize("path", sorted((Path(make.HERE) / "scripts").glob("*.toml")), ids=lambda p: p.stem)
def test_scripts_are_complete(path):
    s = tomllib.loads(path.read_text(encoding="utf-8"))
    s["id"] = path.stem
    assert s["kind"] in KINDS and 10 <= len(s["title"]) <= 70 and "#" not in s["title"] and s["note"]
    assert 3 <= len(s["hashtags"]) <= 5 and len(s["tags"]) >= 5
    for l in s["lines"]:
        assert l["who"] in s["cast"] and l["tone"]
        assert not any("a" <= ch.lower() <= "z" or ch.isdigit() for ch in l["text"])      # spoken: Tamil only
    chunks = {}
    for l in s["lines"]:
        chunks.setdefault(l.get("chunk", 0), set()).add(l["who"])
    assert all(len(who) <= 2 for who in chunks.values())                   # the speech model's limit
    for x in s["shots"]:
        x.get("again") or make._prompt(s, x)                                                 # raises if someone isn't in the shot's cast


def test_quoted_old_lines_are_exactly_the_sources():
    known = {l["line"] for l in json.loads((make.ROOT / "stories/sources/aathichoodi.json").read_text(encoding="utf-8"))["lines"]}
    for p in (make.HERE / "scripts").glob("*.toml"):
        s = tomllib.loads(p.read_text(encoding="utf-8"))
        if s["kind"] == "old_line":
            assert s["lines"][-1]["text"].rstrip(".") in known
