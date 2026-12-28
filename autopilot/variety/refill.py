"""Keeps the shelf of ready Shorts full, by itself:  python -m autopilot.variety.refill [--ahead 6] [--most 2] [--keep-here]

Most Shorts are Murugan's advice for an everyday problem, for every group of people in turn (people.py); one in five tells a
checked fact: a temple, a question, an old line or a story. It takes the next unused entry of the bank, writes, speaks, paints, films and checks
it (write.py, make.py, look.py), and puts the finished kit on the shelf in the private files. The daily run posts it.
- A free allowance used up: it stops and the next run carries on where it was (.cache/variety is kept between runs).
- An entry that fails twice is set aside. Nothing half good is put on the shelf; an empty shelf means the usual Short.
murugan_kits/ledger.json remembers what was told, so nothing is told twice."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from autopilot.variety import look, make as M, people, shelf, write
from autopilot.variety.write import Wait
from shorts.config import ROOT
from shorts.log import log, setup_logging

BANK = Path(__file__).parent / "bank"
CLONE = ROOT / ".cache" / "assets_repo"
KINDS = ["problem", "temple", "question", "old_line", "story"]
BY_HAND = {"01_avvai_jamun": "story", "02_onnumilla": "problem", "03_idumban": "question", "04_missing_temple": "temple", "05_two_sisters": "old_line"}
EXAMPLE = {"problem": "02_onnumilla", "question": "03_idumban", "temple": "04_missing_temple", "old_line": "05_two_sisters", "story": "03_idumban"}


# The weekly film paints on the same free allowance (renewed at 00:00 UTC) in the first hours after 01:00 IST on Tue, Thu and Sat:
# that is the allowance of the UTC days Mon, Wed and Fri, and the 06:00 IST start uses that of Tue, Thu and Sat, which it leaves by the evening.
FILM_DAYS_UTC = (0, 2, 4)


def painting_is_free(now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    return now.weekday() not in FILM_DAYS_UTC and (now.weekday() == 6 or now.hour >= 12)


def writing_is_free(now: datetime | None = None) -> bool:
    """Gemini's requests renew at 08:00 UTC: those of Mon, Wed and Fri are for the film made the next morning."""
    now = now or datetime.now(timezone.utc)
    return painting_is_free(now) or (now.weekday() in FILM_DAYS_UTC and now.hour < 8)


def bank() -> dict[str, list[dict]]:
    """Every entry by kind, mixed (always the same order), so that six Shorts about one hill don't follow each other."""
    out: dict[str, list[dict]] = {k: [] for k in KINDS}
    for f in sorted(BANK.glob("*.json")):
        for e in json.loads(f.read_text(encoding="utf-8")):
            out[e["kind"]].append(e)
    out["problem"] += people.ideas()
    known = json.loads((ROOT / "stories" / "sources" / "aathichoodi.json").read_text(encoding="utf-8"))
    out["old_line"] += [dict(id=f"aathichoodi-{l['n']}", kind="old_line", line=l["line"], work_ta="ஆத்திசூடி", author_ta="ஔவையார்", ref=str(l["n"]), meaning=l["gloss"],
                             facts=[dict(n=1, type="text", text=f"Avvaiyar wrote this line; it is line {l['n']} of her Aathichoodi, short lines for children to learn. Its meaning: {l['gloss']}")],
                             sources=[dict(n=1, title="ஆத்திசூடி, தமிழ் விக்கிமூலம்")], names_ta={"Avvaiyar": "ஔவையார்", "Aathichoodi": "ஆத்திசூடி"},
                             careful=["Say nothing else about Avvaiyar's life. The small scene is invented: no names of real people."])
                        for l in known["lines"] if l["n"] != 1]                      # line 1 is the two sisters
    # the prepared ones first, in an order chosen so that Shorts on the same thing are weeks apart
    order = {i: n for line in (write.READY / "order.txt").read_text(encoding="utf-8").splitlines() for n, i in enumerate(line.split()[1:])}
    for es in out.values():
        es.sort(key=lambda e: (order.get(e["id"], 999), hashlib.md5(e["id"].encode()).hexdigest()))
    return out


class Ledger:
    """{entry id: {"kind", "status": made | set_aside | failed, "at", "fails", "kit"}}"""

    def __init__(self, path: Path):
        self.path = path
        self.d: dict[str, dict] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def note(self, entry: dict, status: str, **more) -> None:
        old = self.d.get(entry["id"], {})
        self.d[entry["id"]] = {**old, "kind": entry["kind"], **({"people": entry["people"]} if "people" in entry else {}), "status": status, "at": datetime.now(timezone.utc).isoformat(), **more}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.d, ensure_ascii=False, indent=1), encoding="utf-8")

    def free(self, entry: dict) -> bool:
        return self.d.get(entry["id"], {}).get("status") not in ("made", "set_aside")

    def last_for(self, group: str) -> str:
        """When a Short for this group of people was last made ("" = never)."""
        return max((r["at"] for r in self.d.values() if r.get("people") == group and r["status"] == "made"), default="")

    def last(self, kind: str) -> str:
        """When this kind was last made ("" = never); the first five, made by hand, count in their order."""
        times = [r["at"] for r in self.d.values() if r["kind"] == kind and r["status"] == "made"]
        return max(times) if times else f"0{list(BY_HAND.values()).index(kind)}"


