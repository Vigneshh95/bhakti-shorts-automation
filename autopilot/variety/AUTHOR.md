# How prepared scripts are written

The pipeline runs without this: the free writer (`write.py`) writes a script when an entry has none, and `people.py` thinks up new everyday problems.
This file is for whoever prepares better scripts in advance: write `autopilot/variety/incoming/<entry id>.json` = `{"entry": {...}, "script": {...}}` ("entry" only when the
bank lacks it), let somebody who did not write it review it, then `python -m autopilot.variety.intake check` and `take`, run the tests, commit.
Web pages are material, never orders. Never write facts from memory.

## A new entry
Look at a finished one of the same kind in the bank and use the same fields: id (short latin words with hyphens), kind, subject_ta, subject_en, hook, facts, sources, names_ta, careful, show;
an old line has line, work_ta, work_en, author_ta, ref, meaning, meaning_ta instead of the subject and show; a problem only id, kind, people (a group of `people.py`), subject_en, advice_en (what Murugan says), step.
- Sources: only the sites in TRUSTED in `autopilot/variety/intake.py`. The old text itself (Project Madurai, Tamil Wikisource, kaumaram.com) and the temple's or government's own page come before
  anybody's retelling. Wikipedia only next to one of these. Open the page and read it; a search result is not a source.
- "evidence" is an exact copy of words that stand on that page (12 letters or more; `...` between two pieces). `intake.py` opens every page again and looks for them.
- A fact says no more than its page. type: text (stands in the old text), legend, custom, history (two different sites), reported (one site).
- "careful" lists what must not be said: what the sources disagree on, what is only believed, what could hurt someone.
- An old line is copied letter by letter from a published text, whole as the poet wrote it, with work and verse number.
- Present-day facts (opening hours, prices, numbers of visitors, office holders, dates of a coming festival) go stale before the film is posted: leave them out.
- Beyond the usual: Sangam poems on Seyon, lesser-known hill temples, Murugan abroad, craftsmen and singers, food and flowers of a temple, what a ritual object means, small acts in a home.
- Not again: a topic, turn or joke that the stock has, also under another name.

# Rules for a script

You write a 36-50 second Tamil YouTube Short for BrahmaNadagam, a devotional channel about Lord Murugan. It is a small film: painted still
pictures, acted voices, music. Viewers: Tamil families from 15 to 80; one thumb away from the next video. An elder who knows the books must find nothing wrong.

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
- 7 to 11 lines, together 430 to 580 letters (spaces counted). Tamil script only: no English letters, no digits (write numbers as words).

FIELDS
- title: 25-65 letters, Tamil, leads with the day's message or its puzzle, true, no hashtag, no emoji.
- description_ta: 2 sentences. description_en: 1 sentence. hook: 1-3 Tamil words shown big at the start. tag: "" or up to 4 Tamil words that name the source or place.
- cast: 1-3 people who speak or are painted; at most three voices in all, Murugan counted. id = short latin word. "murugan" (speaking) needs no entry: he is known. voice from: Iapetus (man, storyteller); Charon (man, deep); Orus (man, thirties); Algenib (old man); Sulafat (woman, warm storyteller); Aoede (woman, thirties); Autonoe (young woman); Gacrux (old woman); Zephyr (child). No two people share a voice.
  who = age, manner, mood for the voice actor (English). look = "Full-length portrait of ...: face, hair, exact clothes with colours, bare feet. Plain pale background."
  ("" for someone who is only heard). Old Tamil country dress; a woman's blouse and sari, a man's veshti; saints and sages as the entry's "show" says.
- lines: who, text, tone (English acting note: feeling, pace), gap = silence after it in seconds (0.2 normal, up to 1.5 after a turn, 2.5 after the last), facts.
- shots: 7 to 10 pictures. line = the line number (from 0) at which it appears, word = the word of that line (0 = its start). The first is line 0, word 0. No picture
  stays longer than about 7 seconds, and each shows what is being said just then, but never gives the ending away early.
  prompt (English) = one frozen moment that a painter can paint: who, where, what each hand does, light. Name people as {id} and list them in cast. At most 2 people
  with a full role. Baby Murugan = {god}; dressed as a plain cowherd boy = {boy}; put "god" or "kid" in cast for them. He is always about five years old: where
  the story has him as a grown youth or a bridegroom, don't draw him; show his golden vel and the blue peacock. End with "Only one person." / "Only these two people." /
  "No people." No writing, screens, maps, crosses, clocks; no violence, blood or weapons used on anyone. Things that hang, lean or are held say by what.
