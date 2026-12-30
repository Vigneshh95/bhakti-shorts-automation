"""The pipeline that fills the shelf of Murugan Shorts by itself (autopilot/variety/refill.py): offline, no keys."""
import copy
import json
import re
from datetime import datetime, timezone

import pytest

from autopilot.variety import look, make, people, refill, write
from autopilot.variety.write import Wait
from test_autopilot import settings  # noqa: F401 -- fixture

ENTRY = {"id": "t1", "kind": "temple", "subject_en": "x", "facts": [{"n": 1, "text": "f", "type": "legend", "sources": [1]}],
         "sources": [{"n": 1, "title": "கோவில் தளம்", "url": "https://x"}], "names_ta": {}, "careful": []}
LINE = "இது ஒரு பழைய கோவிலின் உண்மைக் கதை என்பார்கள் ஊர் மக்கள்."


def draft(**more) -> dict:
    return {**dict(title="யாரும் பார்க்காத கோவில் வாசல்", description_ta="ஒன்று.", description_en="One.", hook="வாசல் எங்கே?", tag="",
                   cast=[dict(id="teller", name="Teller", voice="Iapetus", who="a storyteller", look="")],
                   lines=[dict(who="teller", text=LINE + " " * 0, tone="low", gap=.4, facts=[1]) for _ in range(8)],
                   shots=[dict(line=i, word=0, cast=[], prompt="A temple tower at dawn. No people.") for i in range(8)],
                   music=[dict(track="hiding_1", line=0)], ambience="wind", quiet=[], search_words=["கோவில்"]), **more}


def test_a_good_draft_passes_and_becomes_a_complete_script():
    d = draft()
    assert write.problems(d, ENTRY, []) == []
    s = write.finished(d, ENTRY, "2026_t1")
    assert s["kind"] == "temple" and s["source"] == "t1" and "கோவில் தளம்" in s["note"] and "AI" in s["note"]
    assert 3 <= len(s["hashtags"]) <= 5 and len(s["tags"]) >= 5 and s["shots"][0]["at"] == [0, 0]
    for x in s["shots"]:
        make._prompt(s, x)


@pytest.mark.parametrize("change, word", [
    (lambda d: d["lines"].__delitem__(slice(3, None)), "last about"),                       # too short: at least 33 s
    (lambda d: d["lines"][1].update(text="Temple 5"), "English letters or digits"),
    (lambda d: d["lines"][1].update(who="ghost"), "not in cast"),
    (lambda d: d["lines"][1].update(facts=[9]), "fact number"),
    (lambda d: d["shots"][2].update(prompt="{uncle} smiles."), "nobody in cast"),
    (lambda d: d["shots"][2].update(word=99), "does not exist"),
    (lambda d: d["shots"][3].update(line=1), "in order"),
    (lambda d: d.update(title="Murugan temple"), "title"),
    (lambda d: d["music"][0].update(line=2), "music"),
])
def test_faulty_drafts_are_sent_back(change, word):
    d = copy.deepcopy(draft())
    change(d)
    assert any(word in p for p in write.problems(d, ENTRY, []))


def test_everyday_pictures_may_show_today_and_old_stories_may_not():
    d = draft()
    d["shots"][1]["prompt"], d["shots"][2]["prompt"] = "A crow on a school wall. No people.", "Close picture: two feet on a red step."
    s = write.finished(d, ENTRY, "x")
    assert "no modern things" in make._prompt(s, s["shots"][1])
    s["kind"] = "problem"
    crow, feet = (make._prompt(s, s["shots"][i]) for i in (1, 2))
    assert "modern" not in crow and "landscape" not in crow and "no human being" in crow
    assert "no human being" not in feet and "no face" in feet


