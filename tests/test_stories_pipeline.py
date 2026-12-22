"""The story pipeline's decisions: release slots, topics in turn, each series' own channel,
and a thumbnail design that is checked before it is drawn."""
import json
from datetime import datetime

from stories import __main__ as M
from stories import publish as P
from stories import thumbnail as T
from stories import writer


def test_release_slots_are_twice_a_week_and_never_shared():
    cfg = writer.load_settings()["youtube"]["adults"]
    now = datetime(2026, 10, 11, 9, 0, tzinfo=P.IST)                      # a Sunday
    first = P.next_slot(cfg, [], now)
    assert first.isoformat() == "2026-10-14T19:00:00+05:30"              # Wednesday 7 pm
    second = P.next_slot(cfg, [first.isoformat()], now)
    assert second.isoformat() == "2026-10-17T19:00:00+05:30"             # Saturday 7 pm
    late = datetime(2026, 10, 14, 17, 30, tzinfo=P.IST)                   # under 3 hours before the slot: too late for it
    assert P.next_slot(cfg, [], late).isoformat() == "2026-10-17T19:00:00+05:30"


def test_topics_are_told_in_turn_and_start_again_with_the_oldest():
    settings = {"topics": {"adults": ["a", "b", "c"]}}
    rec = lambda t: {"script": {"topic": t}}  # noqa: E731
    assert M._next_topic(settings, "adults", []) == "a"
    assert M._next_topic(settings, "adults", [rec("a"), rec("b")]) == "c"
    assert M._next_topic(settings, "adults", [rec("a"), rec("b"), rec("c"), rec("a")]) == "b"


def test_kids_stories_have_their_own_channel_and_wait_for_its_sign_in(tmp_path, monkeypatch):
    settings = writer.load_settings()
    main, kids = P.channel("adults", settings["youtube"]["adults"]), P.channel("kids", settings["youtube"]["kids"])
    assert kids["token_file"].name == "2_Kids_channel_YouTube_sign_in.json" and main["token_file"].name != "2_Kids_channel_YouTube_sign_in.json"
    assert settings["youtube"]["kids"]["made_for_kids"] is True and settings["youtube"]["adults"]["made_for_kids"] is False
    monkeypatch.setenv("YT_TOKEN_FILE_KIDS", str(tmp_path / "missing_token.json"))
    folder = tmp_path / "kids-2026-10-12"
    folder.mkdir()
    (folder / "script.json").write_text(json.dumps({"series": "kids"}), encoding="utf-8")
    assert P.publish(folder, settings, interactive=False) is None       # made, kept, uploaded once someone signs in
    assert not (folder / "published.json").exists()


def test_thumbnail_design_is_checked_and_its_boxes_made_usable():
    script = {"scenes": [{"characters": ["person"]}, {"characters": ["murugan", "peacock"]}]}
    good = {"story_scene": 1, "story_box": [0.2, 0.1, 0.8, 0.7], "murugan_scene": 2, "murugan_box": [0.3, 0.0, 0.7, 0.8],
            "line1": "ஒரே வார்த்தை…", "line2": "வீடே மௌனம்!", "question": "முருகன் கேட்ட அந்த ஒரு கேள்வி என்ன?"}
    assert T.check(good, script) == []
    assert any("WITHOUT Murugan" in e for e in T.check(dict(good, story_scene=2), script))
    assert any("with baby Murugan" in e for e in T.check(dict(good, murugan_scene=1), script))
    assert any("Tamil" in e for e in T.check(dict(good, line1="One word"), script))
    assert any("at most" in e for e in T.check(dict(good, line2="மிக மிக நீளமான ஒரு வரி இது"), script))
    left, top, right, bottom = T._box([0.9, 0.9, 0.95, 0.95], 0.4, 0.5)    # a tiny box in a corner
    assert right - left >= 0.4 - 1e-9 and bottom - top >= 0.5 - 1e-9 and right <= 1 and bottom <= 1


