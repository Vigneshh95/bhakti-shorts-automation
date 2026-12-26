"""Writes one story episode: draft -> mechanical checks -> a separate review. Nothing unreviewed
is made into a video. Gemini's free tier, with the same fallback models as the daily Shorts."""
from __future__ import annotations

import json
import tomllib

from autopilot.http import ProviderError
from autopilot.providers import gemini
from shorts.config import ROOT
from shorts.log import log
from stories import script as S
from stories.voice import VoiceLimit

MAX_DRAFTS = 3


def load_settings() -> dict:
    with open(ROOT / "stories.toml", "rb") as f:
        s = tomllib.load(f)
    s["paths"] = {k: ROOT / v for k, v in s["paths"].items()}
    return s


class GoodModelsUsedUp(VoiceLimit):
    """Only the small models have free requests left today: the epics' scripts wait for the good ones."""


def ask(settings: dict, system: str, user: str, schema: dict, images: list | None = None, good: bool = False) -> dict:
    """good: never a "lite" model. On 26 Dec 2026 one reviewed an epic when the others were used up, and let a script pass that told
    the answer in its second scene and added things the book does not have."""
    backups = settings["models"].get("gemini_text_fallback") or []
    # Stories make many calls; with their own key (a second Google Cloud project) they don't use up
    # the free daily allowance the daily Shorts depend on. Without one, the shared key is used.
    from autopilot.settings import api_key

    key_name = "GEMINI_API_KEY_STORIES" if api_key("GEMINI_API_KEY_STORIES") else "GEMINI_API_KEY"
    last = None
    for model in [settings["models"]["gemini_text"], *backups]:
        if good and "lite" in model:
            continue
        try:
            return gemini.complete_json(model, system, user, schema, images=images, key_name=key_name)
        except (ProviderError, json.JSONDecodeError) as e:
            last = e
            log.warning("  %s unavailable: %s", model, str(e).splitlines()[0][:120])
    if good:
        raise GoodModelsUsedUp(f"the good writing models have no free requests left today ({str(last).splitlines()[0][:120]})")
    raise RuntimeError(f"No model could write the story: {last}")


def write(series: str, topic: str, settings: dict, recent_titles: list[str] | None = None,
          used_lines: set[int] | None = None, setting: str = "", kind: str = "") -> dict:
    """used_lines: Aathichoodi numbers already told (a line is never told twice in a series; Nov-Dec
    2026 several were, because only the last titles were shown to the writer)."""
    system = S.system_prompt(series, settings, topic)
    user = "Write today's episode.\n\n" + S.source_list()
    if recent_titles:
        user += "\nEarlier episodes (tell a different story with a different source line):\n- " + "\n- ".join(recent_titles[-12:])
    if setting:
        side = {"rural": "village and small-town India", "urban": "city India"}.get(kind, "India")
        user += ("\nWHERE TODAY'S STORY HAPPENS: " + setting + ". Today's problem is a REAL problem of " + side
                 + " today. Show it the way the people living it see it: its real causes, what it costs the family "
                 "(money, health, dignity, relationships), the people around who make it better or worse, and the "
                 "way people of this place work and speak. Do not shrink it into a small personal habit. Show the "
                 "place truly in the pictures (a village is not a city with fields painted in). If this place does not "
                 "fit the problem (a fisherman in the hills), choose another real place of the same kind that does. "
                 "Murugan's own tale "
                 "inside the story may stay in old times.")
    used_lines = set(used_lines or ())
    if used_lines:
        user += ("\nAathichoodi lines already told (NEVER choose these numbers again): "
                 + ", ".join(map(str, sorted(used_lines))))
    audience = ("children of 4-10 with a parent" if series == "kids" else
                "viewers from 15 to 80. For them also reject a script that lectures, states its moral before the "
                "closing scene or more than once, solves the problem with one sentence of advice, has people speak in "
                "stiff written Tamil instead of the way people talk at home, or reads like a story for small children")
    feedback = ""
    for draft in range(1, MAX_DRAFTS + 1):
        log.info("  writing the story, draft %d", draft)
        data = ask(settings, system, user + feedback, S.SCHEMA)
        data["series"] = series
        problems = S.validate(data, settings)
        if data.get("source_number") in used_lines:
            problems.append(f"Aathichoodi line {data.get('source_number')} was already told in an earlier episode: "
                            "choose a line that is not in the list of lines already told")
        if not problems:
            review = ask(settings, S.REVIEW.format(audience=audience), json.dumps(data, ensure_ascii=False, indent=1), S.REVIEW_SCHEMA)
            if review.get("ok"):
                data["series"], data["topic"], data["setting"], data["setting_kind"] = series, topic, setting, kind
                return data
            problems = review.get("issues") or ["the reviewer rejected the script"]
            log.warning("  review rejected the draft: %s", "; ".join(problems)[:400])
        else:
            log.warning("  draft rejected: %s", "; ".join(problems)[:400])
        feedback = ("\n\nYour previous answer had these problems; fix all of them:\n- " + "\n- ".join(problems)
                    + "\nPrevious answer:\n" + json.dumps(data, ensure_ascii=False))
    raise RuntimeError(f"No story passed the checks and review after {MAX_DRAFTS} drafts")