def test_an_old_line_is_said_exactly_once_and_last():
    e = {**ENTRY, "kind": "old_line", "line": "யாதும் ஊரே யாவரும் கேளிர்", "work_ta": "புறநானூறு", "author_ta": "கணியன் பூங்குன்றனார்", "ref": "192"}
    d = draft()
    assert any("exactly the old line" in p for p in write.problems(d, e, []))
    d["lines"][-1]["text"] = "யாதும் ஊரே; யாவரும் கேளிர்!"
    assert write.problems(d, e, []) == [] and d["lines"][-1]["text"] == e["line"]
    d["lines"][-1]["text"] = "யாதும் ஊரே யாவரும் கேளீர்"                                      # one letter wrong
    assert any("exactly the old line" in p for p in write.problems(d, e, []))
    assert "புறநானூறு 192" in write.finished(d, e, "x")["note"]


def test_speech_requests_have_two_speakers_at_most():
    d = draft(cast=[dict(id=i, name="Man", voice=v, who="w", look="") for i, v in (("a", "Orus"), ("b", "Aoede"))])
    for l, who in zip(d["lines"], ["a", "b", "murugan", "a", "murugan", "b", "a", "b"]):
        l["who"] = who
    s = write.finished(d, {**ENTRY, "kind": "problem"}, "x")
    chunks = {}
    for l in s["lines"]:
        chunks.setdefault(l["chunk"], set()).add(l["who"])
    assert all(len(w) <= 2 for w in chunks.values()) and len({c["name"] for c in s["cast"].values()}) == 3


def test_a_claim_without_a_source_is_sent_back(monkeypatch):
    asked = []

    def ask(system, user, schema, images=None):
        asked.append(user)
        if schema is write.SCHEMA:
            return draft()
        if schema is write.FACTS_SCHEMA:
            ok = len([1 for u in asked if "sent back" in u]) > 0
            return dict(claims=[dict(where="line 1", claim="oldest temple", supported=ok, why="not in the entry")], respectful=True, note="")
        return dict(hook=8, pull=8, tamil=8, ending=8, heart=8, pictures=8, problems=[])
    monkeypatch.setattr(write, "ask", ask)
    assert write.write(ENTRY, "n", [])["id"] == "n" and any("oldest temple" in u for u in asked[2:])
    monkeypatch.setattr(write, "ask", lambda sy, u, sc, images=None: draft() if sc is write.SCHEMA else
                        dict(claims=[dict(where="l", claim="c", supported=False, why="w")], respectful=True, note=""))
    with pytest.raises(write.NoScript):
        write.write(ENTRY, "n", [])


def test_the_weekly_film_keeps_its_painting_allowance():
    at = lambda day, hour: refill.painting_is_free(datetime(2026, 12, day, hour, tzinfo=timezone.utc))
    assert at(27, 3) and at(27, 20)                                # Sunday
    assert not any(at(28, h) for h in range(24))                   # Monday's allowance paints Tuesday 01:00 IST
    assert not at(29, 1) and at(29, 14) and not at(30, 14) and at(31, 14)
    at = lambda day, hour: refill.writing_is_free(datetime(2026, 12, day, hour, tzinfo=timezone.utc))
    assert at(28, 7) and not at(28, 8) and not at(28, 23) and not at(29, 1) and at(29, 14) and at(30, 2)


def test_every_entry_of_the_bank_is_usable():
    seen = set()
    for kind, entries in refill.bank().items():
        assert entries, f"no {kind}"
        for e in entries:
            assert re.fullmatch(r"[a-z0-9-]+", e["id"]) and e["id"] not in seen and e["kind"] == kind, e["id"]
            seen.add(e["id"])
            if kind == "problem":
                assert e["subject_en"] and e["step"] and e["people"] in people.PEOPLE, e["id"]
                continue
            assert e["facts"] and e["sources"] and e["careful"] is not None, e["id"]
            numbers = {s["n"] for s in e["sources"]}
            assert all(set(f.get("sources", [])) <= numbers for f in e["facts"]), e["id"]
            if kind == "old_line":
                assert e["line"] and e["work_ta"] and e["author_ta"] and not re.search("[A-Za-z0-9]", e["line"]), e["id"]


