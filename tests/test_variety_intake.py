"""The weekly scripts: only what is proven, new and complete gets into the stock."""
import copy
import json
from datetime import date

import pytest

from autopilot.variety import intake, refill, write

LINE = "குன்றுதோறாடும் குமரன் குடி"
TEXT = "https://www.projectmadurai.org/x.html"
WIKI = "https://en.wikipedia.org/wiki/X"
ENTRY = dict(id="new-hill", kind="temple", subject_ta="மலை", subject_en="A hill", hook="h", names_ta={"Murugan": "முருகன்"}, careful=[], show="a hill",
             facts=[dict(n=1, type="history", text="The temple stands on a hill.", sources=[1, 2])],
             sources=[dict(n=1, url=TEXT, title="t", evidence="the temple stands on a hill"), dict(n=2, url=WIKI, title="w", evidence="stands on a rocky hill")])


@pytest.fixture(autouse=True)
def pages(monkeypatch):
    p = {TEXT: intake.letters(f"<p>The temple <b>stands</b> on a hill.</p> {LINE}!"), WIKI: intake.letters("It stands on a rocky[1] hill")}
    monkeypatch.setattr(intake, "page", p.get)
    return p


def _entry(**change):
    return {**copy.deepcopy(ENTRY), **change}


def test_a_proven_entry_passes():
    assert intake.entry_faults(_entry()) == []


@pytest.mark.parametrize("change, word", [
    (dict(sources=[ENTRY["sources"][0], dict(n=2, url=WIKI, title="w", evidence="stands on the highest hill")]), "not on the page"),
    (dict(sources=[ENTRY["sources"][0], dict(n=2, url="https://my-blog.com/a", title="b", evidence="stands on a rocky hill")]), "trusted"),
    (dict(sources=[ENTRY["sources"][0], dict(n=2, url="https://projectmadurai.org.evil.com/a", title="b", evidence="stands on a rocky hill")]), "trusted"),
    (dict(sources=[ENTRY["sources"][0], dict(n=2, url=WIKI + "2", title="w", evidence="stands on a rocky hill")]), "can't be opened"),
    (dict(facts=[dict(n=1, type="history", text="x", sources=[1])]), "two different sites"),
    (dict(facts=[dict(n=1, type="text", text="x", sources=[])]), "names no source"),
    (dict(facts=[dict(n=1, type="reported", text="x", sources=[2])], sources=[ENTRY["sources"][1]]), "Wikipedia alone"),
    (dict(id="../../x"), "the id"),
])
def test_an_unproven_entry_is_refused(change, word):
    assert any(word in w for w in intake.entry_faults(_entry(**change)))


def test_an_old_line_must_stand_in_the_published_text():
    e = _entry(kind="old_line", line=LINE, work_ta="அ", author_ta="ஆ", ref="1", meaning="m")
    assert intake.entry_faults(e) == []
    assert any("letter by letter" in w for w in intake.entry_faults({**e, "line": LINE.replace("குமரன்", "குமாரன்")}))


@pytest.fixture
def repo(monkeypatch, tmp_path):
    """A small stock of its own; a finished problem script serves as the new one."""
    known = {e["id"]: e for es in refill.bank().values() for e in es}
    ids = [p.stem for p in sorted(write.READY.glob("*.json")) if known[p.stem]["kind"] == "problem"][:2]
    old, new = (json.loads((write.READY / f"{i}.json").read_text(encoding="utf-8")) for i in ids)
    (tmp_path / "bank").mkdir()
    (tmp_path / "ready").mkdir()
    (tmp_path / "bank" / "problems.json").write_text(json.dumps([known[ids[0]]]), encoding="utf-8")
    (tmp_path / "ready" / f"{ids[0]}.json").write_text(json.dumps(old), encoding="utf-8")
    (tmp_path / "ready" / "order.txt").write_text(f"problem {ids[0]}\ntemple\nquestion\nold_line\nstory\n", encoding="utf-8")
    monkeypatch.setattr(refill, "BANK", tmp_path / "bank")
    monkeypatch.setattr(write, "READY", tmp_path / "ready")
    return tmp_path, old, dict(id="a-new-one", entry=dict(id="a-new-one", kind="problem", subject_en="s", step="t"), script=new)


def test_a_good_script_joins_the_stock_and_is_next_in_line(repo):
    folder, _, d = repo
    good = intake.judge([d])
    assert len(good) == 1
    intake.take(good)
    assert (folder / "ready" / "order.txt").read_text(encoding="utf-8").splitlines()[0].split()[-1] == "a-new-one"
    assert "a-new-one" in {e["id"] for e in refill.bank()["problem"]} and "a-new-one" in intake.stock()
    assert intake.judge([d]) == []                            # the same branch is seen again the next day


def test_repeats_and_broken_files_are_refused_and_do_not_stop_the_good_one(repo):
    _, old, d = repo
    again = dict(d, id="again", entry=dict(d["entry"], id="again"), script=old)
    wrong_name = dict(d, id="other")
    broken = dict(id="broken", entry=[1], script={"lines": 3})
    assert [g[0]["id"] for g in intake.judge([again, wrong_name, broken, d])] == ["a-new-one"]
    assert intake.read({"x/a.json": "no json", "x/b.json": "[]"}) == []


def test_it_asks_for_scripts_without_an_end_date_and_not_too_many():
    assert 0 < sum(intake.need(date(2040, 1, 1)).values()) <= 6
    assert set(intake.need()) == set(refill.KINDS)
