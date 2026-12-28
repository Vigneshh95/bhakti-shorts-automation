"""Whom the everyday Shorts speak to, and new difficulties to speak about without an end.

Every group gets its turn (refill.next_entry). When the bank's everyday problems run low, the free Gemini models think up
new ones for the groups that have the fewest, a second reading throws out weak, harmful and repeated ones, and the rest is
kept in murugan_kits/ideas.json in the private files, next to the ledger."""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

from shorts.log import log

PEOPLE = {
    "child": "children of 6 to 12, in villages and cities: school, friends, brothers and sisters, small and big fears",
    "teen": "pupils of 13 to 18: exams, being compared, phone, looks, friends, strict parents",
    "young": "Gen Z, 18 to 26: college, job hunting, rejection, comparing lives online, a breakup, their own path",
    "couple": "couples, newly married to forty years married: in-laws, small quarrels, two jobs, silence",
    "mother": "mothers and homemakers: unseen work, tiredness, guilt, dreams put away",
    "father": "fathers and earners in middle age: fees and loans, job loss, love they cannot say, no time",
    "elder": "grandmothers and grandfathers: loneliness, feeling useless, memory, phones, children far away",
    "village": "farmers, labourers, fishers, weavers, shepherds, small shopkeepers: rain, prices, children leaving",
    "city": "delivery riders, auto drivers, guards, cleaners, vendors, office and IT workers: traffic, night shifts, strangers next door",
    "working_woman": "women who work outside: nurses, teachers, tailors, factory and office workers: two shifts, being talked over",
    "away": "people far from home, from and in every state of India or abroad: migrant workers, hostels, soldiers, another language",
    "heavy": "heavy hearts: grief, illness at home, a parent who drinks, debt and shame, disability, what relatives say, an old mistake",
}
LOW, NEW = 40, 12          # below LOW unused problems, one request thinks up NEW more


def ideas_file() -> Path:
    from autopilot.variety import make
    return make.KITS / "ideas.json"


def ideas() -> list[dict]:
    return json.loads(ideas_file().read_text(encoding="utf-8")) if ideas_file().exists() else []


SYSTEM = """You collect everyday difficulties for tiny Tamil films in which baby Murugan listens to an ordinary person and gives one warm piece of advice.
Viewers: families from every part of India, rich and poor, village and city, 8 to 80. A good difficulty is one that millions live with now and hardly anyone says aloud.
- subject_en: one sentence: who (age, work, place) and the exact small moment that hurts. Not a topic ("loneliness") but the moment ("she lays two plates, then puts one back").
- advice_en: what a wise small child would say to them, one plain sentence, through a thing that is in the scene; never a saying, never "you should always".
- step: one small thing that person does today; it may leave the trouble unsolved.
- id: two to four latin words with hyphens.
Never: self-harm, violence shown, medicine, cures, money tips, politics, blame on a religion, caste, state, sex or profession, bearing being hurt, promises of luck, marks, jobs or children.
For heavy troubles the step is to tell one trusted person or to ask for help. Mix funny, tender and heavy; men and women; regions and kinds of work. Nothing like the list of used ones."""
JUDGE = """You are a strict editor. For each idea say keep=true only if ALL hold: it is a concrete moment, not a topic; many people would think "that is me"; the advice is
kind, wise and safe for a person in that trouble; the step can be done today; nobody is made to look low; and neither its trouble nor its advice is nearly the same as a used
one or an earlier one in this list."""


def _words(t: str) -> set[str]:
    return {w[:6] for w in re.findall(r"[a-z]{4,}", t.lower())}


def faults(e: dict, known: list[dict]) -> str:
    """What can be seen without a reader ("" = nothing)."""
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)+", e["id"]) or len(e["id"]) > 50 or e["id"] in {k["id"] for k in known}:
        return "the id"
    if e["people"] not in PEOPLE or min(len(e[k]) for k in ("subject_en", "advice_en", "step")) < 20:
        return "a field"
    mine = _words(e["subject_en"])
    if any(len(mine & (w := _words(k["subject_en"]))) > .6 * max(1, min(len(mine), len(w))) for k in known):
        return "like an earlier one"
    return ""


def think_up(entries: list[dict], unused: list[dict]) -> list[dict]:
    """New everyday problems for the groups with the fewest unused ones; saved and returned. Raises Wait when no model answers."""
    from autopilot.variety import write
    from autopilot.variety.write import _list, _obj, _S

    have = Counter(e.get("people") for e in unused)
    groups = sorted(PEOPLE, key=lambda g: have[g])[:4]
    used = "\n".join(f"- {e['subject_en']}" for e in entries[-400:])
    idea = _obj(id=_S, people={"type": "string", "enum": groups}, subject_en=_S, advice_en=_S, step=_S)
    got = write.ask(SYSTEM, f"Think up {NEW} new ones, {NEW // len(groups)} for each of these groups:\n" + "\n".join(f"- {g}: {PEOPLE[g]}" for g in groups) + f"\n\nUSED ONES\n{used}", _obj(ideas=_list(idea)))["ideas"]
    good = []
    for e in got:
        if why := faults(e, entries + good):
            log.info("  idea %s left out: %s", e["id"], why)
        else:
            good.append(dict(id=e["id"], kind="problem", **{k: e[k] for k in ("people", "subject_en", "advice_en", "step")}))
    if good:
        kept = write.ask(JUDGE, f"USED ONES\n{used}\n\nIDEAS\n{json.dumps(good, ensure_ascii=False, indent=1)}", _obj(ideas=_list(_obj(id=_S, keep={"type": "boolean"}, why=_S))))["ideas"]
        keep = {k["id"] for k in kept if k["keep"]}
        good = [e for e in good if e["id"] in keep]
    if good:
        ideas_file().parent.mkdir(parents=True, exist_ok=True)
        ideas_file().write_text(json.dumps(ideas() + good, ensure_ascii=False, indent=1), encoding="utf-8")
    log.info("▶ %d new everyday problems thought up", len(good))
    return good