def test_prepared_scripts_pass_every_check():
    entries = {e["id"]: e for es in refill.bank().values() for e in es}
    titles, order = [], (write.READY / "order.txt").read_text(encoding="utf-8").split()
    assert {p.stem for p in write.READY.glob("*.json")} == set(order) - set(refill.KINDS)
    for p in write.READY.glob("*.json"):
        d = json.loads(p.read_text(encoding="utf-8"))
        assert write.problems(d, entries[p.stem], titles) == [], p.stem
        titles.append(d["title"])
        s = write.finished(d, entries[p.stem], p.stem)
        for x in s["shots"]:
            make._prompt(s, x)


@pytest.fixture
def world(monkeypatch, settings, tmp_path):  # noqa: F811
    monkeypatch.setattr(make, "WORK", tmp_path / "work")
    monkeypatch.setattr(make, "KITS", tmp_path / "kits")
    monkeypatch.setattr("autopilot.settings.load_settings", lambda *a, **k: settings)
    monkeypatch.setattr(refill, "bank", lambda: {k: [dict(ENTRY, id=f"{k.replace('_', '')}-{i}", kind=k) for i in range(9 if k == "problem" else 3)] for k in refill.KINDS})
    monkeypatch.setattr(people, "think_up", lambda *a: [])
    monkeypatch.setattr(refill, "writing_is_free", lambda *a: True)
    made = []

    def one(entry, name, recent):
        made.append(entry["id"])
        (tmp_path / "kits" / name).mkdir(parents=True)
        (tmp_path / "kits" / name / "kit.json").write_text(json.dumps(dict(id=name, kind=entry["kind"], title=name)), encoding="utf-8")
    monkeypatch.setattr(refill, "make_one", one)
    return made


def test_it_fills_the_shelf_with_everyday_problems_and_one_fact_and_then_stops(world):
    assert refill.refill(ahead=6, most=9, keep_here=True) == 7
    kinds = [w.rsplit("-", 1)[0] for w in world]
    assert kinds.count("problem") == 6 and kinds[2] != "problem" and len(set(world)) == 7
    assert refill.refill(ahead=6, most=9, keep_here=True) == 7 and len(world) == 7             # full: nothing is made


def test_every_group_of_people_gets_its_turn(tmp_path):
    ledger = refill.Ledger(tmp_path / "l.json")
    entries = {k: [] for k in refill.KINDS} | {"problem": [dict(id=f"{g}-{i}", kind="problem", people=g) for g in people.PEOPLE for i in range(2)]}
    told = []
    for _ in range(2 * len(people.PEOPLE)):
        e = refill.next_entry(entries, ledger, set())
        ledger.note(e, "made")
        told.append(e["people"])
    n = len(people.PEOPLE)
    assert set(told[:n]) == set(people.PEOPLE) and told[n:] == told[:n]
    assert refill.next_entry(entries, ledger, set()) is None                                   # neither problems nor facts are left


def test_new_problems_are_thought_up_and_weak_or_repeated_ones_thrown_out(monkeypatch, tmp_path):
    monkeypatch.setattr(make, "KITS", tmp_path)
    old = [dict(id="lost-umbrella", kind="problem", people="teen", subject_en="A schoolgirl hides that she lost the new umbrella again.", step="x")]
    new = lambda i, s: dict(id=i, people="elder", subject_en=s, advice_en="Ask the kettle to wait for two.", step="He calls his neighbour for tea.")
    got = [new("two-plates", "A widower of seventy lays two plates every evening, then puts one back."),
           new("lost-umbrella", "An old potter finds nobody to carry his clay to market."),
           new("umbrella-again", "A schoolgirl hides that she lost the umbrella again."),
           new("weak-one", "A grandmother waits for the postman although letters stopped coming.")]
    asked = []

    def ask(system, user, schema):
        asked.append(user)
        return dict(ideas=got if system == people.SYSTEM else [dict(id=i, keep=i != "weak-one", why="") for i in ("two-plates", "weak-one")])
    monkeypatch.setattr(write, "ask", ask)
    assert [e["id"] for e in people.think_up(old, old)] == ["two-plates"] and len(asked) == 2
    assert "two-plates" in {e["id"] for e in refill.bank()["problem"]} and "- teen" not in asked[0]


