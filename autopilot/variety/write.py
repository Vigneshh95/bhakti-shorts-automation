"""Writes one Short from one entry of the bank (bank/*.json: facts checked by hand against their sources).

The writer may only tell what the entry says. Three gates, all of which must pass: mechanical checks here, a fact
reader who must find every claim in the entry, and an editor who judges whether anyone would watch it. Only the good
Gemini models write and judge; when their free requests are used up the work waits for the next run (Wait)."""
from __future__ import annotations

import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

from autopilot.http import ProviderError
from autopilot.providers import gemini
from autopilot.settings import api_key
from shorts.log import log

DRAFTS = 4
SECONDS = (33.0, 54.0)          # YouTube Shorts of ours are 35-50 s; under 30 s felt too short to the owner
CHARS_A_SECOND = 13.8           # measured on the first five
MODELS = ["gemini-3.7-flash", "gemini-3.6-flash", "gemini-3.5-flash"]     # 3.8 stays free for the daily Shorts and the films, which ask it first
LIGHT = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]                # far more free requests: enough for looking at pictures (tested 27 Dec 2026)
KEYS = ["GEMINI_API_KEY"]            # never the stories' key: their films need all of it

VOICES = {"Iapetus": "man, storyteller", "Charon": "man, deep", "Orus": "man, thirties", "Algenib": "old man",
          "Sulafat": "woman, warm storyteller", "Aoede": "woman, thirties", "Autonoe": "young woman", "Gacrux": "old woman",
          "Zephyr": "child"}
MUSIC = {"childhood_1": "playful, light", "hiding_1": "quiet mystery", "hiding_2": "night, secret, tender", "painful_journey_1": "long hard road",
         "miracle_1": "wonder, the divine appears", "wise_ending_1": "calm, wise close", "forgiveness_1": "warm, moved to tears",
         "forgiveness_2": "gentle, family", "hermitage_1": "forest, sage, stillness", "hero_motif_1": "brave, rising",
         "royal_judgment_1": "court, dignity", "lonely_grief_1": "sad, alone"}
AMBIENCE = ["none", "night", "sea", "river", "rain", "wind", "forest_day", "hall"]


class Wait(RuntimeError):
    """A free allowance is used up: nothing is wrong, the next run carries on."""


class NoScript(RuntimeError):
    """No draft about this entry passed: another entry is taken."""


_used_up: set[tuple[str, str]] = set()
_failed: Counter = Counter()          # model -> times it was too busy in this run: the others are asked first


def ask(system: str, user: str, schema: dict, images: list | None = None, models: list[str] | None = None) -> dict:
    """The first good model that answers. A busy one is passed over at once; when all are busy, all are tried again after a rest."""
    last = "no key is set"
    for rest in (0, 15, 30, 60, 180, 300) if models == LIGHT else (0, 60, 180, 300, 600):
        time.sleep(rest)
        left = [(k, m) for k in KEYS if api_key(k) for m in models or MODELS if (k, m) not in _used_up]
        if not left:
            break
        for key, model in sorted(left, key=lambda k: _failed[k[1]]):
            try:
                return gemini.complete_json(model, system, user, schema, images=images, key_name=key, retries=0)
            except (ProviderError, json.JSONDecodeError) as e:
                last = str(e).splitlines()[0][:140]
                if "used up" in last or "free tier" in last:
                    _used_up.add((key, model))
                else:
                    _failed[model] += 1
                log.info("  %s can't answer now: %s", model, last)
    raise Wait(f"no model answers now ({last})")