def test_kids_shorts_go_to_the_kids_channel_and_are_declared_made_for_kids(monkeypatch, tmp_path):
    from autopilot import youtube
    from autopilot.settings import load_settings

    kids, main = load_settings(series="kids"), load_settings(series="murugan")
    assert kids["youtube"]["made_for_kids"] is True and kids["youtube"]["channel_id"].startswith("UC")
    assert youtube.channel_config(kids)["token_file"].name == "2_Kids_channel_YouTube_sign_in.json"
    assert youtube.channel_config(main)["token_file"].name != "2_Kids_channel_YouTube_sign_in.json"
    assert youtube.channel_config(kids)["playlist_id"] == ""            # the main channel's playlist is not used
    monkeypatch.setenv("YT_TOKEN_FILE_KIDS", str(tmp_path / "cloud_kids.json"))
    assert youtube.channel_config(kids)["token_file"] == tmp_path / "cloud_kids.json"


def test_a_story_sent_back_for_rework_cannot_be_approved_until_it_is_made_again(tmp_path):
    folder = tmp_path / "kids-2026-10-11"
    folder.mkdir()
    (folder / "made.json").write_text(json.dumps({"made_at": "2026-10-16T22:40:00+05:30"}), encoding="utf-8")
    assert not M._rework_pending(folder)
    (folder / "rework.json").write_text(json.dumps({"id": "20261017105600"}), encoding="utf-8")
    assert M._rework_pending(folder)                     # made before the rework was asked for
    (folder / "made.json").write_text(json.dumps({"made_at": "2026-10-18T07:10:00+05:30"}), encoding="utf-8")
    assert not M._rework_pending(folder)                 # made again after it


def test_every_kids_channel_series_finds_the_kids_sign_in_in_the_cloud(monkeypatch, tmp_path):
    """2026-10-19: the Krishna kids' Short was made but not uploaded, because the cloud's sign-in file
    was looked up under YT_TOKEN_FILE_KRISHNA. All kids' channel series share YT_TOKEN_FILE_KIDS."""
    from autopilot import youtube
    from autopilot.settings import load_settings

    monkeypatch.setenv("YT_TOKEN_FILE_KIDS", str(tmp_path / "cloud_kids.json"))
    for series in ("kids", "krishna"):
        assert youtube.channel_config(load_settings(series=series))["token_file"] == tmp_path / "cloud_kids.json", series


# --- Dec 2026 fixes -------------------------------------------------------------------------

def _tiny_script(**extra):
    script = {"scenes": [{"picture": "A verandah in the morning, the children play near the door.",
                          "characters": ["ilango", "person"],
                          "lines": [{"speaker": "person", "text": "வணக்கம் தம்பி."}]}],
              "person_look": "", "tale_cast": []}
    script.update(extra)
    return script


def test_a_person_without_a_look_is_refused():
    from stories import script as S
    from stories import writer

    problems = S.validate(_tiny_script(), writer.load_settings())
    assert any('"person" is used but person_look is empty' in p for p in problems)
    problems = S.validate(_tiny_script(person_look="Ravi, a 40-year-old grown man with a moustache"), writer.load_settings())
    assert not any("person_look is empty" in p for p in problems)


def test_unknown_speakers_are_refused():
    from stories import script as S
    from stories import writer

    s = _tiny_script(person_look="Ravi, a 40-year-old grown man")
    s["scenes"][0]["lines"][0]["speaker"] = "helper"
    assert any("unknown speakers" in p for p in S.validate(s, writer.load_settings()))


def test_voice_casting_survives_empty_names():
    from stories.make import _cast_voices
    from stories import writer

    s = _tiny_script()
    s["tale_cast"] = [{"id": "tale_1", "kind": "boy", "name": "", "look": ""}]
    s["scenes"][0]["lines"].append({"speaker": "tale_1", "text": "சரி."})
    roles, names = _cast_voices(s, writer.load_settings()["acting"]["voices"], {"person"})
    assert set(names) == {"person", "tale_1"} and all(names.values())


