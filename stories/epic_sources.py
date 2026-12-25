"""The source texts of the epics series, split into chapters (public domain, Project Gutenberg):

- Vyasa's Mahabharata, K. M. Ganguli's complete English prose translation (1883-96): ebooks
  15474-15477, books 1-18, chapters ("SECTION I" ...).
- Valmiki's Ramayana, Manmatha Nath Dutt's English prose translation (1889-94): ebooks 57265,
  57826, 60188, 62496, all seven books, sections ("SECTION I."). It replaced Griffith's shortened verse
  on 25 Dec 2026 (Griffith left out whole cantos, Rama's description and book 7).
- sanskrit/: the critical editions (Pune, Baroda) to check names, looks and events; never published.

The raw files live in the private assets repo (sources/epics/raw); `python -m stories.epic_sources`
writes (and `... find "peacock"` searches everything) sources/epics/mahabharata.json and ramayana.json: [{"id", "book", "book_name", "section",
"title", "text"}]. A story is always written from its own chapters (stories/epics.py)."""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

from shorts.config import ROOT

# on the laptop in sources/epics; on the cloud machine in the private files' checkout
FOLDER = next((p for p in (ROOT / "sources" / "epics", ROOT / ".cache" / "assets_repo" / "sources" / "epics")
               if (p / "mahabharata.json").exists()), ROOT / "sources" / "epics")
RAW = FOLDER / "raw"
MAHA_FILES = ["pg15474.txt", "pg15475.txt", "pg15476.txt", "pg15477.txt"]
RAMA_FILES = [("pg57265.txt", [1, 2]), ("pg57826.txt", [3, 4, 5]), ("pg60188.txt", [6]), ("pg62496.txt", [7])]
_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


def roman(s: str) -> int:
    n, prev = 0, 0
    for ch in reversed(s.upper()):
        v = _ROMAN[ch]
        n, prev = (n - v, prev) if v < prev else (n + v, v)
    return n


_C_FOR_S = re.compile(r"\b(?:Dacarath|Dacanan|Dacagriv|Kaucaly|Vicwa|Kucik|Kucanabh|Kucadhwaj|Kucacw|Kuca\b|Kailaca|Tricir|Tricanku|Kacyap|Kocala|"
                      r"Vaicrav|Vicrav|Kaucik|Ancum|Vicala|Siddhacram|Panaca|Sudarcan|Acwi|Acwapat|Sincap|Mahecwar|Kincuk|Vaicwan|Kecini|Kecav)")