KINDS = {
    "problem": """KIND: an everyday problem. One real difficulty of one real kind of person, invented as a tiny scene, and what Murugan says to them.
- Someone who lives with this must think "that is me" in the first five seconds: name the exact small moment that hurts (what is on the plate, whose slipper, what the boss
  said), not the topic. The entry says who they are and where they live; their words, work, house and clothes are those of such a person.
- Baby Murugan (id "murugan") is with them as a friend: the child who once taught his own father. First he hears them and asks one innocent or funny question. Then comes HIS
  ADVICE, the heart of the Short: one or two short lines, from him, warm and plain, that a grandmother could repeat to someone tomorrow. He says it through a thing in the scene
  (the kolam, the cycle, the seed), as a small child sees it, never as a teacher: no "you should always", no list, no saying, no scolding.
- After it the person does one small thing that anybody could do today; end on that act, a look or a laugh. The trouble need not be solved. Nobody sums up.
- Funny where the trouble is small, quiet where it is heavy. Never laugh at the person, their work, body, money, caste, faith, language or state. Nobody is the villain.
- Heavy troubles (grief, illness, drink at home, debt, fear of someone): no cure, no blame, no "it will all be fine"; the small thing is to tell one person they trust or to ask
  for help. No one is told to bear being hurt. No medicine, no money tips, no promise that prayer brings luck, marks, a job or a child.
- Spoken Tamil as families talk at home ("பண்றது", "கேக்குறேன்"), not written Tamil.
- It happens today: today's clothes, rooms and work. A phone may be held or lie there; a screen, writing or a logo is never shown.""",
    "question": """KIND: a question about Murugan or his worship. Someone inside the picture, or a storyteller who speaks straight to the viewer, asks what
people half know; the answer comes in steps and the best part comes last. Admit early what everyone already knows, then give the part they don't.""",
    "temple": """KIND: a real temple. ONE storyteller, low and gripping, as if telling a true mystery at night. No child, no quiz. Start with the odd thing itself.
End on the object or the act, with nothing after it. The pictures are paintings: show the place as the entry says it looks.""",
    "old_line": """KIND: an old Tamil line. Tell the TRUE background of the line from the entry (who says it to whom, what is happening in the poem) or, for a line of
wisdom, one small quiet everyday moment without names that the line fits. Few words, much silence. The line itself is read ONCE, as the very LAST line, exactly
as given, by a storyteller. The line just before it says whose line it is (poet or work). Do not explain it afterwards.""",
    "story": """KIND: a story from the old books or from a devotee's life. Tell only what the entry tells. Let the people in it act and speak in short lines; what they
say must be only what the facts say happened, put into plain words. Start in the middle of the most gripping moment. End on the turn, not on a moral.""",
}

SYSTEM = """You write a {lo:.0f}-{hi:.0f} second Tamil YouTube Short for BrahmaNadagam, a devotional channel about Lord Murugan. It is a small film: painted still
pictures, acted voices, music. Viewers: Tamil families from 15 to 80; one thumb away from the next video. An elder who knows the books must find nothing wrong.

{kind}

TRUTH (the most important rule)
- Every claim about Murugan, a temple, a text, a person or a custom comes from the numbered FACTS of the entry. Add nothing: no date, number, name, reason,
  feeling of a real person, "oldest", "only", "largest", or proof. What the entry does not say, you do not say.
- What the entry calls legend is told as legend (என்பார்கள், என்பது ஐதீகம், தல வரலாறு சொல்கிறது);
  what it calls "reported" rests on one source: leave it out, or tell it as what people say. Obey every item of "careful".
- Give for each line the numbers of the facts it uses; an empty list only for a line that claims nothing. (An everyday problem has no facts.)
- Use the Tamil spellings of names given in the entry. No promise of cures, money or luck; no self-harm (leave that part of a life out). Nothing against any religion or community.

HOW IT HOLDS PEOPLE
- Line 1 is the hook: at most 9 words, already inside the situation, no greeting, no "do you know", no channel name.
- Something new every 5-6 seconds. One turn that changes how the start is understood. The ending stays in the air; no "like and subscribe", no summary.
- Short sentences that a mother cooking can follow by ear. One idea a line. Natural Tamil, never translated English. One spelling: கோவில்.
- 7 to 11 lines, together {cl} to {ch} letters (spaces counted). Tamil script only: no English letters, no digits (write numbers as words).

FIELDS
- title: 25-65 letters, Tamil, leads with the day's message or its puzzle, true, no hashtag, no emoji.
- description_ta: 2 sentences. description_en: 1 sentence. hook: 1-3 Tamil words shown big at the start. tag: "" or up to 4 Tamil words that name the source or place.
- cast: 1-3 people who speak or are painted; at most three voices in all, Murugan counted. id = short latin word. "murugan" (speaking) needs no entry: he is known. voice from: {voices}. No two people share a voice.
  who = age, manner, mood for the voice actor (English). look = "Full-length portrait of ...: face, hair, exact clothes with colours, bare feet. Plain pale background."
  ("" for someone who is only heard). Old Tamil country dress; a woman's blouse and sari, a man's veshti; saints and sages as the entry's "show" says.
- lines: who, text, tone (English acting note: feeling, pace), gap = silence after it in seconds (0.2 normal, up to 1.5 after a turn, 2.5 after the last), facts.
- shots: 7 to 10 pictures. line = the line number (from 0) at which it appears, word = the word of that line (0 = its start). The first is line 0, word 0. No picture
  stays longer than about 7 seconds, and each shows what is being said just then, but never gives the ending away early.
  prompt (English) = one frozen moment that a painter can paint: who, where, what each hand does, light. Name people as {{id}} and list them in cast. At most 2 people
  with a full role. Baby Murugan = {{god}}; dressed as a plain cowherd boy = {{boy}}; put "god" or "kid" in cast for them. He is always about five years old: where
  the story has him as a grown youth or a bridegroom, don't draw him; show his golden vel and the blue peacock. End with "Only one person." / "Only these two people." /
  "No people." No writing, screens, maps, crosses, clocks; no violence, blood or weapons used on anyone. Things that hang, lean or are held say by what.
- music: 1-2 pieces: track from: {music}; line where it starts (the first at 0). ambience from: {ambience}. quiet: line numbers where the music stops (a joke or a hush), or [].
"""