def test_a_told_aathichoodi_line_is_not_told_again(tmp_path):
    import json as _json

    from stories import __main__ as M
    from stories import writer

    st = writer.load_settings()
    st["paths"]["episodes"] = tmp_path
    for name, n in (("kids-2026-11-01", 7), ("kids-2026-11-05", 9), ("adults-2026-11-02", 30)):
        (tmp_path / name).mkdir()
        (tmp_path / name / "script.json").write_text(_json.dumps({"source_number": n}), encoding="utf-8")
    assert M._used_lines(st, "kids") == {7, 9, 30}


def test_story_progress_is_saved_even_when_a_run_fails():
    from pathlib import Path

    text = (Path(__file__).resolve().parent.parent / ".github/workflows/_story.yml").read_text(encoding="utf-8")
    save = text[text.index("actions/cache/save"):][:400]
    before = text[:text.index("actions/cache/save")]
    assert "if: always()" in before[before.rindex("- name:"):], "the save step must run after a failure too"
    assert "story_episodes" in save


def test_corrected_script_replaces_the_old_copy(tmp_path, monkeypatch):
    import json as _json

    from autopilot import sync

    clone, root = tmp_path / "clone", tmp_path / "root"
    for side, rev in ((clone, 1), (root, 0)):
        d = side / "story_episodes" / "kids-2026-12-05"
        d.mkdir(parents=True)
        (d / "script.json").write_text(_json.dumps({"revision": rev, "who": side.name}), encoding="utf-8")
    monkeypatch.setattr(sync, "CLONE", clone)
    monkeypatch.setattr(sync, "ROOT", root)
    sync._merge_state()
    got = _json.loads((root / "story_episodes/kids-2026-12-05/script.json").read_text(encoding="utf-8"))
    assert got["who"] == "clone"


def test_a_woman_person_gets_a_womans_voice():
    from stories import script as S
    from stories import writer

    voices = writer.load_settings()["acting"]["voices"]
    kavitha = {"person_look": "Kavitha, a 28-year-old grown woman with short black hair", "tale_cast": []}
    assert S.voice_for("person", [], voices, {"person"}, kavitha) == voices["home_woman"]
    ravi = {"person_look": "Ravi, a 35-year-old grown man with a moustache", "tale_cast": []}
    assert S.voice_for("person", [], voices, {"person"}, ravi) == voices["home_man"]
    assert S.voice_for("person", [], voices, {"person"}, {"person_kind": "old_woman", "person_look": ""}) == voices["paatti"]


def test_person_kind_must_agree_with_the_look():
    from stories import script as S
    from stories import writer

    s = _tiny_script(person_look="Kavitha, a 28-year-old grown woman", person_kind="man")
    assert any("person_kind" in p for p in S.validate(s, writer.load_settings()))


def test_settings_take_villages_and_cities_in_turn():
    from stories import __main__ as M

    told, records = [], []
    for _ in range(6):
        place = M._setting("adults", records)
        told.append(place in M.SETTINGS["rural"])
        records.append({"script": {"setting": place}})
    assert told == [True, False, True, False, True, False]
    assert len({r["script"]["setting"] for r in records}) == 6


def test_the_voice_notebook_refuses_extra_words():
    from pathlib import Path

    text = (Path(__file__).resolve().parent.parent / "shorts/vendor/kaggle_indicf5.py").read_text(encoding="utf-8")
    assert "def extra_speech" in text and "max_extra_letters" in text


def test_village_and_city_problems_take_turns():
    from stories import __main__ as M
    from stories import writer

    st = writer.load_settings()
    records, kinds = [], []
    for _ in range(4):
        kind = M._kind(records)
        topic = M._next_topic(st, "adults", records, kind)
        assert topic in st["topics"][f"adults_{kind}"]
        kinds.append(kind)
        records.append({"script": {"topic": topic, "setting": M._setting("adults", records, kind), "setting_kind": kind}})
    assert kinds == ["rural", "urban", "rural", "urban"]
    for series in ("adults", "kids"):
        for kind in ("rural", "urban"):
            assert st["topics"][f"{series}_{kind}"], f"{series}_{kind} has no topics"