def test_new_problems_only_when_few_are_left_and_a_used_up_allowance_does_no_harm(monkeypatch, tmp_path):
    ledger, calls = refill.Ledger(tmp_path / "l.json"), []
    monkeypatch.setattr(people, "think_up", lambda *a: calls.append(1) or (_ for _ in ()).throw(Wait("used up")))
    many = {"problem": [dict(id=f"p-{i}", kind="problem") for i in range(people.LOW)]}
    refill._new_ideas(many, ledger)
    assert not calls
    ledger.note(many["problem"][0], "made")
    refill._new_ideas(many, ledger)
    assert calls and len(many["problem"]) == people.LOW


def test_a_used_up_allowance_waits_and_the_same_topic_goes_on(world, monkeypatch):
    one = refill.make_one
    monkeypatch.setattr(refill, "make_one", lambda *a: (_ for _ in ()).throw(Wait("no more today")))
    assert refill.refill(ahead=2, most=2, keep_here=True) == 0
    first = [p.name for p in make.WORK.iterdir()]
    assert len(first) == 1 and not (make.KITS / "ledger.json").exists()
    monkeypatch.setattr(refill, "make_one", one)
    refill.refill(ahead=1, most=1, keep_here=True)
    assert [p.parent.name for p in make.KITS.glob("*/kit.json")] == first


def test_a_topic_that_fails_twice_is_set_aside(world, monkeypatch):
    monkeypatch.setattr(refill, "make_one", lambda *a: (_ for _ in ()).throw(look.BadPictures("three hands")))
    refill.refill(ahead=1, most=1, keep_here=True)
    refill.refill(ahead=1, most=1, keep_here=True)
    states = [r["status"] for r in json.loads((make.KITS / "ledger.json").read_text(encoding="utf-8")).values()]
    assert states == ["set_aside"] * 3 and not list(make.KITS.glob("*/kit.json"))


def test_nothing_that_was_not_approved_reaches_the_shelf(monkeypatch, tmp_path):
    from autopilot.variety import film

    monkeypatch.setattr(make, "WORK", tmp_path / "work")
    folder = tmp_path / "work" / "n"
    folder.mkdir(parents=True)
    (folder / "script.json").write_text(json.dumps(write.finished(draft(), ENTRY, "n")), encoding="utf-8")
    for f in ("words.json", "mix.wav", "pick.json"):
        (folder / f).write_text("{}")
    kit = tmp_path / "kits" / "n"
    monkeypatch.setattr(make, "kit", lambda s: kit.mkdir(parents=True) or kit)
    monkeypatch.setattr(film, "render", lambda k, out, work: out)
    monkeypatch.setattr(look, "watch", lambda s, out: ["frame 3: three hands"])
    with pytest.raises(RuntimeError, match="three hands"):
        refill.make_one(ENTRY, "n", [])
    assert not kit.exists()


