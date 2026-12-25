# Music and sound

**Aim:** the listener feels what the people in the scene feel. Reference for the FEELING only: Baahubali 1 and 2 (large, proud, aching).
Never copy a tune, a rhythm or a recording.

## Rules
- Indian: veena, bansuri, nadaswaram, violin in Carnatic style, tanpura, mridangam, thavil, udukkai, temple bells, conch; a low choir and large
  drums for greatness. No piano, keyboard sound, guitar or modern drum kit.
- Music follows the EVENT (`cue`), changes when the event changes, and stops just before a blow. Silence under questioning and before a verdict.
- Never tell the feeling before the event. The voice is always clear. Use a cue where it has a reason; at most half of the scenes have a stroke.
- Listen to every new track in full before it is used. Everything in one key (Sa = D) so that tracks can follow each other.
- No parai at deaths or executions: it is tied to one community.

| Event | Cue | Sound |
|---|---|---|
| hermitage, prayer, dawn | hermitage | tanpura, bansuri, very slow |
| running, hunt | chase | fast mridangam, short strings |
| hiding, a secret | hiding | low drone, single plucks |
| questioning, accusation | interrogation, or none | almost nothing |
| seizing, soldiers | arrest | heavy drums |
| a king decides | royal_judgment | nadaswaram, large drum |
| grief, alone | lonely_grief | solo violin or veena |
| wonder, a god | miracle | rising strings, bells, choir |
| forgiveness | forgiveness | warm strings and flute |
| hard road, exile | painful_journey | slow, walking beat |
| Yama, judgement of souls | yama_court | udukkai, gong, deep choir |
| childhood | childhood | light flute |
| curse, wrath | curse | full drums and choir, cut off sharply |
| a law, a lesson | solemn_law, wise_ending | temple bell, veena, calm |
| the hero rises | hero_motif | the large theme |

Places (`ambience`): forest_day, night, wind, river, sea, rain, fire, hall. Strokes (`hit`): drum, thunder, bell, gong, whoosh, heartbeat, riser.

## How it is made
ACE-Step (free, Kaggle) composes several takes per cue; tune, loop, judge, then listen and choose. Working folder `.cache/music4/`: `ace5.py` (compose),
`finish.py` (tune and loop), `judge.py`, `patch_notes.md` (the change waiting for `stories/soundtrack.py`). Chosen tracks: assets repo `epic_music/<cue>_N.ogg`.
Mix: `soundtrack.mix`; target -14 LUFS, true peak under -1 dB, no silence over 2 s.
Version 4 music (36 takes) is composed on Sat 26 Dec 2026; update this page with what the owner likes.
