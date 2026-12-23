"""The epics series (stories/epics.py): sources, story order, citations, cast, voices, pictures."""
import pytest

from stories import epics as X
from stories import script as S
from stories import writer

pytestmark = pytest.mark.skipif(not (X.E.FOLDER / "mahabharata.json").exists(), reason="source texts not here")


def test_every_story_is_in_its_chapters():
    assert X.check_stories() == []
    assert len({e[0] for e in X.STORIES}) == len(X.STORIES)


def test_epics_take_turns_and_never_repeat_until_all_are_told():
    told, epics = [], []
    for _ in range(6):
        e = X.next_story(told)
        assert e[0] not in told
        told.append(e[0]); epics.append(e[1])
    assert epics == ["mahabharata", "ramayana"] * 3


def test_citation_is_spoken_in_tamil_words():
    assert X.tamil_number(107) == "நூற்றி ஏழு" and X.tamil_number(264) == "இருநூற்றி அறுபத்தி நான்கு"
    for e in X.STORIES:
        spoken, written = X.citation(e)
        assert S._TAMIL.match(spoken), spoken
        assert ("Ganguli" in written) == (e[1] == "mahabharata")


def test_canon_people_keep_their_look_and_voice():
    st = writer.load_settings()
    voices = st["acting"]["voices"]
    data = {"cast": [{"id": "tale_1", "canon": "krishna", "kind": "man", "name": "கிருஷ்ணர்", "look": "canon"},
                     {"id": "tale_2", "canon": "other", "kind": "woman", "name": "மாதவி", "look": "a young princess in blue silk"}],
            "series_name": "untold", "hero": "tale_1", "scenes": [{"picture": "Krishna smiles at Madhavi in a palace garden at dawn",
                                                                 "characters": ["tale_1", "tale_2"], "lines": []}]}
    story = X.to_story(data, X.STORIES[0])
    k = next(t for t in story["tale_cast"] if t["id"] == "tale_1")
    assert k["look"] == X.CANON["krishna"][2]
    assert S.voice_for("tale_1", story["tale_cast"], voices, set(), story) == voices["epic_krishna"]
    assert S.voice_for("narrator", story["tale_cast"], voices, set(), story) == voices["epic_narrator"]
    assert S.voice_for("tale_2", story["tale_cast"], voices, set(), story)["voice"] == voices["tale_woman"]["voice"]
    prompt = S.picture_prompt(story["scenes"][0], "", story["tale_cast"], story["style"], story["style_scenery"])
    assert "peacock feather" in prompt and "temple murals" in prompt
    assert "storybook" not in prompt
    # the Murugan stories still paint in their own style
    assert "storybook" in S.picture_prompt(story["scenes"][0], "", story["tale_cast"])


def test_a_story_without_the_citation_or_with_unknown_people_is_rejected():
    st = writer.load_settings()
    entry = X.STORIES[0]
    scene = {"picture": "The sage Mandavya sits in meditation under a tree at dawn", "characters": ["tale_1"],
             "lines": [{"speaker": "narrator", "text": "ஒரு முனிவர் இருந்தார்."}] * 3}
    data = {"cast": [{"id": "tale_1", "canon": "other", "kind": "old_man", "name": "மாண்டவ்யர்",
                      "look": "an old sage with matted grey hair and a thin body"}],
            "hero": "tale_1", "scenes": [scene] * 27, "teasers": [], "youtube_title": "x"}
    errors = " ".join(X.validate(data, st, entry))
    assert "word for word" in errors and "youtube_title" in errors and "teasers" in errors
    data["scenes"] = [scene] * 23 + [{**scene, "lines": [{"speaker": "tale_9", "text": "யார்?"}] * 3}] * 4
    assert "not in the cast" in " ".join(X.validate(data, st, entry))


def test_thumbnail_uses_the_story_hero():
    from stories import thumbnail as T

    script = {"hero": "tale_1", "scenes": [{"characters": ["tale_1"], "lines": []}, {"characters": ["tale_2"], "lines": []}]}
    good = {"story_scene": 2, "murugan_scene": 1, "story_box": [0, 0, 1, 1], "murugan_box": [0, 0, 1, 1],
            "line1": "யமனுக்கே சாபம்", "line2": "ஏன்", "question": "அந்த சாபம் ஏன்"}
    assert T.check(good, script) == []
    assert T.check({**good, "murugan_scene": 2}, script)


def test_teasers_go_out_after_the_story():
    from datetime import datetime
    from stories import teaser

    times = teaser.slots("2027-01-08T19:00:00+05:30")
    assert [t.strftime("%a %H:%M") for t in times] == ["Sat 07:00", "Mon 07:00", "Wed 07:00"]
    assert all(t > datetime.fromisoformat("2027-01-08T19:00:00+05:30") for t in times)