_S = {"type": "string"}
_I = {"type": "integer"}


def _obj(**p) -> dict:
    return {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}


def _list(items: dict) -> dict:
    return {"type": "array", "items": items}


SCHEMA = _obj(title=_S, description_ta=_S, description_en=_S, hook=_S, tag=_S,
              cast=_list(_obj(id=_S, name=_S, voice={"type": "string", "enum": list(VOICES)}, who=_S, look=_S)),
              lines=_list(_obj(who=_S, text=_S, tone=_S, gap={"type": "number"}, facts=_list(_I))),
              shots=_list(_obj(line=_I, word=_I, cast=_list(_S), prompt=_S)),
              music=_list(_obj(track={"type": "string", "enum": list(MUSIC)}, line=_I)),
              ambience={"type": "string", "enum": AMBIENCE}, quiet=_list(_I), search_words=_list(_S))

FACTS_SYSTEM = """You are the fact reader of a devotional channel. You trust nobody. You get one checked ENTRY (facts with their sources, "careful") and a SCRIPT.
List every claim the script makes about a god, temple, text, poet, person, place, custom, date or number: in the lines, title, hook, tag, descriptions and in what the
pictures show. For each: is it supported by the entry? supported=false when the entry does not say it, says it less strongly, or calls it legend, reported or disputed while the
script states it as plain fact; when a "careful" item is broken; when a name is spelt differently from names_ta; when a quoted line differs by even one letter.
Plain emotions, everyday actions and questions that claim nothing are not claims. For an invented everyday story there is no entry: then only claims about gods,
temples, scriptures, health, law or money count, and each must be common Hindu knowledge and harmless.
respectful=false if anything makes a god, saint, religion, caste, region or woman look foolish or low, or promises cures, money or luck."""
FACTS_SCHEMA = _obj(claims=_list(_obj(where=_S, claim=_S, supported={"type": "boolean"}, why=_S)), respectful={"type": "boolean"}, note=_S)

EDITOR_SYSTEM = """You are a hard Tamil editor of short films, a native speaker from Madurai. Judge the script as a mother of 34 with one thumb on the screen would HEAR it.
Give scores 1-10 (7 = good enough to publish, 9 = people send it to someone):
- hook: would she stop at the first line?
- pull: does every line make her want the next one; is there a real turn; no sag, no lecture, no repeated idea?
- tamil: is it how Tamils really say it aloud: right grammar, one register for each speaker, no translated English, no stiff book words in a home, easy to follow by ear?
- ending: does it land, and stop there?
- heart: would the very person it is about feel understood, not lectured? In an everyday problem: does Murugan himself give one clear, warm piece of advice that is wise, safe and
  worth telling someone tomorrow? (Under 7 when there is none, or when it is a saying or a sermon. In the other kinds: does it move?)
- pictures: do the shots show what is said at that moment, can each be painted as described, and do they keep the secret until its line?
problems: every concrete fault with the line number and a better wording. Be specific. Do not praise."""
EDITOR_SCHEMA = _obj(hook=_I, pull=_I, tamil=_I, ending=_I, heart=_I, pictures=_I, problems=_list(_S))
PASS = 7