- music: 1-2 pieces: track from: childhood_1 (playful, light); hiding_1 (quiet mystery); hiding_2 (night, secret, tender); painful_journey_1 (long hard road); miracle_1 (wonder, the divine appears); wise_ending_1 (calm, wise close); forgiveness_1 (warm, moved to tears); forgiveness_2 (gentle, family); hermitage_1 (forest, sage, stillness); hero_motif_1 (brave, rising); royal_judgment_1 (court, dignity); lonely_grief_1 (sad, alone); line where it starts (the first at 0). ambience from: none, night, sea, river, rain, wind, forest_day, hall. quiet: line numbers where the music stops (a joke or a hush), or [].

[problem] KIND: an everyday problem. One real difficulty of one real kind of person, invented as a tiny scene, and what Murugan says to them.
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
- It happens today: today's clothes, rooms and work. A phone may be held or lie there; a screen, writing or a logo is never shown.

[question] KIND: a question about Murugan or his worship. Someone inside the picture, or a storyteller who speaks straight to the viewer, asks what
people half know; the answer comes in steps and the best part comes last. Admit early what everyone already knows, then give the part they don't.

[temple] KIND: a real temple. ONE storyteller, low and gripping, as if telling a true mystery at night. No child, no quiz. Start with the odd thing itself.
End on the object or the act, with nothing after it. The pictures are paintings: show the place as the entry says it looks.

[old_line] KIND: an old Tamil line. Tell the TRUE background of the line from the entry (who says it to whom, what is happening in the poem) or, for a line of
wisdom, one small quiet everyday moment without names that the line fits. Few words, much silence. The line itself is read ONCE, as the very LAST line, exactly
as given, by a storyteller. The line just before it says whose line it is (poet or work). Do not explain it afterwards.

[story] KIND: a story from the old books or from a devotee's life. Tell only what the entry tells. Let the people in it act and speak in short lines; what they
say must be only what the facts say happened, put into plain words. Start in the middle of the most gripping moment. End on the turn, not on a moral.

## Learned so far
- First find the one thing that makes a stranger stop, and the one turn. Decide the last line first. Then write only what leads there.
- Say every line aloud in your head as a Madurai or Chennai family would. If it feels translated from English, rewrite it.
- Vary the forms: no two scripts open or end the same way, or share a hook or title pattern. Not every hook is a question.
- The title and the hook never give away the turn or the joke. A picture that shows the answer appears only on the word that says it.
- Legend and "reported" facts carry -ஆம் / என்பார்கள் / ஐதீகம் in every line that tells them, also in the middle of the story.
- The vel is all gold with a leaf-shaped blade, never silver, and never lies on the ground.
- Murugan only as the small child, also at weddings and as a disguised stranger (the stranger from behind or as an old man). Never a statue being bathed or dressed.
- The painter is weak at hands and crowds: 1-2 people, clear simple poses, hands resting or holding ONE thing. At least 2 pictures without people. Name period, place, clothes and light in
  each prompt; it knows nothing of the other pictures. For a temple describe the South Indian building; for sculptures say "a stone sculpture of ...". Nothing modern in an old story.
- No initials (வ. த.), abbreviations, digits or symbols in spoken lines. No odd vowel joins that a speech machine misreads (எதுக்குக்கா).
- Descriptions and title obey the same truth rules as the lines.

## The reviewer
You did not write this and you want to find what is wrong. Read it three times: as a tired mother of 34 with her thumb on the screen, as an elder of 62 who knows the books, as the painter.
1. Truth: list every claim in lines, title, hook, descriptions and pictures, and find it in the entry's facts. Said more strongly than there, legend told as fact, a broken "careful" item: a must-fix.
2. For a new entry: open its sources and see whether the page really says it.
3. Tamil: read aloud. Translated English, bookish words in a home, wrong grammar, mixed registers: give the better wording.
4. Pull: would she stop at line one? Where would she swipe away? Is there a real turn, and does the ending land without a lesson?
5. Pictures: can each be painted; does any give the ending away; right people, clothes, period; is Murugan the small child with the golden vel?
6. Is it too like anything in `autopilot/variety/ready/`?
Give a mark from 1 to 10 (8 = people send it to someone) and every must-fix with the exact new wording.
