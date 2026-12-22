"""The source texts of the epics series, split into chapters (public domain, Project Gutenberg):

- Vyasa's Mahabharata, K. M. Ganguli's complete English prose translation (1883-96): ebooks
  15474-15477, books 1-18, chapters ("SECTION I" ...).
- Valmiki's Ramayana, R. T. H. Griffith's English verse translation (1870-74): ebook 24869,
  books ("BOOK II.") and cantos ("Canto I. Nárad.").

The raw files live in the private assets repo (sources/epics/raw); `python -m stories.epic_sources`
writes sources/epics/mahabharata.json and ramayana.json: [{"id", "book", "book_name", "section",
"title", "text"}]. A story is always written from its own chapters (stories/epics.py)."""
from __future__ import annotations

import json
import re
from pathlib import Path

from shorts.config import ROOT

# on the laptop in sources/epics; on the cloud machine in the private files' checkout
FOLDER = next((p for p in (ROOT / "sources" / "epics", ROOT / ".cache" / "assets_repo" / "sources" / "epics")
               if (p / "mahabharata.json").exists()), ROOT / "sources" / "epics")
RAW = FOLDER / "raw"
MAHA_FILES = ["pg15474.txt", "pg15475.txt", "pg15476.txt", "pg15477.txt"]
RAMA_FILE = "pg24869.txt"
_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


def roman(s: str) -> int:
    n, prev = 0, 0
    for ch in reversed(s.upper()):
        v = _ROMAN[ch]
        n, prev = (n - v, prev) if v < prev else (n + v, v)
    return n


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
    lines = _body((RAW / RAMA_FILE).read_text(encoding="utf-8", errors="replace")).splitlines()
    # the contents at the top list the cantos indented; the body's headings start the line
    first = next(i for i, l in enumerate(lines) if re.match(r"Canto I\. ", l))
    names = {1: "Bala Kanda", 2: "Ayodhya Kanda", 3: "Aranya Kanda", 4: "Kishkindha Kanda", 5: "Sundara Kanda",
             6: "Yuddha Kanda", 7: "Uttara Kanda"}
    out, book, cur, marked = [], 1, None, False
    for line in lines[first:]:
        s = line.strip() if not line.startswith(" ") else "  "
        if s.startswith("INDEX OF PRINCIPAL NAMES") or s == "Footnotes":
            break
        m = re.fullmatch(r"BOOK ([IVX]+)\.?", s)
        if m:
            book, marked = roman(m.group(1)), True
            continue
        m = re.match(r"Canto ([IVXLC]+)\.\s*(.*)", s)
        if m:
            n = roman(m.group(1))
            if n == 1 and out and not marked:
                book += 1                      # a new book whose heading line wasn't found
            marked = False
            cur = {"id": f"RAM {book}.{n}", "book": book, "book_name": names.get(book, f"Book {book}"),
                   "section": n, "title": re.sub(r"\(\d+\)", "", m.group(2)).strip(" ."), "text": []}
            out.append(cur)
            continue
        if cur is not None:
            cur["text"].append(line)
    for c in out:
        c["text"] = re.sub(r"\(\d+\)", "", re.sub(r"\n{3,}", "\n\n", "\n".join(c["text"]))).strip()
    return out


def load(epic: str) -> list[dict]:
    return json.loads((FOLDER / f"{epic}.json").read_text(encoding="utf-8"))


def chapters(epic: str, book: int, first: int, last: int | None = None) -> list[dict]:
    last = last or first
    return [c for c in load(epic) if c["book"] == book and first <= c["section"] <= last]


if __name__ == "__main__":
    for epic, fn in (("mahabharata", split_mahabharata), ("ramayana", split_ramayana)):
        rows = fn()
        (FOLDER / f"{epic}.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        books = sorted({r["book"] for r in rows})
        print(epic, len(rows), "chapters, books", books)
