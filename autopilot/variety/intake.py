"""Takes new scripts into the stock by itself, but only those that pass every check here.

A weekly Claude task (AUTHOR.md) writes them and pushes a branch claude/murugan-scripts-<date> that holds one file for each
script: autopilot/variety/incoming/<entry id>.json = {"entry": {...}, "script": {...}} ("entry" is left out when the bank
has it already). murugan-scripts.yml runs this on the main branch every day; of the other branch it reads those files and nothing else.
  python -m autopilot.variety.intake need           how many to write now, and of which kinds
  python -m autopilot.variety.intake check          the files in incoming/ of this checkout (changes nothing)
  python -m autopilot.variety.intake take BRANCH    puts the good ones into bank/weekly.json, ready/ and ready/order.txt"""
from __future__ import annotations

import html
import json
import re
import subprocess
import sys
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

from autopilot.variety import refill, write
from shorts.config import ROOT

INCOMING = "autopilot/variety/incoming"
MOST = 10                      # files read from one branch
KEEP = 100                     # scripts waiting: about half a year of one Short every second day
FIRST_USED, BEFORE = date(2027, 1, 6), 6        # the stock's first posting day, and the ready films that wait ahead of it

# where facts may come from. Wikipedia only together with another of these.
TRUSTED = ("projectmadurai.org", "ta.wikisource.org", "kaumaram.com", "murugan.org", "himalayanacademy.com", "sangamtranslationsbyvaidehi.com", "tamilvu.org",
           "temple.dinamalar.com", "tiruchendur.org", "kataragama.org", "gov.in", "nic.in", "gov.sg", "britannica.com", "thehindu.com", "whatisindia.com")
WIKIPEDIA = ("en.wikipedia.org", "ta.wikipedia.org")
TEXTS = ("projectmadurai.org", "ta.wikisource.org", "kaumaram.com", "tamilvu.org", "sangamtranslationsbyvaidehi.com")      # old lines are compared with these
TYPES = ("text", "legend", "custom", "history", "reported")


def _from(url: str, sites: tuple[str, ...]) -> bool:
    u = urlsplit(url)
    host = (u.hostname or "").lower()
    return u.scheme in ("http", "https") and any(host == s or host.endswith("." + s) for s in sites)


