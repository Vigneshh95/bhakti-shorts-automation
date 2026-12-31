"""The epics series (stories/epics.py): sources, story order, citations, cast, voices, pictures."""
import json
from pathlib import Path

import numpy as np
import pytest

from stories import epics as X
from stories import script as S
from stories import writer

pytestmark = pytest.mark.skipif(not (X.E.FOLDER / "mahabharata.json").exists(), reason="source texts not here")


@pytest.fixture(autouse=True)
def no_real_cloudflare(monkeypatch):
    """Tests never spend the real free allowance; the test of the painter turns it on with a stand-in."""
    from stories import cloud_paint
    monkeypatch.setattr(cloud_paint, "ready", lambda: False)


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


def test_famous_and_little_known_stories_take_turns():
    told = ["mandavya"]
    for _ in range(12):
        told.append(X.next_story(told)[0])
    for epic in ("mahabharata", "ramayana"):
        kinds = [i in X.FAMOUS_IDS for i in told[1:] if next(e[1] for e in X.STORIES if e[0] == i) == epic]
        assert kinds == ([True, False] * 3 if epic == "mahabharata" else [False, True] * 3), (epic, told)
    assert told[1] == "ramayana_rishyasringa"                  # the first film announces it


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
                                                                 "characters": ["tale_1", "tale_2"], "lines": []}],
            "offers": [{"title": "மாதவி ஏன் காத்திருந்தாள்?"}]}
    story = X.to_story(data, X.STORIES[0])
    k = next(t for t in story["tale_cast"] if t["id"] == "tale_1")
    assert k["look"] == X.CANON["krishna"][2]
    assert S.voice_for("tale_1", story["tale_cast"], voices, set(), story) == voices["epic_krishna"]
    assert S.voice_for("narrator", story["tale_cast"], voices, set(), story) == voices["epic_narrator"]
    assert S.voice_for("tale_2", story["tale_cast"], voices, set(), story)["voice"] == voices["tale_woman"]["voice"]
    prompt = S.picture_prompt(story["scenes"][0], "", story["tale_cast"], story["style"], story["style_scenery"])
    assert "sapphire-blue skin" in prompt and "peacock feather" in prompt and "epic Indian oil painting" in prompt
    assert "storybook" not in prompt
    # the Murugan stories still paint in their own style
    assert "storybook" in S.picture_prompt(story["scenes"][0], "", story["tale_cast"])


OFFER = {"title": "யமலோகத்துக்கே சென்று நீதி கேட்ட முனிவர்!", "line1": "யமனுக்கே", "line2": "சாபம்!", "picture": 1, "answered_in_scene": 24}


def test_a_story_without_the_citation_or_with_unknown_people_is_rejected():
    st = writer.load_settings()
    entry = X.STORIES[0]
    scene = {"picture": "The sage Mandavya sits in meditation under a tree at dawn", "characters": ["tale_1"],
             "lines": [{"speaker": "narrator", "text": "ஒரு முனிவர் இருந்தார்."}] * 3}
    data = {"cast": [{"id": "tale_1", "canon": "other", "kind": "old_man", "name": "மாண்டவ்யர்",
                      "look": "an old sage with matted grey hair and a thin body"}],
            "hero": "tale_1", "scenes": [scene] * 27, "offers": [OFFER, {**OFFER, "title": "யமனுக்கே சாபம் கொடுத்த முனிவர்"}]}
    errors = " ".join(X.validate(data, st, entry))
    assert "word for word" in errors and "five offers" in errors
    assert "offer 2: the title repeats" in errors and "offer 1" not in errors.replace("offer 1: picture", "")
    assert "thumb_theme" in errors
    data["scenes"] = [scene] * 23 + [{**scene, "lines": [{"speaker": "tale_9", "text": "யார்?"}] * 3}] * 4
    assert "not in the cast" in " ".join(X.validate(data, st, entry))


def test_fixed_people_look_as_the_books_say():
    from stories import epic_sources as E

    for who, quotes in X.LOOK_BOOK.items():
        assert who in X.CANON
        for ref, words in quotes:
            if ref.startswith(("PUNE", "BARODA")):                    # the Sanskrit critical editions, on the laptop only
                verse = E.sanskrit(ref)
                assert verse is None or words in verse, (who, ref)
                continue
            epic = "mahabharata" if ref.startswith("MBH") else "ramayana"
            book, section = map(int, ref.split()[1].split("."))
            assert X.in_book(words, E.chapters(epic, book, section, section)[0]["text"]), (who, ref, words)
    look = {k: v[2] for k, v in X.CANON.items()}
    assert "blue lotus" in look["rama"] and "peacock feather" in look["krishna"]
    assert "clean-shaven" in look["bhima"] and "moustache" not in look["bhima"] and "copper" in look["vyasa"]


def test_the_guide_is_complete_and_its_people_match_the_code():
    folder = X.GUIDE.parent
    assert X.GUIDE.read_text(encoding="utf-8") == X.characters_page(), "run python -m stories.epics"
    main = (folder / "SKILL.md").read_text(encoding="utf-8")
    for page in ("sources", "characters", "music", "thumbnail", "history"):
        assert f"({page}.md)" in main and (folder / f"{page}.md").exists()
    from stories import soundtrack, thumbnail
    music, thumb = ((folder / f"{n}.md").read_text(encoding="utf-8") for n in ("music", "thumbnail"))
    assert all(c in music for c in soundtrack.CUES) and all(f"| {t} |" in thumb for t in thumbnail.THEMES)