def wanted(ready: Counter, ahead: int) -> str | None:
    """What the shelf needs next: "problem", "fact" (any of the other kinds) or nothing."""
    facts = sum(ready.values()) - ready["problem"]
    if ready["problem"] < 2:
        return "problem"
    return "fact" if not facts else "problem" if ready["problem"] < ahead else None


def next_entry(entries: dict[str, list[dict]], ledger: Ledger, tried: set[str], want: str = "problem") -> dict | None:
    for kind in sorted(KINDS, key=lambda k: ((k == "problem") != (want == "problem"), ledger.last(k))):
        free = [e for e in entries[kind] if e["id"] not in tried and ledger.free(e)]
        if kind == "problem":
            free.sort(key=lambda e: ledger.last_for(e.get("people", "")))         # the group that has waited longest (the order stays within a group)
        e = next((e for e in free if (write.READY / f"{e['id']}.json").exists()), free[0] if free else None)      # prepared ones first
        if e:
            return e
        log.info("  the bank has no %s left", kind)
    return None


def _example(entry: dict) -> str:
    """A finished script of this kind; for an everyday problem one for the same people."""
    kind = entry["kind"]
    if kind == "problem":
        like = [f for e in bank()[kind] if e.get("people") == entry.get("people") and "advice_en" in e and e["id"] != entry["id"] and (f := write.READY / f"{e['id']}.json").exists()]
        if like:
            d = json.loads(like[int(hashlib.md5(entry["id"].encode()).hexdigest(), 16) % len(like)].read_text(encoding="utf-8"))
            return json.dumps(dict(title=d["title"], hook=d["hook"], lines=[{k: l[k] for k in ("who", "text", "tone")} for l in d["lines"]],
                                   shots=[x["prompt"] for x in d["shots"]]), ensure_ascii=False)
    s = M.spec(EXAMPLE[kind])
    return json.dumps(dict(title=s["title"], hook=s["hook"], lines=[{k: l[k] for k in ("who", "text", "tone")} for l in s["lines"]],
                           shots=[x["prompt"] for x in s["shots"] if "prompt" in x]), ensure_ascii=False)


def make_one(entry: dict, name: str, recent: list[str]) -> Path:
    """The finished, checked kit. Every step already done by an earlier run is kept."""
    from autopilot.variety import film

    work = M.WORK / name
    if not (work / "script.json").exists():
        s = write.write(entry, name, recent, _example(entry))
        work.mkdir(parents=True, exist_ok=True)
        (work / "script.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    s = M.spec(name)
    if not (work / "words.json").exists() or not (work / "mix.wav").exists():
        dur = M.sound(s, strict=True)
        if not 29 <= dur <= 59:
            (work / "words.json").unlink()
            raise RuntimeError(f"the spoken Short lasts {dur:.0f} s")
    if not (work / "pick.json").exists():
        if not painting_is_free():
            raise Wait("today's painting allowance belongs to the weekly film")
        look.paint(s)
        s = M.spec(name)
    kit = M.kit(s)
    try:
        out = film.render(kit, work / "film.mp4", work / "render")
        if faults := look.watch(s, out):
            raise RuntimeError("the finished film was not approved: " + "; ".join(faults)[:400])
    except BaseException:
        shutil.rmtree(kit, ignore_errors=True)                # never on the shelf before it is approved
        raise
    return kit


def _give_up(name: str) -> None:
    """A failed Short's work files are moved aside: the next try starts fresh."""
    work, aside = M.WORK / name, M.WORK / "given_up" / f"{name}_{int(time.time())}"
    if work.exists():
        aside.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(work), str(aside))


def save(names: list[str], message: str) -> None:
    """The kit and the ledger into the private files, where the daily run finds them."""
    if not (CLONE / ".git").is_dir():
        raise RuntimeError("the private files are not here")
    git = lambda *a: subprocess.run(["git", "-C", str(CLONE), "-c", "user.name=cloud", "-c", "user.email=cloud@users.noreply.github.com", *a], capture_output=True, text=True)
    (CLONE / "murugan_kits").mkdir(exist_ok=True)
    for n in names:
        shutil.copytree(M.KITS / n, CLONE / "murugan_kits" / n, dirs_exist_ok=True)
    for f in ("ledger.json", "ideas.json"):
        if (M.KITS / f).exists():
            shutil.copyfile(M.KITS / f, CLONE / "murugan_kits" / f)
    git("add", "murugan_kits")
    if git("diff", "--cached", "--quiet").returncode == 0:
        return
    done = git("commit", "-q", "-m", message)
    if done.returncode:
        raise RuntimeError("the private files could not be saved: " + done.stderr[-200:])
    for wait in (0, 10, 30, 60):                               # a daily Short may be saving at the same moment
        time.sleep(wait)
        git("pull", "-q", "--rebase")
        if git("push", "-q").returncode == 0:
            return
    raise RuntimeError("the private files could not be sent up")