def letters(t: str) -> str:
    """Only the letters of a text or web page: spacing, marks, digits and tags don't count."""
    t = re.sub(r"<[^>]+>", "", re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", t))
    t = unicodedata.normalize("NFC", html.unescape(t))
    return "".join(c for c in re.sub(r"\[\w{1,3}\]", "", t.lower()) if unicodedata.category(c)[0] in "LM")


_pages: dict[str, str | None] = {}


def page(url: str) -> str | None:
    """The letters of a page; None when it can't be opened now."""
    if url not in _pages:
        u = urlsplit(url)
        safe = urlunsplit((u.scheme, u.netloc, quote(u.path, safe="/%:()',"), quote(u.query, safe="=&%+"), ""))
        try:
            with urllib.request.urlopen(urllib.request.Request(safe, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as r:
                raw, kind = r.read(8_000_000), r.headers.get_content_charset()
                if not _from(r.geturl(), TRUSTED + WIKIPEDIA):
                    raise ValueError("the page leads somewhere else")
            _pages[url] = letters(raw.decode(kind or "utf-8", errors="replace"))
        except Exception as e:  # noqa: BLE001 -- any reason means: not checked
            print(f"  can't open {url}: {type(e).__name__} {str(e)[:80]}")
            _pages[url] = None
    return _pages[url]


def entry_faults(e: dict) -> list[str]:
    """Is every fact really on the page it names?"""
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", str(e.get("id", ""))) or len(e["id"]) > 60:
        return ["the id must be short latin words with hyphens"]
    if e.get("kind") not in refill.KINDS:
        return ["unknown kind"]
    if e["kind"] == "problem":
        return [] if e.get("subject_en") and e.get("step") else ["a problem needs subject_en and step"]
    out = [f"{k} is missing" for k in ("facts", "sources", "names_ta", "hook") if not e.get(k)]
    out += ["careful is missing"] if "careful" not in e else []
    if out:
        return out
    sources = {s["n"]: s for s in e["sources"]}
    for n, s in sources.items():
        if not _from(s["url"], TRUSTED + WIKIPEDIA):
            out.append(f"source {n} is not one of the trusted sites: {s['url']}")
            continue
        parts = [letters(p) for p in re.split(r"\.\.\.|…", s.get("evidence", ""))]
        if min(map(len, parts)) < 12:
            out.append(f"source {n}: the evidence must be a longer exact quote")
        elif (text := page(s["url"])) is None:
            out.append(f"source {n} can't be opened now")
        elif not all(p in text for p in parts):
            out.append(f"source {n}: these words are not on the page: {s['evidence'][:80]}")
    if not any(_from(s["url"], TRUSTED) for s in sources.values()):
        out.append("Wikipedia alone is not enough")
    if len({f["n"] for f in e["facts"]}) != len(e["facts"]):
        out.append("two facts have the same number")
    for f in e["facts"]:
        used = [sources[n] for n in f.get("sources", []) if n in sources]
        if f.get("type") not in TYPES or not f.get("text"):
            out.append(f"fact {f['n']} has no text or an unknown type")
        if not used or len(used) != len(f["sources"]):
            out.append(f"fact {f['n']} names no source, or one that is not listed")
        elif f["type"] == "history" and len({urlsplit(s["url"]).hostname for s in used}) < 2:
            out.append(f"fact {f['n']} is history with one source: it needs two different sites, or the type 'reported'")
    if e["kind"] == "old_line":
        if not all(e.get(k) for k in ("line", "work_ta", "author_ta", "ref", "meaning")):
            out.append("an old line needs line, work_ta, author_ta, ref, meaning")
        elif re.search(r"[A-Za-z0-9]", e["line"]):
            out.append("the old line must be Tamil letters only")
        elif not any(_from(s["url"], TEXTS) and letters(e["line"]) in (page(s["url"]) or "") for s in sources.values()):
            out.append("the old line does not stand letter by letter in a published text among its sources")
    return out


def _words(t: str) -> set[str]:
    return set(re.findall(r"[\u0b80-\u0bff]+", t))


def faults(d: dict, known: dict[str, dict], ready: dict[str, dict]) -> tuple[dict, list[str]]:
    """The entry and what is wrong with this file ([] = take it)."""
    script, new = d["script"], d.get("entry") or {}
    name = d["id"]
    if name in ready:
        return known[name], ["is in the stock already"]
    if name in known:
        entry = known[name]                                   # the bank's own facts count, whatever the file says
    else:
        entry = new
        if entry.get("id") != name:
            return entry, ["the file is not named after its entry"]
        if wrong := entry_faults(entry):
            return entry, wrong
        if entry["kind"] == "old_line" and any(letters(entry["line"]) == letters(e.get("line", "")) for e in known.values()):
            return entry, ["this old line is in the bank already"]
    if missing := [k for k in write.SCHEMA["required"] if k not in script]:
        return entry, [f"missing field {k}" for k in missing]
    out = write.problems(script, entry, [r["title"] for r in ready.values()])
    for i, r in ready.items():
        a, b = _words(script["title"]), _words(r["title"])
        if len(a & b) > .7 * min(len(a), len(b)) and min(len(a), len(b)) > 2:
            out.append(f"the title is too much like that of {i}: {r['title']}")
        if letters(script["lines"][0]["text"]) == letters(r["lines"][0]["text"]):
            out.append(f"it opens with the same words as {i}")
    if not out:
        from autopilot.variety import make

        s = write.finished(script, entry, name)
        for x in s["shots"]:
            make._prompt(s, x)                                # raises when a picture names somebody unknown
    return entry, out


def stock() -> dict[str, dict]:
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(write.READY.glob("*.json"))}


def need(today: date | None = None) -> dict[str, int]:
    """How many scripts to write now of each kind, so that about KEEP are always waiting."""
    order = {l.split()[0]: l.split()[1:] for l in (write.READY / "order.txt").read_text(encoding="utf-8").splitlines() if l.strip()}
    used = max(0, ((today or date.today()) - FIRST_USED).days // 2 + BEFORE)
    left = {k: len(v) - used / len(order) for k, v in order.items()}
    want = {k: 0 for k in refill.KINDS}
    for _ in range(min(6, max(0, round(KEEP - sum(left.values()))))):
        k = min(refill.KINDS, key=lambda k: left[k] + want[k])
        want[k] += 1
    return want


def read(texts: dict[str, str]) -> list[dict]:
    out = []
    for f, t in sorted(texts.items())[:MOST]:
        name = f.rsplit("/", 1)[-1].removesuffix(".json")
        try:
            d = json.loads(t)
            out.append(dict(id=name, entry=d.get("entry"), script=d["script"]))
        except (ValueError, KeyError, AttributeError, TypeError) as e:
            print(f"❌ {name}: not a file of the agreed form ({type(e).__name__})")
    return out


def judge(files: list[dict]) -> list[tuple[dict, dict]]:
    urls = {s["url"] for d in files if isinstance(d["entry"], dict) for s in d["entry"].get("sources") or [] if isinstance(s, dict) and _from(str(s.get("url")), TRUSTED + WIKIPEDIA)}
    with ThreadPoolExecutor(8) as x:
        list(x.map(page, urls))
    known, ready, good = {e["id"]: e for es in refill.bank().values() for e in es}, stock(), []
    for d in files:
        try:
            entry, wrong = faults(d, known, ready)
        except Exception as e:  # noqa: BLE001 -- a malformed file must not stop the good ones
            entry, wrong = {}, [f"malformed: {type(e).__name__} {str(e)[:120]}"]
        print(f"{'❌' if wrong else '✅'} {d['id']}" + "".join(f"\n   - {w}" for w in wrong))
        if not wrong:
            good.append((d, entry))
            known[d["id"]], ready[d["id"]] = entry, d["script"]
    return good


def take(good: list[tuple[dict, dict]]) -> None:
    known = {e["id"] for es in refill.bank().values() for e in es}
    weekly, order = refill.BANK / "weekly.json", write.READY / "order.txt"
    entries = json.loads(weekly.read_text(encoding="utf-8")) if weekly.exists() else []
    lines = [l.split() for l in order.read_text(encoding="utf-8").splitlines() if l.strip()]
    for d, entry in good:
        if d["id"] not in known:
            entries.append(entry)
        next(l for l in lines if l[0] == entry["kind"]).append(d["id"])
        (write.READY / f"{d['id']}.json").write_text(json.dumps(d["script"], ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    if entries:
        weekly.write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    order.write_text("\n".join(map(" ".join, lines)) + "\n", encoding="utf-8", newline="\n")


def _git(*a: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True, encoding="utf-8", check=True).stdout


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "check"
    if what == "need":
        print(json.dumps(need()))
    elif what == "check":
        files = read({p.name: p.read_text(encoding="utf-8") for p in (ROOT / INCOMING).glob("*.json")})
        sys.exit(len(judge(files)) != len(files) or not files)
    elif what == "take":
        names = [n for n in _git("-c", "core.quotepath=off", "ls-tree", "--name-only", sys.argv[2], INCOMING + "/").splitlines() if n.endswith(".json")]
        have = stock()
        good = judge(read({n: _git("show", f"{sys.argv[2]}:{n}") for n in names if Path(n).stem not in have}))
        if good:
            take(good)
        print(f"{len(good)} new scripts taken from {sys.argv[2]}")
    else:
        sys.exit(__doc__)