def seconds(d: dict) -> float:
    return sum(len(l["text"]) for l in d["lines"]) / CHARS_A_SECOND + sum(l["gap"] for l in d["lines"]) + 1.1


def _squash(t: str) -> str:
    return re.sub(r"[\s.,;:!?…'\"“”‘’-]+", "", t)


def problems(d: dict, entry: dict, recent: list[str]) -> list[str]:
    """What can be checked without a reader."""
    out, lines, cast = [], d["lines"], {c["id"]: c for c in d["cast"]}
    for i, l in enumerate(lines):
        l["gap"] = min(2.8, max(.15, float(l["gap"])))
        if re.search(r"[A-Za-z0-9०-९௦-௯]", l["text"]):
            out.append(f"line {i} has English letters or digits: Tamil words only")
        if not re.search(r"[\u0b80-\u0bff]", l["text"]):
            out.append(f"line {i} has no Tamil")
        if len(l["text"]) > 130:
            out.append(f"line {i} is too long to say in one breath ({len(l['text'])} letters): split it")
        if l["who"] != "murugan" and l["who"] not in cast:
            out.append(f"line {i}: the speaker {l['who']} is not in cast")
        if entry["kind"] != "problem" and any(n not in {f["n"] for f in entry.get("facts", [])} for n in l["facts"]):
            out.append(f"line {i} names a fact number the entry does not have")
    if not 6 <= len(lines) <= 13:
        out.append(f"{len(lines)} lines: write 7 to 11")
    lines[-1]["gap"] = max(1.8, lines[-1]["gap"])
    s = seconds(d)
    if not SECONDS[0] <= s <= SECONDS[1]:
        out.append(f"it would last about {s:.0f} s; it must last {SECONDS[0] + 3:.0f} to {SECONDS[1] - 4:.0f} s: {'say more, with a real extra step in the story' if s < SECONDS[0] else 'cut'}")
    if len(lines[0]["text"].split()) > 11:
        out.append("the first line is too long for a hook (at most 9 words)")
    if len({l["who"] for l in lines}) > 3:
        out.append("more than three speakers")
    voices = [c["voice"] for c in d["cast"] if c["id"] in {l["who"] for l in lines}]
    if len(set(voices)) < len(voices):
        out.append("two speakers share a voice")
    if not 20 <= len(d["title"]) <= 70 or re.search(r"[#A-Za-z]", d["title"]) or not re.search(r"[\u0b80-\u0bff]", d["title"]):
        out.append("the title must be Tamil, 25-65 letters, without hashtag or English")
    if any(_squash(d["title"]) == _squash(t) for t in recent):
        out.append("this title was used before")
    if not 1 <= len(d["hook"].split()) <= 4 or len(d["hook"]) > 24:
        out.append("hook: 1-3 short Tamil words")
    if len(d["tag"]) > 34:
        out.append("tag is too long")
    if entry["kind"] == "temple" and len({l["who"] for l in lines}) != 1:
        out.append("a temple Short has exactly one storyteller")
    if entry["kind"] == "problem" and "murugan" not in {l["who"] for l in lines}:
        out.append("baby Murugan must speak in it")
    if entry["kind"] == "old_line":
        if _squash(lines[-1]["text"]) != _squash(entry["line"]):
            out.append(f"the last line must be exactly the old line and nothing else: {entry['line']}")
        elif sum(_squash(entry["line"]) in _squash(l["text"]) for l in lines) > 1:
            out.append("the old line is read more than once")
        else:
            lines[-1]["text"] = entry["line"]
    shots = d["shots"]
    if not 6 <= len(shots) <= 11:
        out.append(f"{len(shots)} pictures: give 7 to 10")
    if shots and (shots[0]["line"], shots[0]["word"]) != (0, 0):
        shots[0]["line"] = shots[0]["word"] = 0
    order = [(x["line"], x["word"]) for x in shots]
    if order != sorted(set(order)):
        out.append("the pictures must come in order, each at its own word")
    for k, x in enumerate(shots):
        if not (0 <= x["line"] < len(lines) and 0 <= x["word"] < len(lines[x["line"]]["text"].split())):
            out.append(f"picture {k} starts at a word that does not exist")
        if "boy" not in cast:
            x["prompt"] = x["prompt"].replace("{kid}", "{boy}")
        named = list(dict.fromkeys(re.findall(r"\{(\w+)\}", x["prompt"])))
        x["cast"] = ["kid" if n == "boy" and "boy" not in cast else n for n in named]          # exactly the people its prompt names
        if len(named) > 3:
            out.append(f"picture {k} has too many people with a full role: at most 2")
        if re.search(r"silver[^.;]{0,50}\b(spear|vel|blade)\b|\b(spear|vel|blade)\b[^.;]{0,50}silver", x["prompt"], re.I):
            out.append(f"picture {k}: the vel is all gold")
        for c in x["cast"]:
            if c == "murugan" or (c not in ("god", "kid") and c not in cast):
                out.append(f"picture {k}: {{{c}}} is nobody in cast (Murugan is {{god}} or {{boy}})")
        for c in x["cast"]:
            if c in cast and len(cast[c]["look"]) < 40:
                out.append(f"picture {k}: {c} needs a full look in cast")
    if {"god", "kid"} <= {c for x in shots for c in x["cast"]} and entry["kind"] == "problem":
        out.append("in an everyday story Murugan is {god} in every picture")
    if not d["music"] or d["music"][0]["line"] != 0 or [m["line"] for m in d["music"]] != sorted({m["line"] for m in d["music"]}) \
            or d["music"][-1]["line"] >= len(lines):
        out.append("music: the first piece at line 0, the next at a later line")
    if any(q >= len(lines) or q < 0 for q in d["quiet"]):
        out.append("quiet names a line that does not exist")
    return list(dict.fromkeys(out))


