"""The report card of a finished epic, and the owner's yes that counts only for what was watched."""
import json
import os

import pytest

from stories import __main__ as M
from stories import check, epics, make

SOUND = """  Duration: 00:08:14.20, start: 0.000000, bitrate: 5000 kb/s
  Stream #0:0[0x1](und): Video: h264 (High) (avc1 / 0x31637661), yuv420p(tv, bt709), 1920x1080 [SAR 1:1 DAR 16:9], 30 fps
[silencedetect @ 0x1] silence_start: 101.5
[silencedetect @ 0x1] silence_end: 104 | silence_duration: 2.5
[silencedetect @ 0x1] silence_start: 492.0
    I:         -14.3 LUFS"""


@pytest.fixture
def story(tmp_path):
    entry = epics.STORIES[0]
    name, kind, look, voice = epics.CANON["yama"]
    spoken, _ = epics.citation(entry)
    line = lambda t: {"speaker": "narrator", "text": t}
    script = {"series": "epics", "epic": entry[1], "story_id": entry[0], "source_line_ta": spoken, "youtube_title": "யமன் | மகாபாரதம்",
              "tale_cast": [{"id": "tale_1", "name": name, "look": look, "canon": "yama"}],
              "scenes": [{"picture": "x", "lines": [line("வியாசரின் மகாபாரதம்.")]}, {"picture": "y", "lines": [line(spoken)]}]}
    (tmp_path / "script.json").write_text(json.dumps(script), encoding="utf-8")
    (tmp_path / "pictures").mkdir()
    for v in make.views(script):
        for end in (".png", ".depth.png"):
            (tmp_path / "pictures" / (v["name"] + end)).write_bytes(b"x")
    (tmp_path / "video.mp4").write_bytes(b"film")
    return tmp_path, script


def test_each_step_is_judged_on_its_own(story):
    folder, script = story
    assert check._people(script) == check._words(script) == check._pictures(script, folder) == check._older(script, folder) == check._title(script) == ""
    script["tale_cast"][0]["look"] = "a man in a European crown"
    assert "characters.md" in check._people(script)
    assert check._words({**script, "source_line_ta": "an old wording"}) == ""      # judged by today's citation
    script["scenes"][0]["lines"][0]["text"] = "ஒரு கதை."
    assert "which epic" in check._words(script)
    script["youtube_title"] = "அ" * 101
    assert "cut" in check._title(script)
    (folder / "pictures" / "scene_02.depth.png").unlink()
    assert "scene_02" in check._pictures(script, folder)
    os.utime(folder / "pictures" / "scene_01.png", (2e9, 2e9))
    assert "scene_01" in check._older(script, folder)


def test_the_sound_report_is_read_and_a_silent_end_is_allowed():
    s = check.read_sound(SOUND)
    assert s == {"seconds": 494.2, "size": (1920, 1080), "lufs": -14.3, "silent": [101.5, 492.0]}
    assert check._film(s) == "" and check._sound(s) == "silent for more than 2 s at 1:41"
    assert "loudness" in check._sound({**s, "lufs": -20.0})


def test_a_step_that_cannot_be_checked_fails_and_the_others_are_still_reported(story, monkeypatch):
    folder, _ = story

    def no_story(script):
        raise FileNotFoundError("no book")
    monkeypatch.setattr(check, "_story", no_story)
    rows = {r["step"]: r for r in check.report(folder, "no-such-ffmpeg")}
    assert not rows["story"]["ok"] and "no book" in rows["story"]["why"] and not rows["film"]["ok"]
    assert rows["people"]["ok"] and rows["pictures"]["ok"] and (folder / "check.json").exists()


def test_a_yes_counts_only_for_what_was_watched(story):
    folder, script = story
    (folder / "approved.json").write_text(json.dumps({"stamp": check.stamp(folder)}), encoding="utf-8")
    assert check.changed_since_approval(folder) == []
    (folder / "script.json").write_bytes(json.dumps(script, indent=1).replace("\n", "\r\n").encode())    # only the line ends
    assert check.changed_since_approval(folder) == []
    (folder / "video.mp4").write_bytes(b"another film")
    assert check.changed_since_approval(folder) == ["video.mp4"]
    (folder / "approved.json").write_text("{}", encoding="utf-8")       # an old approval, without a fingerprint
    assert check.changed_since_approval(folder) == []


@pytest.mark.parametrize("failed, changed, uploads", [("sound: too quiet", False, False), ("", True, False), ("", False, True)])
def test_only_a_sound_and_unchanged_story_is_uploaded(story, monkeypatch, failed, changed, uploads):
    folder, script = story
    (folder / "made.json").write_text('{"made_at": "2026-12-26"}', encoding="utf-8")
    (folder / "approved.json").write_text(json.dumps({"stamp": check.stamp(folder)}), encoding="utf-8")
    if changed:
        (folder / "video.mp4").write_bytes(b"another film")
    sent = []
    monkeypatch.setattr("stories.cloud_paint.ready", lambda: True)
    monkeypatch.setattr(M, "_records", lambda *a: [{"folder": folder, "script": script, "published": None}])
    monkeypatch.setattr(M, "_teasers", lambda *a: None)
    monkeypatch.setattr(M, "_failed_steps", lambda f: failed)
    monkeypatch.setattr(M.P, "publish", lambda *a: sent.append(a) or {"video_id": "x", "slot": "2027-01-08T19:00:00+05:30"})
    said = M._run("epics", True, False, {"youtube": {"epics": {"review_first": True}}}, make, RuntimeError)
    assert bool(sent) is uploads, said
    assert uploads or ("NOT uploaded" if failed else "waiting for your approval") in said


def test_a_whispered_line_is_brought_up():
    import numpy as np
    from stories import soundtrack as S

    t = np.arange(S.SR * 2) / S.SR
    tone = lambda db: (10 ** (db / 20) * np.sqrt(2) * np.sin(2 * np.pi * 200 * t)).astype(np.float32)
    gap = np.zeros(S.SR, np.float32)
    x = np.concatenate([tone(-17), gap, tone(-29), gap, tone(-17)])
    y = S.even(np.stack([x, x], 1))[:, 0]
    level = lambda a: 20 * np.log10(np.sqrt((y[int(a * S.SR):int((a + 1) * S.SR)] ** 2).mean()))
    assert abs(level(.5) + 17) < 1 and level(3.5) > -20.5 and abs(level(6.5) + 17) < 1
    assert np.abs(y).max() < 1


def test_online_the_epics_wait_until_the_painter_has_its_keys(monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setattr("stories.cloud_paint.ready", lambda: False)
    monkeypatch.setattr(M, "_records", lambda *a: [])
    assert "CLOUDFLARE_API_TOKEN" in M._run("epics", True, False, {"youtube": {"epics": {}}}, make, RuntimeError)