def plain(text: str) -> str:
    """Dutt's "Da\u00e7aratha", "Vi\u00e7w\u0101mitra" as Dasaratha, Viswamitra: names can be searched and read."""
    text = unicodedata.normalize("NFD", text.replace("\u00e7", "s").replace("\u00c7", "S"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return _C_FOR_S.sub(lambda m: m.group(0).replace("c", "s"), text)        # the ebook lost most cedillas: "Dacaratha"


def find(pattern: str) -> None:
    """Every place in both books and in the Sanskrit critical editions where the pattern stands (accents may be left out)."""
    for epic in ("mahabharata", "ramayana"):
        for c in load(epic):
            text = re.sub(r"\s+", " ", plain(c["text"]))
            for m in re.finditer(pattern, text, re.I):
                print(f"[{c['id']}] ...{text[max(0, m.start() - 200):m.end() + 200]}...\n")
    for path in sorted((FOLDER / "sanskrit").rglob("*.txt")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.startswith("%") and re.search(pattern, plain(line), re.I):
                print(f"[{path.parent.name} {path.stem}] {line}")


def sanskrit(ref: str) -> str | None:
    """"PUNE 13135047" or "BARODA 2002033": the verse of the critical edition; None where the files are not present."""
    where, verse = ref.split()
    name = f"mbh_pune/MBh{verse[:2]}.txt" if where == "PUNE" else f"ram_baroda/Ram0{verse[0]}.txt"
    path = FOLDER / "sanskrit" / name
    if not path.exists():
        return None
    return " ".join(l.split(" ", 1)[1] for l in path.read_text(encoding="utf-8").splitlines() if l.startswith(verse))


def _body(text: str) -> str:
    """Only the book itself (Gutenberg's header and licence cut off)."""
    start = re.search(r"\*\*\* ?START OF (THE|THIS) PROJECT GUTENBERG.*?\*\*\*", text)
    end = re.search(r"\*\*\* ?END OF (THE|THIS) PROJECT GUTENBERG", text)
    return text[start.end() if start else 0: end.start() if end else len(text)]


def split_mahabharata() -> list[dict]:
    out, book, book_name, expect = [], 0, "", 1
    for name in MAHA_FILES:
        lines = _body((RAW / name).read_text(encoding="utf-8", errors="replace")).splitlines()
        cur = None
        for i, line in enumerate(lines):
            s = line.strip()
            m = re.fullmatch(r"BOOK (\d+)", s)
            if m:
                book = int(m.group(1))
                book_name = next((l.strip().title() for l in lines[i + 1:i + 8]
                                  if l.strip().upper().endswith("PARVA")), f"Book {book}")
                expect = 1
                continue
            m = re.fullmatch(r"SECTION ([IVXLCDM]+)", s)
            n = roman(m.group(1)) if m else None
            if n is None and re.fullmatch(r"\d{1,3}", s) and int(s) == expect:
                n = int(s)                      # books 8-11, 16-18 number their chapters "1", "2" ...
            if n is not None:
                expect = n + 1
                cur = {"id": f"MBH {book}.{n}", "book": book, "book_name": book_name,
                       "section": n, "title": "", "text": []}
                out.append(cur)
                continue
            if cur is not None:
                cur["text"].append(line)
    for c in out:
        c["text"] = re.sub(r"\n{3,}", "\n\n", "\n".join(c["text"])).strip()
    return [c for c in out if len(c["text"]) > 200]


def split_ramayana() -> list[dict]:
    names = {1: "Bala Kanda", 2: "Ayodhya Kanda", 3: "Aranya Kanda", 4: "Kishkindha Kanda", 5: "Sundara Kanda",
             6: "Yuddha Kanda", 7: "Uttara Kanda"}
    head = re.compile(r"SECTI[O0]N\s+([IVXLCN]+)\.?\s*(?:\[\d+\])?\s*$")      # the contents at the top are indented
    out = []
    for name, books in RAMA_FILES:
        lines = _body((RAW / name).read_text(encoding="utf-8", errors="replace")).splitlines()
        fix = {"XXXN": "XXXII", "LXIXII": "LXXII"}                                   # misprints of the ebook
        heads = [(i, roman(fix.get(m.group(1), m.group(1)))) for i, l in enumerate(lines) if (m := head.match(l))]
        at, prev = 0, 0
        for k, (i, n) in enumerate(heads):
            before, after = heads[k - 1][1] if k else 0, heads[k + 1][1] if k + 1 < len(heads) else 0
            if n == 1 and prev > 1:
                at, prev = at + 1, 0
            elif not (n in (before + 1, after - 1) and abs(n - prev - 1) <= 2):
                n = prev + 1                    # a misprinted number: its neighbours decide
            prev = n
            text = "\n".join(lines[i + 1:heads[k + 1][0] if k + 1 < len(heads) else len(lines)])
            text = re.sub(r"(?m)^\s+\[\d+\] (?:.+\n?)+", "", text)                # footnotes
            text = re.sub(r"\[\d+\]|_", "", re.sub(r"\n{3,}", "\n\n", text)).strip()
            out.append({"id": f"RAM {books[at]}.{n}", "book": books[at], "book_name": names[books[at]],
                        "section": n, "title": "", "text": plain(text)})
    return out


def load(epic: str) -> list[dict]:
    return json.loads((FOLDER / f"{epic}.json").read_text(encoding="utf-8"))


def chapters(epic: str, book: int, first: int, last: int | None = None) -> list[dict]:
    last = last or first
    return [c for c in load(epic) if c["book"] == book and first <= c["section"] <= last]


if __name__ == "__main__":
    if sys.argv[1:2] == ["find"]:
        sys.stdout.reconfigure(encoding="utf-8")
        find(sys.argv[2])
        sys.exit()
    for epic, fn in (("mahabharata", split_mahabharata), ("ramayana", split_ramayana)):
        rows = fn()
        (FOLDER / f"{epic}.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        books = sorted({r["book"] for r in rows})
        print(epic, len(rows), "chapters, books", books)