def test_epics_come_every_second_friday_and_wait_for_approval():
    from datetime import datetime
    from stories import publish as P

    cfg = writer.load_settings()["youtube"]["epics"]
    assert cfg["review_first"] is True
    now = datetime(2027, 1, 6, 12, 0, tzinfo=P.IST)
    first = P.next_slot(cfg, [], now)
    assert first.strftime("%a %d") == "Fri 08" and P.next_slot(cfg, [first.isoformat()], now).strftime("%a %d") == "Fri 22"


def test_the_mix_has_sound_everywhere_and_never_clips(tmp_path):
    import numpy as np
    import soundfile as sf
    from stories import soundtrack as T

    t = np.arange(T.SR * 12) / T.SR
    voice = (0.3 * np.sin(2 * np.pi * 200 * t) * ((t % 4) < 2.5)).astype(np.float32)
    sf.write(tmp_path / "v.wav", voice, T.SR)
    scenes = [{"mood": "wrath", "ambience": "fire"}, {"mood": "silence", "ambience": "night"}]
    out = T.mix(tmp_path / "v.wav", scenes, [0, 6, 12], [("thunder", 5.0), ("riser", 1.0)], 3, tmp_path / "m.wav", [(0, 2)])
    x, _ = sf.read(out)
    assert x.shape == (len(t), 2) and np.isfinite(x).all() and 0.1 < np.abs(x).max() <= 0.98
    assert np.abs(x[int(3.0 * T.SR):int(3.5 * T.SR)]).max() > 0.005      # music between the lines


def test_near_things_move_more_than_far_ones():
    import numpy as np
    from stories import cinema as C

    W, H = 320, 180
    depth = np.zeros((202, 358), np.float32)
    depth[:, 179:] = 1
    s = C.Shot(np.zeros((202, 358, 3), np.uint8), depth, 0, 10, {"camera": "pan_left", "fx": "none"}, W, H, 1)
    assert s.shift[90, 300] > s.shift[90, 10] + 30
    assert s.draw(5.0).shape == (H, W, 3)


def test_a_composed_track_is_looped_to_length(tmp_path, monkeypatch):
    import numpy as np
    import soundfile as sf
    from stories import soundtrack as T

    monkeypatch.setattr(T, "TRACKS", tmp_path)
    x = 0.2 * np.sin(2 * np.pi * 220 * np.arange(44100 * 15) / 44100)
    sf.write(tmp_path / "awe_1.flac", np.stack([x, x], 1), 44100)
    y = T.cue("awe", 31.0, 5)
    assert y.shape == (31 * T.SR, 2) and np.isfinite(y).all()
    rms = np.sqrt((y[:, 0].reshape(31, -1) ** 2).mean(1))
    assert rms.min() > 0.04 and np.abs(y).max() <= 1       # no hole where the loop joins


def test_every_scene_is_painted_from_the_same_portraits(tmp_path, monkeypatch):
    import zipfile

    import cv2
    import numpy as np
    from stories import make

    script = {"series": "epics", "style": "STYLE", "style_scenery": "SCENERY",
              "tale_cast": [{"id": "tale_1", "name": "அ", "look": "an old sage"}, {"id": "tale_2", "name": "ஆ", "look": "a king"}],
              "scenes": [{"picture": "A sage.", "characters": ["tale_1"], "lines": []},
                         {"picture": "Both.", "characters": ["tale_1", "tale_2"], "lines": []},
                         {"picture": "A river.", "characters": [], "lines": []}]}
    sent = []

    def kaggle(slug, code, work, minutes, doing=""):
        line = next(l for l in code.splitlines() if l.startswith("JOBS = "))
        jobs = eval(line[7:].split("  # ")[0])
        sent.append(jobs)
        png = cv2.imencode(".png", np.zeros((8, 8, 3), np.uint8))[1].tobytes()
        with zipfile.ZipFile(tmp_path / "pictures.zip", "w") as z:
            for n in [f"cast_{s['id']}" for s in jobs["sheets"]] + [s["name"] for s in jobs["scenes"]]:
                z.writestr(n + ".png", png)
        (tmp_path / "run_log.txt").write_text("done")
        return tmp_path

    monkeypatch.setattr(make.kaggle_talk, "run_kernel", kaggle)
    paths = make.paint(script, tmp_path / "story", tmp_path / "work")
    assert all(p.exists() for p in paths) and [s["id"] for s in sent[0]["sheets"]] == ["tale_1", "tale_2"]
    assert sent[0]["scenes"][1]["cast"] == ["tale_1", "tale_2"] and "SCENERY" in sent[0]["scenes"][2]["prompt"]
    paths[1].unlink()                                                   # a scene painted again: the kept portraits
    make.paint(script, tmp_path / "story", tmp_path / "work")
    assert not sent[1]["sheets"] and set(sent[1]["portraits"]) == {"tale_1", "tale_2"} and len(sent[1]["scenes"]) == 1