def test_looks_and_thumbnail_moments_must_stand_in_the_chapters():
    entry, st = X.STORIES[0], writer.load_settings()
    real = " ".join(X.source_text(entry).split("\n", 1)[1].split()[20:32])
    person = {"id": "tale_1", "canon": "other", "kind": "man", "name": "அ", "look": "a tall young man with brown skin"}

    def errors(quote):
        return " ".join(X.validate({"cast": [{**person, "book_look": quote}], "thumb_pictures": [{"book_moment": quote, "picture": "x", "characters": []}]}, st, entry))
    assert "book_look" not in errors(real) and "book_moment" not in errors(real)
    invented = errors("a tall golden crown set with green stones")
    assert "book_look" in invented and "book_moment" in invented
    assert "book_moment" in errors("the king") and "book_look" not in errors("")


def test_epic_thumbnail_is_one_picture_and_few_words():
    from stories import thumbnail as T

    script = {"series": "epics", "scenes": [{"characters": ["tale_1"], "lines": []}, {"characters": [], "lines": []}]}
    good = {"scene": 1, "box": [0, 0, 1, 1], "line1": "யமனுக்கே", "line2": "சாபமா?"}
    assert T.check(good, script) == []
    assert T.check({**good, "scene": 2}, script)                      # nobody in the picture
    assert T.check({**good, "line1": "ஒரு நாள் ஒரு ஊர்"}, script)       # too many words


def test_the_writer_gets_a_new_shape_and_the_next_story_each_time(monkeypatch):
    from stories import writer as W

    seen = []

    def ask(settings, system, user, schema, *a, **k):
        seen.append(system)
        raise RuntimeError("stop")
    monkeypatch.setattr(W, "ask", ask)
    first, second = X.STORIES[0][0], X.next_story([X.STORIES[0][0]])
    for told in ([], [first]):
        with pytest.raises(RuntimeError, match="stop"):
            X.write(W.load_settings(), told)
    assert X.SHAPES[0] in seen[0] and X.SHAPES[1] in seen[1]
    assert second[5] in seen[0]                                        # the end points to the story that comes next


def test_the_short_goes_out_the_morning_after_the_film():
    from stories import teaser

    assert teaser.slot("2027-01-08T19:00:00+05:30").strftime("%a %d %H:%M") == "Sat 09 07:00"


def test_the_short_stops_before_the_answer_and_is_a_film_of_its_own():
    from stories import teaser as T

    film = {"tale_cast": [{"id": "tale_1", "name": "முனிவர்", "look": "an old sage"}], "places": [], "style": "x, wide 16:9 composition", "style_scenery": "y",
            "scenes": [{"place": "hut", "time": "dusk", "lines": [{"speaker": "narrator", "text": "அ"}], "shots": []}]}
    line = lambda who, text: {"speaker": who, "text": text}
    scene = {"place": "hut", "time": "dusk", "picture": "The old sage stands large in front of the hut and looks at us.", "characters": ["tale_1"],
             "lines": [line("narrator", "செய்யாத குற்றத்துக்கு அவருக்குத் தண்டனை கிடைத்தது.")]}
    good = {"hook_ta": "ஏன் இந்த மௌனம்?", "title": "செய்யாத குற்றத்துக்கு தண்டனையா?",
            "scenes": [scene] * 4 + [{**scene, "lines": [line("tale_1", "நான் செய்த பாவம் என்ன? சொல்!")]}, {**scene, "lines": [line("narrator", "யமன் என்ன சொன்னார்?")]}]}
    assert T.validate(good, film) == []
    bad = " ".join(T.validate({**good, "title": "#Shorts", "scenes": [{**scene, "place": "sea"}] * 5}, film))
    assert all(w in bad for w in ("open question", "spoken by a person", "painted places", "title"))
    made = T.to_script(good, film)
    assert made["vertical"] and "9:16" in made["style"] and made["tale_cast"] == film["tale_cast"] and made["scenes"][0]["shots"] == []


def test_the_owner_releases_a_film_from_the_phone(tmp_path):
    import json

    from stories import publish as P

    folder = tmp_path / "epics-2027-01-02"
    folder.mkdir()

    def after(items):
        (folder / "published.json").write_text(json.dumps({"video_id": "x", "slot": "2027-01-08T19:00:00+05:30", "waiting": True}), encoding="utf-8")

        class YT:
            videos = lambda self: self
            list = lambda self, **k: self
            execute = lambda self: {"items": items}
        return P.refresh(folder, {}, yt=YT())
    assert after([{"status": {"privacyStatus": "private"}, "snippet": {}}])["waiting"]
    dated = after([{"status": {"privacyStatus": "private", "publishAt": "2027-01-15T13:30:00Z"}, "snippet": {}}])
    assert not dated["waiting"] and dated["slot"] == "2027-01-15T19:00:00+05:30"
    assert after([])["rejected"]


