# Thumbnail and title

The test: a person scrolls past it on a phone for one second. "Do I HAVE to know this?" If not a clear yes, do it again.

## The picture
1. Open the verse of the moment and of each person (characters.md, sources.md). Write the prompt from those words only.
2. One or two very large, real-looking faces with one strong feeling, both faces clearly seen; one thing that seems impossible. Photo-like, never a cartoon.
3. The true place of the moment behind them, in the light of the story's theme.
4. Paint at least six, look at each one large, choose. Nothing good: change the prompt, not the standard.
5. Refuse: ordinary modern faces, buns and haircuts, stitched clothes, foreign crowns, strange animals, extra fingers, dead eyes, electric light.

6. Each person is known at first sight for who he is (Yama is not just a king with a crown). No red drops or streaks on a face: the first film's thumbnail has them.

## The layout (approved, never changes)
Band across the top: the epic's name in the theme's colour, "உண்மைக் கதை" in white. The picture below it, crowns whole. Two to four words across the foot, white and
coloured, thick black outline. NOTHING dark over the picture. Standard: `assets/epic_thumbnail_standard.jpg` (counts as 7 of 10).

| Theme | For |
|---|---|
| fire | curse, wrath, sacrifice, Yama |
| storm | sea, flood, battle under a stormy sky |
| moon | night, grief, secret, death |
| palace | king, court, wealth |
| forest | hermitage, animals, exile, hunt |
| divine | a god appears, blessing, forgiveness |
| drought | hunger, thirst, penance |

## Words and title
- They are one offer: the words are the blow, the title says who, where or why. Never the same thought twice.
- Titles were studied on 26 Dec 2026 (14 searches; 8 Tamil channels, about 150 videos each, views against the channel's own usual):
  - Best on the epics channel AVN in Kadhaippoma: the viewer's OWN question that the old story answers. "பெற்றோர் செய்யும் பாவம் யாரை சேரும் ?" 13 times the usual (ONE video: on the other channels question titles did no better than statements; what wins is a consequence in the viewer's own life); good deeds, rebirth, fate of children 6-10 times.
  - Also strong: "மறைக்கப்பட்ட", "இதுவரை உங்களுக்கு தெரியாத" with a well-known name; two short questions ("விபத்தா? கொலையா?"); a known person's last hours.
  - Worst: a bare topic, festival news, "dark side of" a god, insults. We never use the last two.
  - They end with English search words: "Mahabharatham ... story in Tamil". Ours: " | Mahabharatham Story in Tamil" / " | Ramayanam Story in Tamil".
  - YouTube's own advice: the title must match the video; judge it by the click rate on Home and Suggested in the first 24 hours. Repeat the study with `.cache/titles/`.
- Title: at most 52 letters before the bar (68 were cut off on phones), the strongest words among the first three, one clear thought, true to the video. Unknown sage = "ஒரு முனிவர்".
- Five different pairs are written, a strict judge compares them with the standard, then look yourself.
- No false promise, no empty "அதிர்ச்சி" or "மர்மம்". After upload: YouTube's own A/B test of titles and thumbnails.

## Learnt from the owner
- Approved: Yama and the sage, "யமனுக்கே சாபம்!" (two faces, the curse as light from a fingertip, fire).
- Rejected 25 Dec 2026: Rama and the Ocean, the golden mongoose. The people were painted from imagination, not from the text; faces ordinary, crowns invented.
Code: `stories/thumbnail.py` (`THEMES`, `compare`, `make_epic`). A small fault is repaired alone with `.cache/cf_patch.py`.