NOTE = {"problem": "இது கற்பனைக் கதை.", "temple": "படங்கள் ஓவியங்கள், உண்மைப் புகைப்படங்கள் அல்ல.",
        "question": "படங்கள் கற்பனைச் சித்திரிப்பு.", "old_line": "படங்கள் கற்பனைச் சித்திரிப்பு.", "story": "உரையாடல் எளிய தமிழில் எங்கள் சொற்களில்."}


def finished(d: dict, entry: dict, name: str) -> dict:
    """The writer's answer in the form make.py works with (as in scripts/*.toml)."""
    used = {l["who"] for l in d["lines"]}
    cast = {c["id"]: {k: c[k] for k in ("name", "voice", "who", "look")} for c in d["cast"]}
    names = [c["name"] for c in cast.values()]
    for i, c in enumerate(cast.values()):                    # the speech model tells speakers apart by name
        c["name"] = c["name"] if names.count(c["name"]) == 1 and c["name"] != "Murugan" else f"{c['name']} {i + 1}"
    if "murugan" in used:
        cast["murugan"] = dict(name="Murugan", voice="Leda", pitch=2.2,
                               who="baby Lord Murugan: a bright, mischievous five-year-old boy with a smile in his voice")
    # one speech request takes at most two speakers
    lines, chunk, who, size = [], 0, set(), 0
    for l in d["lines"]:
        if len(who | {l["who"]}) > 2 or size + len(l["text"]) > 400:
            chunk, who, size = chunk + 1, set(), 0
        who, size = who | {l["who"]}, size + len(l["text"])
        lines.append(dict(who=l["who"], text=l["text"].strip(), tone=l["tone"], gap=l["gap"], chunk=chunk))
    sources = [s["title"].strip() for s in entry.get("sources", [])][:3]
    verse = re.search(r"\d+", entry.get("ref", ""))
    whose = f"{entry['author_ta']}, {entry['work_ta']}{' ' + verse[0] if verse and 'about' not in entry['ref'] else ''}. " if entry["kind"] == "old_line" else ""
    note = whose + NOTE[entry["kind"]] + " படங்களும் குரல்களும் AI உதவியுடன் உருவாக்கப்பட்டவை." + (f"\nஆதாரம்: {'; '.join(sources)}" if sources else "")
    words = [w.lstrip("#").strip() for w in d["search_words"] if w.strip()]
    return dict(id=name, kind=entry["kind"], source=entry["id"], title=d["title"].strip(), description=f"{d['description_ta'].strip()}\n{d['description_en'].strip()}",
                note=note, hashtags=["#முருகன்", "#Murugan", {"temple": "#MuruganTemple", "problem": "#குடும்பம்", "old_line": "#தமிழ்"}.get(entry["kind"], "#முருகன்கதை")],
                tags=list(dict.fromkeys(["முருகன்", "Murugan", "tamil devotional", "BrahmaNadagam", *words]))[:14],
                hook=d["hook"].strip(), tag=d["tag"].strip(), tag_line=1, music=[[m["track"], m["line"]] for m in d["music"]], quiet=d["quiet"],
                ambience="" if d["ambience"] == "none" else d["ambience"], cast=cast, lines=lines,
                shots=[dict(pic="abcdefghijk"[k], at=[x["line"], x["word"]], cast=x["cast"], prompt=x["prompt"]) for k, x in enumerate(d["shots"])])