@pytest.fixture
def painter(monkeypatch, tmp_path):
    """A painter that always paints, and eyes that find fault with the names in `bad`."""
    from PIL import Image

    from stories import cloud_paint

    monkeypatch.setattr(make, "WORK", tmp_path)
    monkeypatch.setattr(cloud_paint, "ready", lambda: True)
    monkeypatch.setattr(look, "_murugan", lambda: Image.new("RGB", (40, 40)))
    st = dict(prompts={}, bad=lambda n: False)

    def many(jobs, folder):
        for name, prompt, *_ in jobs:
            Image.new("RGB", (64, 112)).save(folder / f"{name}.png")
            st["prompts"][name] = prompt
        return [j[0] for j in jobs]
    monkeypatch.setattr(cloud_paint, "many", many)
    monkeypatch.setattr(look, "_judge", lambda s, todo, people: {n: dict(ok=not st["bad"](n), score=8, fault="x", fix="Two hands only.") for n, _ in todo})
    s = write.finished(draft(), ENTRY, "n")
    (tmp_path / "n").mkdir()
    (tmp_path / "n" / "script.json").write_text(json.dumps(s), encoding="utf-8")
    return st, s


def test_a_faulty_picture_is_painted_again_with_what_was_wrong(painter):
    st, s = painter
    st["bad"] = lambda n: n in ("c1", "c2")
    pick = look.paint(s)
    assert pick["a"] in (1, 2) and pick["c"] in (3, 4) and "Two hands only." in st["prompts"]["c3"] and "a3" not in st["prompts"]


def test_a_picture_that_never_comes_right_is_left_out_but_not_too_many(painter):
    st, s = painter
    st["bad"] = lambda n: n[0] == "c"
    pick = look.paint(s)
    assert "c" not in pick and "c" not in [x["pic"] for x in make.spec("n")["shots"]]
    (make.WORK / "n" / "pics" / "seen.json").unlink()
    st["bad"] = lambda n: n[0] in "abd"
    with pytest.raises(look.BadPictures):
        look.paint(s)


def test_a_third_hand_is_found_by_majority(monkeypatch, tmp_path):
    from PIL import Image

    Image.new("RGB", (64, 112)).save(tmp_path / "p.png")
    hand = dict(whose="man", touches="pot", box=[0, 0, 1, 1])
    for counts, bad in (([3, 3], True), ([2, 2], False), ([3, 2, 2], False), ([2, 3, 3], True)):
        answers = iter(counts)
        monkeypatch.setattr(look, "ask", lambda *a: dict(people=1, hands=[hand] * next(answers), feet=[]))
        assert bool(look.extra_hand(tmp_path / "p.png")) == bad


def test_what_cannot_be_in_a_picture_is_found(monkeypatch, tmp_path):
    """The Short of 30 Dec 2026: a blade three times his face, rain on a sunny day, a girl standing on a seesaw. All were approved."""
    from PIL import Image

    Image.new("RGB", (64, 112)).save(tmp_path / "p.png")
    child = dict(who="child", posture="sits", on="seesaw", head=[265, 400, 453, 600])
    blade = lambda size: [dict(box=[100, 100, 100 + size, 180])]
    for order, seen, fault in (
            ("{god} on a seesaw, his vel by him", dict(people=[child], blades=blade(542)), "blade"),
            ("{god} on a seesaw, his vel by him", dict(people=[child], blades=blade(210)), ""),
            ("noon under a big rain tree", dict(people=[child], falling="rain"), "rains"),
            ("a rainy evening", dict(people=[child], falling="rain"), ""),
            ("{girl} sits on the high end", dict(people=[{**child, "posture": "stands"}]), "stands on"),
            ("{god} with his vel", dict(people=[child], objects=["golden bow held by child"]), "bow"),
            ("an empty lane", dict(people=[]), "")):
        monkeypatch.setattr(look, "ask", lambda *a: dict(dict(blades=[], falling="none", objects=[]), **seen))
        why, fix = look.odd_scene(tmp_path / "p.png", order)
        assert (fault in why and bool(fix)) if fault else not why


def test_a_rain_tree_does_not_make_it_rain():
    s = write.finished(draft(), ENTRY, "n")
    s["shots"][0]["prompt"] = "Noon under one big rain tree. No people."
    s["shots"][0]["cast"] = []
    assert "rain" not in make._prompt(s, s["shots"][0])