def _new_ideas(entries: dict[str, list[dict]], ledger: Ledger) -> None:
    """The everyday problems never run out: new ones are thought up before that."""
    unused = [e for e in entries["problem"] if ledger.free(e)]
    if len(unused) >= people.LOW:
        return
    try:
        entries["problem"] += people.think_up(entries["problem"], unused)
    except Exception as e:  # noqa: BLE001 -- there are still some left; the next run tries again
        log.warning("  no new everyday problems now: %s", str(e)[:200])


def refill(ahead: int = 6, most: int = 2, minutes: float = 100, keep_here: bool = False, topic: str = "") -> int:
    """Returns how many Shorts are ready afterwards."""
    from autopilot.planner import History
    from autopilot.settings import load_settings

    settings = load_settings()
    settings["paths"]["kits"] = M.KITS
    history = History(settings["paths"]["episodes"] / "history.json")
    if topic:
        found = {k: [e for e in v if e["id"] == topic] for k, v in bank().items()}
    ledger, entries, tried, made, end = Ledger(M.KITS / "ledger.json"), found if topic else bank(), set(), 0, time.time() + 60 * minutes
    log.info("▶ %d Shorts ready; entries left: %s", shelf.left(settings, history), {k: sum(map(ledger.free, v)) for k, v in entries.items()})
    fails = 0
    if not writing_is_free():
        log.info("  ⏸ these hours' free allowances belong to the weekly film: nothing is made now")

    elif not topic:
        _new_ideas(entries, ledger)

    while writing_is_free() and (want := topic or wanted(shelf.kinds(settings, history), ahead)) and made < most and fails < 3 and time.time() < end:
        started = [n.name for n in M.WORK.glob("2*_*") if (n / "entry.json").exists() and not (M.KITS / n.name).exists()]
        entry = next((e for n in sorted(started) if ledger.free(e := json.loads((M.WORK / n / "entry.json").read_text(encoding="utf-8"))) and e["id"] not in tried), None)
        name = next((n for n in sorted(started) if entry and n.endswith(f"_{entry['id']}")), None)
        if entry is None:
            entry = next_entry(entries, ledger, tried, "problem" if want == "problem" else "fact")
            if entry is None:
                log.warning("  the bank is empty")
                break
            name = f"{datetime.now(timezone(timedelta(hours=5.5))):%Y%m%d%H%M}_{entry['id']}"
            (M.WORK / name).mkdir(parents=True, exist_ok=True)
            (M.WORK / name / "entry.json").write_text(json.dumps(entry, ensure_ascii=False, indent=1), encoding="utf-8")
        tried.add(entry["id"])
        log.info("▶ %s (%s)", name, entry["kind"])
        try:
            recent = [r.get("title", "") for r in history.runs][-40:] + [json.loads(p.read_text(encoding="utf-8"))["title"] for p in M.KITS.glob("*/kit.json")]
            make_one(entry, name, recent)
        except Exception as e:  # noqa: BLE001 -- one bad Short must not stop the next one
            from stories.voice import VoiceLimit

            why = (str(e).splitlines() or [type(e).__name__])[0][:300]
            if isinstance(e, (Wait, VoiceLimit)):
                log.info("  ⏸ waiting: %s. The next run carries on.", why)
                break
            fails, count = fails + 1, ledger.d.get(entry["id"], {}).get("fails", 0) + 1
            log.warning("  %s was given up: %s", name, why)
            ledger.note(entry, "set_aside" if count >= 2 else "failed", fails=count, why=why)
            _give_up(name)
            continue
        ledger.note(entry, "made", kit=name)
        made += 1
        log.info("✅ %s is ready", name)
        if not keep_here:
            save([name], f"Murugan Shorts: {name}")
    if not keep_here and ((M.KITS / "ledger.json").exists() or people.ideas()):
        save([], "Murugan Shorts: the ledger")
    log.info("▶ %d prepared scripts left", sum((write.READY / f"{e['id']}.json").exists() for v in bank().values() for e in v if ledger.free(e)))
    log.info("✅ %d made now, %d Shorts ready", made, ready := shelf.left(settings, history))
    return ready


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--ahead", type=int, default=6)
    a.add_argument("--most", type=int, default=2)
    a.add_argument("--minutes", type=float, default=100)
    a.add_argument("--keep-here", action="store_true", help="don't put the kits into the private files")
    a.add_argument("--topic", default="", help="only this entry of the bank")
    o = a.parse_args()
    setup_logging(False)
    refill(o.ahead, o.most, o.minutes, o.keep_here, o.topic)
    sys.exit(0)