READY = Path(__file__).parent / "ready"          # drafts written and reviewed in advance, <entry id>.json in the form of SCHEMA


def write(entry: dict, name: str, recent: list[str], examples: str = "") -> dict:
    prepared = READY / f"{entry['id']}.json"
    if prepared.exists():
        d = json.loads(prepared.read_text(encoding="utf-8"))
        if not (wrong := problems(d, entry, recent)):
            return finished(d, entry, name)
        log.warning("  the prepared script of %s can't be used: %s", entry["id"], "; ".join(wrong)[:300])
    lo, hi = SECONDS[0] + 3, SECONDS[1] - 4
    system = SYSTEM.format(kind=KINDS[entry["kind"]], lo=lo, hi=hi, cl=430, ch=580, voices="; ".join(f"{k} ({v})" for k, v in VOICES.items()),
                           music="; ".join(f"{k} ({v})" for k, v in MUSIC.items()), ambience=", ".join(AMBIENCE))
    about = json.dumps({k: v for k, v in entry.items() if k != "confidence"}, ensure_ascii=False, indent=1)
    user = f"THE ENTRY\n{about}\n" + (f"\nA finished script of this kind that people liked (for its rhythm; never copy it):\n{examples}\n" if examples else "") \
        + ("\nTitles already used:\n- " + "\n- ".join(recent[-25:]) if recent else "")
    best, feedback = 0, ""
    for draft in range(1, DRAFTS + 1):
        log.info("  %s: draft %d", name, draft)
        d = ask(system, user + feedback, SCHEMA)
        wrong = problems(d, entry, recent)
        if not wrong:
            shown = json.dumps({k: d[k] for k in ("title", "hook", "tag", "description_ta", "description_en", "lines", "shots")}, ensure_ascii=False, indent=1)
            facts = ask(FACTS_SYSTEM, f"ENTRY\n{about}\n\nSCRIPT\n{shown}", FACTS_SCHEMA)
            wrong = [f"not supported ({c['where']}): {c['claim']} -- {c['why']}" for c in facts["claims"] if not c["supported"]]
            if not facts["respectful"]:
                wrong.append("not respectful: " + facts["note"])
            if entry["kind"] != "problem" and not facts["claims"]:
                wrong.append("the fact reader found nothing to check: tell the entry's facts")
        if not wrong:
            e = ask(EDITOR_SYSTEM, f"Kind: {entry['kind']}\n{shown}", EDITOR_SCHEMA)
            marks = {k: e[k] for k in ("hook", "pull", "tamil", "ending", "heart", "pictures")}
            log.info("  the editor: %s", marks)
            if min(marks.values()) >= PASS:
                return finished(d, entry, name)
            wrong = [f"{k} was only {v}/10" for k, v in marks.items() if v < PASS] + e["problems"]
        log.info("  sent back: %s", " | ".join(wrong)[:700])
        feedback = "\n\nYour last draft was sent back. Mend all of this, keep what was good:\n- " + "\n- ".join(wrong) + "\nYour last draft:\n" + json.dumps(d, ensure_ascii=False)
    raise NoScript(f"no draft about {entry['id']} passed in {DRAFTS} tries: {' | '.join(wrong)[:300]}")


if __name__ == "__main__":                       # python -m autopilot.variety.write <entry id> ...: checks prepared scripts
    from autopilot.variety import refill

    entries, bad = {e["id"]: e for es in refill.bank().values() for e in es}, 0
    for i in sys.argv[1:] or sorted(p.stem for p in READY.glob("*.json")):
        d = json.loads((READY / f"{i}.json").read_text(encoding="utf-8"))
        wrong = [f"missing field {k}" for k in SCHEMA["required"] if k not in d] or problems(d, entries[i], [])
        bad += bool(wrong)
        print(i, f"{seconds(d):.0f} s", "OK" if not wrong else "\n   - " + "\n   - ".join(wrong))
    sys.exit(bool(bad))