def test_no_epic_picture_goes_on_unseen_and_a_hopeless_one_becomes_its_empty_place(tmp_path, monkeypatch):
    from PIL import Image
    from stories import make

    story = tmp_path / "s"
    (story / "places").mkdir(parents=True)
    Image.new("RGB", (16, 9), "green").save(story / "places" / "hut_dusk.png")
    script = {"series": "epics", "tale_cast": [], "scenes": [{"place": "hut", "time": "dusk", "picture": "p", "characters": [], "lines": []}] * 2}
    painted = []

    def paint(script, folder, work, attempt=0):
        out = []
        for n in ("scene_01", "scene_02"):
            p = folder / "pictures" / f"{n}.png"
            p.parent.mkdir(exist_ok=True)
            if not p.exists():
                painted.append(n)
                Image.new("RGB", (16, 9), "red").save(p)
            out.append(p)
        return out
    monkeypatch.setattr(make, "paint", paint)
    monkeypatch.setattr(make, "check_pictures", lambda s, p, st, only: {n: {"issue": "three legs", "fix": "two legs"} for n in only if n == "scene_02"})
    make._approved_pictures(script, story, tmp_path, {})
    assert painted.count("scene_01") == 1 and painted.count("scene_02") == make.ROUNDS
    assert Image.open(story / "pictures" / "scene_02.png").getpixel((0, 0)) == (0, 128, 0) and script["empty_places"] == ["scene_02"]
    monkeypatch.undo()
    monkeypatch.setattr(writer, "ask", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no quota")))
    with pytest.raises(make.PicturesWait):
        make.check_pictures(script, [story / "pictures" / "scene_01.png", story / "pictures" / "scene_02.png"], {}, only={"scene_01"})


def test_an_answer_the_picture_reader_left_out_is_not_a_yes(tmp_path, monkeypatch):
    from PIL import Image
    from stories import make

    (tmp_path / "pictures").mkdir()
    paths = []
    for n in ("scene_01", "scene_02", "thumb_a"):
        paths.append(tmp_path / "pictures" / f"{n}.png")
        Image.new("RGB", (32, 18)).save(paths[-1])
    scene = {"picture": "p", "characters": [], "lines": []}
    script = {"series": "epics", "tale_cast": [], "scenes": [scene, scene], "thumb_pictures": [{"name": "thumb_a", "picture": "a king", "characters": []}]}
    monkeypatch.setattr(writer, "ask", lambda *a, **k: {"images": [{"label": "Image scene_01:", "ok": False, "issue": "three legs", "fix": "two"},
                                                                  {"label": "thumb_a", "ok": False, "issue": "six fingers", "fix": "five"}]})
    got = make.check_pictures(script, paths, {}, only={"scene_01", "scene_02", "thumb_a"})
    assert got["scene_01"]["issue"] == "three legs" and got["scene_02"]["unseen"] and got["thumb_a"]["fix"] == "five"
    monkeypatch.setattr(make, "paint", lambda *a, **k: paths[:2])
    monkeypatch.setattr(writer, "ask", lambda *a, **k: {"images": []})
    with pytest.raises(make.PicturesWait):                 # and it never asks for ever
        make._approved_pictures(script, tmp_path, tmp_path, {})


def test_no_picture_is_painted_from_the_wrong_people(tmp_path, monkeypatch):
    from PIL import Image
    from stories import cloud_paint

    def fake(prompt, images, size, seed):
        if "king" in prompt:
            raise RuntimeError("refused")
        return Image.new("RGB", size)
    monkeypatch.setattr(cloud_paint, "picture", fake)
    cloud_paint.cast_and_scenes({"sheets": [{"id": "a", "prompt": "king"}, {"id": "b", "prompt": "sage"}], "portraits": {},
                                 "plates": [{"id": "hut_day", "from": "", "prompt": "hut"}, {"id": "hall_dusk", "from": "hall_day", "prompt": "x"}],
                                 "scenes": [{"name": "one", "prompt": "1", "cast": ["a", "b"], "seed": 1}, {"name": "two", "prompt": "2", "cast": ["b"], "place": "hut_day", "head": "b", "seed": 1},
                                            {"name": "three", "prompt": "3", "cast": [], "place": "hall_dusk", "seed": 1}]}, tmp_path)
    assert {p.stem for p in tmp_path.glob("*.png")} == {"cast_b", "place_hut_day", "two"}


def test_a_failed_film_is_mended_and_never_stops_the_series(tmp_path):
    from stories import __main__ as M
    from stories import check, make

    f = tmp_path / "epics-2026-12-29"
    (f / "pictures").mkdir(parents=True)
    (f / "video.mp4").write_bytes(b"x")
    script = {"offers": [1], "thumbnail": {"line1": "a", "review": {"true": True, "points": 5.0, "faults": ["dull"]}}, "thumb_pictures": [{"name": "thumb_a"}],
              "empty_places": ["scene_03"]}
    assert "5.0 of 10" in check._worth(script, f)
    for turn in (1, 2, 3):
        (f / "script.json").write_text(json.dumps(script), encoding="utf-8")
        (f / "made.json").write_text('{"made_at": "2026-12-31"}', encoding="utf-8")
        (f / "pictures" / "thumb_a.png").write_bytes(b"x")
        assert M._made(f)
        said = M._card_failed("epics", f, "thumbnail: only 5.0", make)
        if turn < 3:
            now = json.loads((f / "script.json").read_text(encoding="utf-8"))
            assert not M._made(f) and (f / "made.json").exists()          # deleted, sync would bring the old one back
            assert "thumbnail" not in now and "dull" in now["offer_faults"] and not (f / "pictures" / "thumb_a.png").exists()
    assert "set aside" in said and json.loads((f / "published.json").read_text(encoding="utf-8"))["rejected"]
    (f / "published.json").unlink()
    assert not check._worth(script, f)              # the third time a fair one is enough...
    script["thumbnail"]["review"]["true"] = False
    assert "promises" in check._worth(script, f)    # ...an untrue one never


def test_a_small_model_never_writes_or_judges_an_epic(monkeypatch):
    tried = []

    def complete(model, *a, **k):
        tried.append(model)
        raise writer.ProviderError("used up")
    monkeypatch.setattr(writer.gemini, "complete_json", complete)
    with pytest.raises(writer.GoodModelsUsedUp):
        writer.ask({"models": {"gemini_text": "big", "gemini_text_fallback": ["big2", "small-lite"]}}, "", "", {}, good=True)
    assert tried == ["big", "big2"]


def test_the_alarm_rings_two_days_before_a_missing_film():
    import sys
    from datetime import datetime
    sys.path.insert(0, "ci")
    import health

    at = lambda s: datetime.fromisoformat(s + "T19:00:00+05:30")
    assert health.film_due(at("2026-12-26")) == at("2027-01-08") and health.film_due(at("2027-01-08")) == at("2027-01-15")


def test_the_camera_never_repeats_itself_and_mist_lies_flat():
    from stories import cinema

    moves = cinema.vary(["push_in"] * 50, ["mystery", "peace", "wrath", "silence", "sorrow"] * 10)
    assert moves.count("push_in") <= 23 and all(len(set(moves[i:i + 3])) > 1 for i in range(48)) and set(moves) <= set(cinema.CAMERAS)
    sheet = cinema._mist(np.random.default_rng(1), 1920, 1080).astype(float)
    down, across = np.abs(np.diff(sheet[100:], axis=0)).mean() / 4, np.abs(np.diff(sheet[100:], axis=1)).mean() / 2      # per point of the screen
    assert down > 1.5 * across


def test_peaks_leave_room_for_an_even_loudness():
    from stories import soundtrack as T

    x = np.full((T.SR, 2), .1, np.float32)
    x[20000:20030] = .95
    y = T.limit(x, .43)
    assert np.abs(y).max() <= .431 and np.allclose(y[:19000], x[:19000]) and np.allclose(y[21500:], x[21500:])


def test_chapters_are_what_youtube_accepts():
    from stories import publish as P

    starts = [0, 12, 30, 34, 90, 200, 400]
    names = lambda *n: {"chapters": [{"scene": s, "name_ta": "அ"} for s in n]}
    assert P.chapters(names(1, 3, 4, 5, 6), starts) == ["0:00 அ", "0:30 அ", "1:30 அ", "3:20 அ", ""]
    assert P.chapters(names(1, 6), starts) == [] and P.chapters(names(1, 3, 5), []) == []


def test_better_offers_are_asked_with_the_viewers_reasons():
    seen = []

    def ask(system, user, schema, images):
        seen.append((system, user))
        return {"offers": [OFFER, {**OFFER, "answered_in_scene": 1}, OFFER]}
    script = {"epic": "mahabharata", "scenes": [{"lines": [{"text": "அ"}]}] * 25, "thumb_pictures": [{"picture": "p"}], "offer_faults": ["dull words"]}
    got = X.new_offers(script, ask)
    assert len(got) == 3 and got[0]["youtube_title"] and "dull words" in seen[0][1] and "{" not in seen[0][0]


def test_epics_come_every_friday_by_themselves():
    from datetime import datetime
    from stories import publish as P

    cfg = writer.load_settings()["youtube"]["epics"]
    assert cfg["review_first"] is False
    now = datetime(2027, 1, 6, 12, 0, tzinfo=P.IST)
    first = P.next_slot(cfg, [], now)
    assert first.strftime("%a %d") == "Fri 08" and P.next_slot(cfg, [first.isoformat()], now).strftime("%a %d") == "Fri 15"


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
    img = np.repeat(np.linspace(0, 250, 358).astype(np.uint8)[None, :, None], 202, 0).repeat(3, 2)   # brightness = place
    s = C.Shot(img, depth, 0, 10, {"camera": "pan_left", "fx": "none"}, W, H, 1)
    a, b = s.draw(.5).astype(int), s.draw(9.5).astype(int)
    assert a.shape == (H, W, 3)
    moved = abs(a - b)[90, :, 0]
    assert moved[280] > moved[60] + 15        # near (right half) slides much further than far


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


def test_every_line_of_the_short_brings_a_new_view():
    from stories import cinema

    scene = {"lines": [{"speaker": "narrator"}, {"speaker": "narrator"}]}
    assert len(cinema.plan_cuts(scene, 0, 6, [0, 3], {})) == 1
    assert [round(c[0], 2) for c in cinema.plan_cuts(scene, 0, 6, [0, 3], {}, quick=True)] == [0, 2.85]


def test_the_camera_cuts_to_the_speaker_as_lines_begin():
    from stories import cinema

    scene = {"lines": [{"speaker": "narrator"}, {"speaker": "tale_1"}, {"speaker": "narrator"}, {"speaker": "narrator"}]}
    seen = {"people": [{"who": "tale_1", "box": [.4, .1, .5, .35]}]}
    cuts = cinema.plan_cuts(scene, 10, 32, [10.5, 16, 22, 30], seen)
    assert [round(c[0], 2) for c in cuts] == [10, 15.85, 21.85]         # not in the last seconds of the scene
    assert cuts[0][1] is None and cuts[1][1][2] >= 1.25 and cuts[2][1] is None
    assert cinema.plan_cuts(scene, 10, 32, [10.5, 16, 22, 30], {}) == [(10, None)]


def test_painted_fire_moves_and_people_do_not():
    import numpy as np
    from stories import cinema

    img = np.zeros((400, 700, 3), np.uint8)
    img[:] = (250, 150, 30)                                            # everything is fire-coloured
    mask = cinema.flame_mask(img, [(0, 0, 1, 1)], [(.45, .2, .55, .4)])
    assert mask[200, 40] > .9 and mask[300, 350] < .05
    assert cinema.flame_mask(img, []) is None


def test_long_captions_are_split():
    from shorts.stages.audio import TimedWord
    from shorts.stages.captions import chunk_words
    import inspect

    fields = [n for n in inspect.signature(TimedWord).parameters]
    words = [TimedWord(**{f: {"text": "அ" * 15, "start": i, "end": i + 1, "line": 0}.get(f, 0) for f in fields}) for i in range(6)]
    assert [len(c.words) for c in chunk_words(words, 6, 56)] == [3, 3] and len(chunk_words(words, 6)) == 1


def test_a_wrong_word_in_a_recording_is_noticed():
    from stories.audit import wrong_words

    names = ["மாண்டவ்யர்", "யமதர்மன்"]
    line = "தர்மராஜனே! நீ எனக்குச் செய்தது நீதியா? யமன் செய்த பிழைதான் என்ன?"
    assert "மாண்டவ்யர்" in wrong_words(line, "மண்டவரே நீ எனக்கு செய்தது நீதியா எவன் செய்த பிழை தான் என்ன", names)
    assert wrong_words(line, "தர்மராஜனே நீ எனக்கு செய்தது நீதியா எமன் செய்த பிழைதான் என்ன", names) == ""
    assert "not heard" in wrong_words(line, "தர்மராஜனே நீ எனக்கு", names)


def _placed():
    line = lambda t: {"speaker": "narrator", "text": t}
    return {"series": "epics", "style": "STYLE", "style_scenery": "SCENERY", "tale_cast": [{"id": "tale_1", "name": "அ", "look": "an old sage"}],
            "places": [{"id": "tree", "look": "a huge banyan tree before a mud hut"}],
            "scenes": [{"picture": "The sage sits.", "characters": ["tale_1"], "place": "tree", "time": "morning", "hit": "drum", "hit_line": 3,
                        "lines": [line("ஒன்று"), line("இரண்டு"), line("மூன்று")],
                        "shots": [{"line": 3, "picture": "Close-up of his face.", "characters": ["tale_1"], "camera": "push_in"}]},
                       {"picture": "The empty place.", "characters": [], "place": "tree", "time": "night", "lines": [line("நான்கு")]}]}


def test_every_picture_of_a_place_is_painted_from_the_same_empty_place(tmp_path):
    from stories import make

    script = _placed()
    shown = make.views(script)
    assert [v["name"] for v in shown] == ["scene_01", "scene_01b", "scene_02"]
    assert [len(v["lines"]) for v in shown] == [2, 1, 1]
    assert (shown[0]["hit"], shown[1]["hit"], shown[1]["hit_line"]) == ("none", "drum", 1)      # the stroke stays with its line
    todo, have = make._plates(script, shown, tmp_path)
    assert [(p["id"], p["from"]) for p in todo] == [("tree_morning", ""), ("tree_night", "tree_morning")] and not have
    close = make._cast_scene_prompt(shown[1], {"tale_1": "an old sage"}, script)
    assert "banyan" in close and "image 2" in close and "morning" in close       # a close-up too knows where it is


def test_the_same_place_is_cut_and_a_new_place_melts_in():
    import numpy as np

    from shorts.stages import visuals

    class Seg:
        def __init__(self, a, b, v, hard):
            self.start, self.end, self.v, self.hard = a, b, v, hard

        def draw(self, t):
            return np.full((4, 4, 3), self.v, np.uint8)

    for hard, middle in ((True, {0, 200}), (False, None)):
        got = {int(f[0, 0, 0]) for _, f in visuals.frames([Seg(0, 1, 0, False), Seg(1, 2, 200, hard)], 4, 4, 10, 2, {"duration_s": .8})}
        assert (got == middle) if hard else len(got) > 2


def test_music_follows_the_event_and_stops_at_a_line():
    from stories import soundtrack as T

    scenes = [{"mood": "tension", "music": [{"line": 1, "cue": "chase"}]}, {"mood": "tension", "music": [{"line": 1, "cue": "chase"}, {"line": 2, "cue": "none"}]},
              {"mood": "wrath", "music": [{"line": 1, "cue": "curse"}]}]
    got = T.by_event(scenes, [0, 10, 20, 30], [[0.5, 5], [10.5, 15], [20.5]])
    assert [(c, round(a, 1), round(b, 1)) for c, _, a, b in got] == [("chase", 0, 14.8), ("none", 14.8, 20), ("curse", 20, 30)]
    assert T.by_event([{"mood": "awe"}], [0, 5], [[0]]) is None       # older scripts keep their moods


def test_pillars_stay_straight_and_open_country_keeps_its_depth():
    import numpy as np
    from stories import cinema as C
    depth = np.zeros((768, 1344), np.float32)
    depth[300:500, :] = 1                                   # someone's arm in front of everything behind it
    hall = np.full((768, 1344, 3), 40, np.uint8)
    for x in range(100, 1300, 200):
        hall[:, x:x + 60] = 200
    plain = np.full((768, 1344, 3), 40, np.uint8)
    assert np.ptp(C.calm(hall, depth)) < .5 < np.ptp(C.calm(plain, depth))
    assert C.calm(hall, None) is None


def _verdict(n, score, **no):
    return {"number": n, "first_second": "x", "click": True, "clear": True, "who": True, "adds": True, "true": True, "fits": True, "faults": [], "score": score, **no}


def test_the_title_and_thumbnail_a_strict_viewer_would_tap_are_kept(tmp_path, monkeypatch):
    from PIL import Image
    from stories import thumbnail as T

    ideas, drawn = [], []
    (tmp_path / "pictures").mkdir()
    for n in "abc":
        Image.new("RGB", (1344, 768), "red").save(tmp_path / "pictures" / f"thumb_{n}.png")
        ideas.append({"name": f"thumb_{n}", "picture": n, "characters": ["tale_1"]})

    def draw(out, picture, box, line1, line2, ffmpeg, badge, look):
        drawn.append((picture.stem, look))
        Image.new("RGB", T.SIZE).save(out)
        return out
    monkeypatch.setattr(T, "make_epic", draw)

    def ask(system, user, schema, images):
        if system == T.FRAME_SYSTEM:
            return {"pictures": [{"number": 2, "box": [0.1, 0, 0.9, 0.9]}]}
        assert "title: இரண்டு" in user and "STORY" in user and any(l.startswith("STANDARD") for l, _ in images)
        # the highest number is not believed: that viewer would not tap it, and its promise is false
        return {"best": 2, "drafts": [_verdict(1, 9, true=False), _verdict(2, 7), _verdict(3, 8, click=False)]}

    offers = [{**OFFER, "youtube_title": t, "picture": k} for k, t in enumerate(("ஒன்று", "இரண்டு", "மூன்று"), 1)]
    script = {"series": "epics", "epic": "ramayana", "title_ta": "x", "youtube_title": "ஒன்று", "thumb_theme": "storm",
              "scenes": [{"lines": [{"text": "அ"}]}], "thumb_pictures": ideas, "offers": offers}
    T.for_story(tmp_path, script, [], ask, Path("ffmpeg"))
    assert script["youtube_title"] == "இரண்டு" and script["thumbnail"]["picture"] == "thumb_b"
    assert drawn[-1] == ("thumb_b", T.THEMES["storm"]) and script["thumbnail"]["box"][0] == 0.1
    assert not list(tmp_path.glob("thumbnail_draft*"))

    def silent(*a):
        raise RuntimeError("no quota")
    del script["thumbnail"]
    with pytest.raises(RuntimeError):                                  # it publishes itself: never without a verdict (it waits a day)
        T.for_story(tmp_path, script, [], silent, Path("ffmpeg"))
    assert "thumbnail" not in script and not list(tmp_path.glob("thumbnail_draft*"))
    assert script["test_titles"] == ["இரண்டு", "மூன்று"] and (tmp_path / "test_2.jpg").exists()      # for "Test & compare"; never the untrue one


def test_every_thumbnail_theme_is_readable():
    from stories import thumbnail as T

    def light(c):
        return sum(w * ((v / 255) / 12.92 if v <= 10 else ((v / 255 + .055) / 1.055) ** 2.4) for w, v in zip((.2126, .7152, .0722), c))
    for name, t in T.THEMES.items():
        assert t["for"] and t["light"], name
        for band in t["band"]:
            for ink in ((255, 255, 255), *t["word"]):
                assert (light(ink) + .05) / (light(band) + .05) >= 3, (name, band, ink)      # large letters: WCAG AA


def test_titles_say_more_than_the_thumbnail_and_fit_youtube():
    from stories import thumbnail as T

    assert T.same_thought("யமனுக்கே சாபம் கொடுத்த முனிவர்", "யமனுக்கே சாபம்!")
    assert not T.same_thought(OFFER["title"], "யமனுக்கே சாபம்!")
    assert all(len(X.youtube_title("அ" * X.TITLE_MAX, e)) <= 100 for e in X.EPIC_EN)


def test_a_black_strip_at_the_foot_of_a_thumbnail_picture_is_cut_off():
    from PIL import Image
    from stories import thumbnail as T

    im = Image.new("RGB", (1280, 720), "orange")
    assert T._without_black_foot(im).size == (1280, 720)
    im.paste("black", (0, 600, 1280, 720))
    assert 570 <= T._without_black_foot(im).height <= 600


def test_pictures_are_painted_on_cloudflare_and_the_rest_on_kaggle(tmp_path, monkeypatch):
    from PIL import Image
    from stories import cloud_paint, make

    calls = []

    def fake(prompt, images, size, seed):
        calls.append(len(images))
        if "second" in prompt:
            raise RuntimeError("Cloudflare did not paint: 500")
        return Image.new("RGB", size, "red")
    monkeypatch.setattr(cloud_paint, "ready", lambda: True)
    monkeypatch.setattr(cloud_paint, "picture", fake)
    kaggle = []

    def run(slug, code, *a, **k):
        kaggle.append(code)
        raise RuntimeError("stop here")
    monkeypatch.setattr(make.kaggle_talk, "run_kernel", run)
    scene = {"characters": ["tale_1"], "lines": [{"text": "x"}]}
    script = {"tale_cast": [{"id": "tale_1", "look": "an old man"}], "style": "Oil.", "style_scenery": "Oil.",
              "scenes": [{**scene, "picture": "Close-up: the first"}, {**scene, "picture": "the second"}]}
    for todo in ({"scene_01": 1, "scene_02": 2}, {"scene_02": 2}, {"scene_02": 2}):      # Cloudflare's allowance renews daily: Kaggle only after three days
        with pytest.raises(make.PicturesWait):
            make._paint_cast(script, todo, tmp_path, tmp_path, 1)
    assert not kaggle and len(calls) == 5                   # what is painted is not painted again
    waits = tmp_path / "pictures" / ".waits"
    assert len(waits.read_text().split()) == 1              # three runs on one day share one allowance: one day of waiting
    waits.write_text("2026-12-01 2026-12-02 2026-12-03")
    with pytest.raises(RuntimeError, match="stop here"):
        make._paint_cast(script, {"scene_02": 2}, tmp_path, tmp_path, 1)
    assert (tmp_path / "pictures" / "scene_01.png").exists() and (tmp_path / "cast" / "tale_1.png").exists()
    assert calls[0] == 0 and calls[1] == 2 and set(calls[-3:]) == {1}      # the portrait once; the close-up with it and its head, closer; the wide scene with it alone
    assert "the second" in kaggle[0] and "the first" not in kaggle[0]


def test_the_larger_head_goes_only_with_close_ups_of_one_person():
    from stories import make

    script = {"tale_cast": [{"id": "a"}, {"id": "b"}, {"id": "g", "kind": "group"}]}
    looks = {"a": "a king", "b": "a sage", "g": "three robbers"}
    def head(picture, *who):
        return make._with_head({"picture": picture, "characters": list(who)}, looks, script)
    assert head("Close-up of the king's face", "a") and head("Very close portrait: only the king's face", "a")
    assert not head("The king sits on his throne, seen from the waist up, one hand raised", "a")
    assert not head("Close-up of the king and the sage", "a", "b") and not head("Close-up of the robbers", "g")


def test_a_third_leg_is_looked_for_in_the_enlarged_lower_half(tmp_path, monkeypatch):
    from PIL import Image
    from stories import make

    (tmp_path / "pictures").mkdir()
    scenes, paths = [], []
    for i, (picture, who) in enumerate([("Three robbers run", ["r"]), ("Two men walk", ["r"]), ("Close-up of a robber", ["r"]), ("An empty path", [])], 1):
        scenes.append({"picture": picture, "characters": who, "lines": []})
        paths.append(tmp_path / "pictures" / f"scene_{i:02}.png")
        Image.new("RGB", (64, 36)).save(paths[-1])
    asked = []

    def ask(settings, system, user, schema, images=None, good=False):
        asked.append([n for n, _ in images])
        assert good
        if system is make.FEET_SYSTEM:
            return {"images": [{"label": "scene_01", "feet": [], "fault": "an extra leg on the last man"}, {"label": "scene_02", "feet": [], "fault": "None."}]}
        return {"images": [{"label": p.stem, "ok": True, "issue": "", "fix": ""} for p in paths]}
    monkeypatch.setattr(writer, "ask", ask)
    script = {"series": "epics", "tale_cast": [{"id": "r", "look": "a robber"}], "scenes": scenes, "style": "Oil.", "style_scenery": "Oil."}
    got = make.check_pictures(script, paths, {}, only={p.stem for p in paths})
    assert asked[1] == ["scene_01", "scene_02"]                 # only pictures that show people with their feet, in one request
    assert list(got) == ["scene_01"] and "two legs" in got["scene_01"]["fix"]


def test_a_refused_draft_is_mended_and_not_begun_again(tmp_path, monkeypatch):
    assert X.tamil_letters("விடியலில் \u0d05\u0d35\u0d7b ஓடினான்.") == "விடியலில் அவன் ஓடினான்."

    entry = X.next_story([])
    data = {"cast": [], "scenes": [{"lines": [{"text": "\u0d05\u0d35\u0d7b"}]}], "offers": []}
    asked, faults = [], iter([["too few pictures"], []])
    monkeypatch.setattr(X, "validate", lambda *a: next(faults, []))
    monkeypatch.setattr(X, "to_story", lambda d, e: d)

    def ask(settings, system, user, schema, *a, **k):
        asked.append((system, user))
        if schema is X.S.REVIEW_SCHEMA:
            return {"ok": len(asked) > 4, "issues": ["scene 5 tells the end"]}
        if len(asked) == 4:
            raise writer.GoodModelsUsedUp("tomorrow")
        return json.loads(json.dumps(data))
    monkeypatch.setattr(writer, "ask", ask)
    keep, settings = tmp_path / "refused_draft.json", writer.load_settings()
    with pytest.raises(writer.GoodModelsUsedUp):
        X.write(settings, [], keep)
    assert "too few pictures" in asked[1][1] and "about the NEXT film" in asked[2][0]        # the reviewer knows the last line is a teaser
    assert json.loads(keep.read_text(encoding="utf-8"))["story_id"] == entry[0]
    assert X.write(settings, [], keep)["scenes"][0]["lines"][0]["text"] == "அவன்"
    assert "scene 5 tells the end" in asked[4][1]              # the next day goes on from there
    assert "MEND the previous answer" in asked[4][1]            # one fault costs one line, not a new script
    before = asked[4][1].split("Earlier drafts were refused for these")[1]
    assert "too few pictures" in before and "scene 5 tells the end" not in before.split("\nMEND")[0]


def test_three_good_offers_of_five_are_enough():
    good = {"title": "ஒரு முனிவர் கால் வைத்ததும் என்ன நடந்தது?", "line1": "யமனுக்கே", "line2": "சாபம்!", "answered_in_scene": 1, "picture": 1}
    assert not [e for e in X.offer_errors([good] * 3, 1, 1)]
    data = {"offers": [good, {**good, "title": "x"}, good, {**good, "picture": 9}, good], "scenes": [{}], "thumb_pictures": [{}]}
    X._tidy(data, "")
    assert data["offers"] == [good] * 3


def test_the_first_films_slow_parts_would_be_sent_back():
    """Its viewers left at 3:15 on average: the promised meeting came after 70%, and scene 12 asked whether the story was over."""
    line = lambda text, who="narrator": {"speaker": who, "text": text}
    scenes = [{"lines": [line("அ" * 40)] * 3} for _ in range(27)]
    scenes[13] = {"lines": [line("அ" * 80), line("நீங்கள் மன்னிப்பீர்களா?")]}
    good = {"scenes": scenes, "first_blow_scene": 8, "promise_scene": 16, "ask_scene": 14}
    assert X.pace_errors(good) == []
    assert "70%" not in " ".join(X.pace_errors(good)) and "promises" in " ".join(X.pace_errors({**good, "promise_scene": 21}))
    assert "first great blow" in " ".join(X.pace_errors({**good, "first_blow_scene": 11}))
    assert "hook does not count" in " ".join(X.pace_errors({**good, "first_blow_scene": 1}))
    assert "ask_scene" in " ".join(X.pace_errors({**good, "ask_scene": 10}))
    ending = [*scenes[:11], {"lines": [line("கழுமரத்தில் முனிவர். அவர் கதை... இங்கே முடிந்ததா?")]}, *scenes[12:]]
    assert "end of the film" in " ".join(X.pace_errors({**good, "scenes": ending}))
    assert {"first_blow_scene", "promise_scene", "ask_scene"} <= set(X.SCHEMA["required"]) and X.TITLE_MAX <= 52


def test_a_long_rest_is_shortened_and_the_words_keep_their_places(tmp_path):
    import numpy as np
    import soundfile as sf
    from shorts.config import load_config
    from stories import make as M

    sr = 24000
    tone = lambda s: (np.sin(np.arange(int(s * sr)) * .06) * .3).astype("float32")
    sf.write(tmp_path / "a.wav", np.concatenate([tone(1), np.zeros(2 * sr, "float32"), tone(1), np.zeros(sr * 3 // 10, "float32"), tone(1)]), sr)
    line = M.LineAudio("அ ஆ இ", tmp_path / "a.wav", sr, 5.3, [M.Word("அ", 0, 1), M.Word("ஆ", 3, 4), M.Word("இ", 4.3, 5.3)])
    got = M._quicker(line, load_config()["paths"]["ffmpeg"], M.Cache(tmp_path / "cache"))
    rest = M.REST_S + (2 - M.REST_S) * M.REST_KEEP
    assert abs(got.duration - (3.3 + rest) / M.EPIC_PACE) < .06                          # the short rest stays whole
    assert abs(got.words[1].start - (1 + rest) / M.EPIC_PACE) < .03 and got.words[2].end <= got.duration
    wav, _ = sf.read(got.wav_path)
    a = int(got.words[1].start * sr)
    assert abs(wav[a + 1200:a + 4800]).max() > .2 and abs(wav[a - 6000:a - 1500]).max() < .01      # the voice begins where the word does
    asked = M.LineAudio("அ? ஆ இ", line.wav_path, sr, 5.3, [M.Word("அ?", 0, 1), *line.words[1:]])
    slow = M._quicker(asked, load_config()["paths"]["ffmpeg"], M.Cache(tmp_path / "other"))
    assert abs(slow.duration - got.duration - (M.FELT_S - M.REST_S) * (1 - M.REST_KEEP) / M.EPIC_PACE) < .03      # after a question he waits longer
    assert M._quicker(line, "no ffmpeg", M.Cache(tmp_path / "cache")).words == got.words            # kept, not made twice


def test_the_first_films_opening_would_be_sent_back():
    """Half of its viewers left in 30 seconds: a slow narrator, a wide hall, a person's voice only after 19 seconds."""
    line = lambda n, who="narrator": {"speaker": who, "text": "அ" * n}
    old = [{"lines": [line(42), line(50), line(54)], "shots": [{}]}, {"lines": [line(37, "tale_1"), line(26)], "shots": []}, {"lines": [line(66)] * 3, "shots": [{}]}]
    said = " ".join(X.hook_errors(old))
    assert all(w in said for w in ("209 letters", "scene 3 has 198", "spoken by a person", "3 pictures"))
    new = [{"lines": [line(37, "tale_1"), line(45), line(40)], "shots": [{}, {}]}, {"lines": [line(30)], "shots": []}, {"lines": [line(45)] * 3, "shots": [{}]}]
    assert X.hook_errors(new) == []


def test_a_film_starts_at_once():
    from stories import make as M

    voice, fade = M.EPIC_VIDEO["voice"], M.EPIC_VIDEO["effects"]["fade"]
    assert voice["lead_in_ms"] <= 500 and fade["in_s"] == 0 and M.TITLE_S <= 1.6


def test_one_untrue_thumbnail_idea_does_not_cost_the_draft():
    source = "The sage sat silent under the tree. The king came with joined palms to the forest."
    good = {"title": "ஒரு முனிவர் கால் வைத்ததும் என்ன நடந்தது?", "line1": "யமனுக்கே", "line2": "சாபம்!", "answered_in_scene": 1}
    ideas = [{"book_moment": "the sage sat silent under"}, {"book_moment": "words that nobody ever wrote"}, {"book_moment": "The king came with joined palms"}]
    data = {"offers": [{**good, "picture": p} for p in (1, 2, 3, 3)], "scenes": [{}], "thumb_pictures": list(ideas)}
    X._tidy(data, source)
    assert data["thumb_pictures"] == [ideas[0], ideas[2]]
    assert [o["picture"] for o in data["offers"]] == [1, 2, 2]          # still each on its own picture
    data = {"offers": [], "scenes": [], "thumb_pictures": [ideas[0], ideas[1]]}
    X._tidy(data, source)
    assert len(data["thumb_pictures"]) == 2                             # one true idea is not enough: the draft is mended


def test_a_colon_or_quote_mark_is_mended():
    data = {"scenes": [{"lines": [{"text": "வால்மீகி எழுதியது இது: அங்க நாட்டில் \u201cவறட்சி\u201d வந்தது."}, {"text": "king வந்தான்."}]}]}
    X._tidy(data, "")
    first, second = (l["text"] for l in data["scenes"][0]["lines"])
    assert first == "வால்மீகி எழுதியது இது, அங்க நாட்டில் வறட்சி வந்தது." and X.S._TAMIL.match(first)
    assert not X.S._TAMIL.match(second)                                 # a foreign word is still refused


def test_a_story_refused_by_every_check_is_counted(tmp_path, monkeypatch):
    from stories import __main__ as M

    def refuse(*a):
        raise X.NotGoodEnough("no")
    monkeypatch.setattr(X, "write", refuse)
    monkeypatch.setattr(M, "_records", lambda *a: [])
    monkeypatch.setattr(M, "_here", lambda: "laptop")
    settings = writer.load_settings()
    settings["paths"] = {**settings["paths"], "episodes": tmp_path}
    for _ in range(2):
        with pytest.raises(X.NotGoodEnough):
            M._run("epics", False, False, settings, None, writer.GoodModelsUsedUp)
    tries = json.loads(next(tmp_path.glob("epics-*/write_tries.json")).read_text(encoding="utf-8"))
    assert tries == {X.next_story([])[0]: 2}
