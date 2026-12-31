"""The epics series on BrahmaNadagam: the famous and the little-known stories of Vyasa's Mahabharata and
Valmiki's Ramayana, told from their own chapters (the user's plan, Dec 2026; see .claude/skills/epics-series).

One 8-10 minute illustrated story a week (Friday 19:00), Mahabharata and Ramayana in turn, each
complete in itself; then two or three teaser Shorts cut from it (stories/teaser.py).

How a story is written (write()):
  1. The next story of STORIES (the epic told less recently), and its chapters from the source text
     (stories/epic_sources.py: Ganguli's Mahabharata, M. N. Dutt's complete Ramayana).
  2. The writer tells it from those chapters only: a deep storyteller and acted characters, suspense,
     a turn, and the place in the book named at the end.
  3. Mechanical checks, then a reviewer who reads the same chapters and rejects anything that
     changes what the book says.
  4. The script is given the shape the story maker reads (stories/make.py): the people as
     tale_cast entries; recurring people (Krishna, Rama, Sita...) always with their fixed look
     and voice (CANON)."""
from __future__ import annotations

import json
import re
import unicodedata

from shorts.config import ROOT
from shorts.log import log
from stories import cinema
from stories import epic_sources as E
from stories import script as S
from stories import soundtrack
from stories.thumbnail import EPIC_CHARS, THEMES, same_thought

SERIES_NAMES = {"secret": "இதிகாச ரகசியங்கள்", "untold": "சொல்லப்படாத இதிகாசம்", "great": "இதிகாசக் கதைகள்"}
EPIC_TA = {"mahabharata": "வியாசர் மகாபாரதம்", "ramayana": "வால்மீகி ராமாயணம்"}
AUTHOR_TA = {"mahabharata": "வியாசர் எழுதிய மகாபாரதக் கதை", "ramayana": "வால்மீகி எழுதிய ராமாயணக் கதை"}      # on screen from second 0
EPIC_EN = {"mahabharata": "Mahabharatham Story in Tamil", "ramayana": "Ramayanam Story in Tamil"}
TITLE_MAX = 52          # a phone cuts longer ones off (the first film had 68 and was clicked by 2.6% on its first day)
MAX_SOURCE_CHARS = 90_000

# (id, epic, book, first chapter, last chapter, what it is, a word that must be in those chapters).
# Chapters are Ganguli's / Dutt's sections, found by searching the texts (Dec 2026).
LITTLE_KNOWN = [
    ("mandavya", "mahabharata", 1, 107, 108, "the sage Ani-Mandavya, wrongly punished, curses Yama, the god of justice, to be born a man: Vidura", "Mandavya"),
    ("ramayana_rishyasringa", "ramayana", 1, 9, 10, "Rishyasringa, the boy raised in the forest who had never seen a woman, and the drought he ended", "shyasring"),
    ("ashtavakra", "mahabharata", 3, 132, 134, "Ashtavakra, cursed in the womb by his own father, who at twelve defeats the debater who drowned him", "Ashtavakra"),
    ("sabala", "ramayana", 1, 51, 56, "King Visvamitra tries to take Vasishtha's wish-granting cow, and why a king became a sage", "Vasishtha"),
    ("mongoose", "mahabharata", 14, 90, 92, "the half-golden mongoose who said Yudhishthira's great sacrifice was worth less than a poor family's handful of flour", "mongoose"),
    ("trisanku", "ramayana", 1, 57, 60, "Trisanku, who wanted to go to heaven in his body, and the new heaven Visvamitra built for him", "Trisanku"),
    ("nriga", "mahabharata", 13, 70, 70, "King Nriga, a giver of countless cows, found by Krishna as a lizard in a well, for one cow given twice", "Nriga"),
    ("sunahsepha", "ramayana", 1, 61, 62, "Sunahsepha, the boy sold to be sacrificed, and the two hymns that saved him", "Sunasepha"),
    ("yavakri", "mahabharata", 3, 135, 138, "Yavakri, who wanted the Vedas without study, and what his shortcut cost", "Yavakri"),
    ("sagar", "ramayana", 1, 38, 44, "King Sagar's sixty thousand sons, the sage Kapil, and how Bhagirath brought the Ganga down", "Bhagirath"),
    ("uttanka", "mahabharata", 1, 3, 3, "the student Uttanka and the queen's earrings his teacher's wife asked for", "Utanka"),
    ("menaka", "ramayana", 1, 63, 65, "Visvamitra's long struggle: Menaka, Rambha turned to stone, and the title only Vasishtha could give", "Rambh"),
    ("sivi", "mahabharata", 3, 196, 196, "King Sivi, a dove that fled to him, and the hawk that asked for its weight in his flesh", "pigeon"),
    ("hermits_son", "ramayana", 2, 63, 64, "the young Dasaratha's arrow in the night, the blind parents, and the curse that came true decades later", "hermit"),
    ("astika", "mahabharata", 1, 53, 58, "the boy Astika who stopped King Janamejaya's great snake sacrifice", "Astika"),
    ("anasuya", "ramayana", 2, 117, 118, "Anasuya, the old ascetic woman who once made the Ganga flow, and her gifts to Sita", "Anas"),
    ("ruru", "mahabharata", 1, 8, 12, "Ruru, who gave half of his own life to bring his bride back from death", "Ruru"),
    ("viradha", "ramayana", 3, 2, 4, "Viradha, the giant who seized Sita on the first day in the forest, and the curse behind him", "Viradha"),
    ("kacha", "mahabharata", 1, 76, 77, "Kacha, sent to learn the secret of bringing the dead back to life from the demons' own teacher, and Devayani", "Kacha"),
    ("agastya", "ramayana", 3, 11, 13, "the sage Agastya, who ate the demon Vatapi, and the bow he gave Rama", "Agastya"),
    ("mudgala", "mahabharata", 3, 258, 260, "Mudgala, who lived on gleaned grain, fed the angry sage Durvasa, and refused heaven", "Mudgala"),
    ("kabandha", "ramayana", 3, 70, 74, "Kabandha, the headless monster with one eye in his chest, and the way he showed Rama", "Kavandha"),
    ("sudarsana", "mahabharata", 13, 2, 2, "Sudarsana, who vowed to refuse a guest nothing, and Death who came to test that vow", "Oghavati"),
    ("dundubhi", "ramayana", 4, 11, 12, "the buffalo demon Dundubhi, Vali's old curse, and the seven palm trees Rama pierced", "Dundhuvi"),
    ("tuladhara", "mahabharata", 12, 261, 264, "the proud ascetic Jajali, birds nesting in his hair, and the trader Tuladhara who taught him", "Tuladhara"),
    ("svayamprabha", "ramayana", 4, 50, 53, "the enchanted cave of Svayamprabha where the search for Sita was lost", "Sayamprabha"),
    ("gautami", "mahabharata", 13, 1, 1, "Gautami, whose son died of a snake bite: the hunter, the snake, Death and Time argue who is to blame", "Gautami"),
    ("sampati", "ramayana", 4, 56, 63, "Sampati, Jatayu's elder brother, whose wings burnt when he shielded him from the sun", "Sampati"),
    ("vipula", "mahabharata", 13, 40, 43, "Vipula, told to guard his teacher's wife Ruchi from Indra, and what he could not hide", "Vipula"),
    ("leap", "ramayana", 5, 1, 1, "Hanuman's leap: the mountain Mainaka rising from the sea, Surasa and the shadow-catcher", "Mainaka"),
    ("sankha_likhita", "mahabharata", 12, 23, 23, "the brothers Sankha and Likhita, a few fruits taken without asking, and a king's punishment", "Likhita"),
    ("lanka_goddess", "ramayana", 5, 2, 4, "the guardian goddess of Lanka who stopped Hanuman at the gate", "Lanka"),
    ("parrot", "mahabharata", 13, 5, 5, "the parrot who would not leave the dying tree he was born in, and Indra who tested him", "parrot"),
    ("trijata", "ramayana", 5, 23, 27, "Trijata, the demon woman whose dream in the Asoka grove foretold Lanka's fall", "Trijat"),
    ("vasus", "mahabharata", 1, 99, 99, "why Bhishma was born: the eight Vasus, the stolen cow Nandini, and Vasishtha's curse", "Nandini"),
    ("crow", "ramayana", 5, 36, 38, "the crow that attacked Sita at Chitrakuta, the blade of grass Rama sent after it, and Sita's gem", "crow"),
    ("karna_curse", "mahabharata", 12, 2, 3, "how Karna was cursed by his teacher Parasurama, and by a Brahmin whose cow he killed", "Karna"),
    ("honey", "ramayana", 5, 61, 64, "the monkeys' feast in King Sugriva's honey garden, and what it told Sugriva", "honey"),
    ("sulabha", "mahabharata", 12, 321, 321, "Sulabha, the woman ascetic who questioned King Janaka in his own court", "Sulabha"),
    ("sarama", "ramayana", 6, 33, 34, "Sarama, the demon woman who comforted Sita and spied for her in Ravana's council", "Saram"),
    ("utathya", "mahabharata", 13, 154, 154, "the sage Utathya, whose wife Varuna stole, and how he dried the waters", "Utathya"),
    ("magic_head", "ramayana", 6, 31, 32, "Ravana's trick: the false head of Rama shown to Sita", "head"),
    ("sukanya", "mahabharata", 3, 122, 125, "Sukanya, the princess who blinded a sage hidden in an anthill, and the twin gods who tested her", "Sukanya"),
    ("vibhishan", "ramayana", 6, 17, 19, "Vibhishan comes to Rama, the council doubts him, and Rama's vow of refuge", "ibhishan"),
    ("vidula", "mahabharata", 5, 133, 136, "Vidula, the mother who roused her defeated son to stand up again", "Vidula"),
    ("parasurama_rama", "ramayana", 1, 74, 76, "Parasurama with his axe meets young Rama on the road home from the wedding", "Axe"),
    ("jaratkaru", "mahabharata", 1, 13, 15, "the ascetic Jaratkaru, his ancestors hanging in a pit, and the wife who shared his name", "Jaratkaru"),
    ("ocean", "ramayana", 6, 21, 22, "Rama's anger at the Ocean that would not answer, and how the bridge was planned", "Ocean"),
    ("garuda", "mahabharata", 1, 16, 34, "Garuda, born to free his mother Vinata from slavery, who carried away the nectar of the gods", "Vinata"),
    ("hanuman_birth", "ramayana", 4, 66, 67, "how Hanuman was born to Anjana and the Wind God, why he forgot his own strength, and Jambavan who reminded him", "Anjan"),
    ("galava", "mahabharata", 5, 106, 121, "the student Galava, the 800 white horses with one black ear, and Madhavi", "Galava"),
    ("kusanabha", "ramayana", 1, 32, 34, "the hundred daughters of Kusanabha, the Wind God's anger, and the sage who healed them", "Kusanabha"),
    ("uttanka_krishna", "mahabharata", 14, 53, 58, "Uttanka, who was angry with Krishna for the war, and the boon of water in the desert", "Utanka"),
    ("bharat_dream", "ramayana", 2, 69, 72, "Bharat's dream far away, and the home he came back to", "dream"),
    ("sunda_upasunda", "mahabharata", 1, 211, 214, "Sunda and Upasunda, two brothers so close that only each could kill the other, and how the gods used that", "Tilottama"),
    ("sita_question", "ramayana", 3, 9, 10, "Sita asks Rama why a hermit carries weapons, and tells him of an ascetic whom a sword changed", "sword"),
    ("fowler", "mahabharata", 3, 205, 206, "the proud Brahmin Kausika whose look burnt a crane, the housewife who did not fear him, and the teacher she sent him to", "fowler"),
    ("trijata_cows", "ramayana", 2, 32, 32, "the poor old Brahmin Trijata, who threw his staff with all his strength for Rama's cows", "Trijat"),
    ("umbrella", "mahabharata", 13, 95, 96, "why there are umbrellas and sandals: the sage Jamadagni who aimed his arrows at the Sun", "Jamadagni"),
    ("krauncha", "ramayana", 1, 2, 2, "the hunter's arrow, the crying bird, and how Valmiki's grief became the first verse", "fowler"),
    ("death_weeps", "mahabharata", 12, 256, 258, "Death, a woman made by Brahma, who wept and refused to kill, and what became of her tears", "tears"),
    ("javali", "ramayana", 2, 108, 109, "Javali, who told Rama that promises to the dead mean nothing, and Rama's answer", "Javali"),
    ("chyavana_fish", "mahabharata", 13, 50, 51, "the sage Chyavana, caught in a fishing net, who would not leave the dying fish, and what a king had to pay for him", "fish"),
    ("ravana_penance", "ramayana", 7, 9, 10, "Ravana as a boy: his mother's words, the heads he cut off, and what Kumbhakarna was tricked into asking", "Kumbhakarna"),
    ("nachiketa", "mahabharata", 13, 71, 71, "Nachiketa, sent to Death by one angry word of his father, and what he saw there before he came back", "Nachiketa"),
    ("kailasa", "ramayana", 7, 16, 16, "Ravana lifts Siva's mountain, is pinned beneath it, and how he got his name", "mountain"),
    ("kausika_truth", "mahabharata", 8, 69, 69, "Arjuna draws his sword on Yudhishthira, and Krishna's tale of the man whose true word sent innocents to their death", "Kausika"),
    ("anaranya", "ramayana", 7, 19, 19, "King Anaranya of Ayodhya, beaten by Ravana, and the dying words that came true in Rama", "Anaranya"),
    ("swan_crow", "mahabharata", 8, 41, 41, "the crow that boasted of a hundred and one ways to fly and raced a swan over the sea", "crow"),
    ("hanuman_child", "ramayana", 7, 35, 36, "the child Hanuman leaps for the Sun, Indra's bolt strikes him, and the Wind stops blowing in the world", "Wind"),
    ("cat_mouse", "mahabharata", 12, 138, 138, "the mouse who saved the cat in the net, and why he would not become her friend", "mouse"),
    ("indrajit_name", "ramayana", 7, 33, 34, "how Ravana's son Meghanada took the king of the gods prisoner", "Meghanada"),
    ("doves", "mahabharata", 12, 143, 149, "a hunter lost in the cold, the wife he had caged, and the dove who had nothing to give his guest but himself", "pigeon"),
    ("atikaya", "ramayana", 6, 71, 71, "Atikaya, Ravana's giant son in armour given by Brahma, and the one weapon that could reach him", "Atikaya"),
    ("dadhichi", "mahabharata", 3, 100, 101, "the sage Dadhicha, who gave his own bones so that the gods could make a weapon", "Dadhicha"),
    ("sun_hymn", "ramayana", 6, 105, 106, "Rama tired in the last battle, and the hymn to the Sun that Agastya gave him", "Sun"),
    ("nahusha", "mahabharata", 5, 11, 17, "Nahusha, a good man made king of heaven, his pride, and the kick that threw him down as a snake", "Nahusha"),
    ("nagapasha", "ramayana", 6, 45, 50, "Rama and Lakshmana lie bound by Indrajit's serpent arrows, and the wind of Garuda's wings", "Garuda"),
    ("iravat", "mahabharata", 6, 91, 91, "Iravat, Arjuna's forgotten son by the snake princess, and his one great day of war", "Iravat"),
    ("sugriva_leap", "ramayana", 6, 40, 41, "Sugriva leaps alone upon Ravana before the war, and Angada carries Rama's last word into Lanka", "Angada"),
    ("vabhruvahana", "mahabharata", 14, 79, 81, "Arjuna killed by his own son Vabhruvahana, and the snake princess Ulupi who knew why", "Ulupi"),
    ("maricha", "ramayana", 3, 35, 41, "Maricha, who had felt Rama's arrow, begs Ravana to turn back, and chooses by whose hand he will die", "Maricha"),
    ("iron_club", "mahabharata", 16, 1, 4, "a cruel joke on the sages, the iron club that was born of it, and the end of Krishna's people", "iron"),
    ("hanuman_bharat", "ramayana", 6, 127, 128, "the last day of fourteen years: Bharata waits, and Hanuman comes with the news", "Bharat"),
    ("risen_dead", "mahabharata", 15, 31, 33, "the night when Vyasa let the fallen of Kurukshetra rise from the Ganga to meet those who wept for them", "Karna"),
    ("jarasandha_birth", "mahabharata", 2, 17, 18, "Jarasandha, born in two halves of two mothers, and the demon woman who joined them", "Jara"),
    ("upamanyu", "mahabharata", 1, 3, 3, "the hungry student Upamanyu, blind in a well, and Aruni who held the water with his body", "Upamanyu"),
    ("dhundhu", "mahabharata", 3, 200, 203, "Dhundhu, the demon who slept under the desert sand and shook the earth once a year", "Dhundhu"),
    ("sikhandin", "mahabharata", 5, 189, 195, "Sikhandin, the princess brought up as a prince, and the Yaksha who lent a manhood", "Sikhandin"),
    ("kunti_fire", "mahabharata", 15, 37, 37, "the last fire: how Dhritarashtra, Gandhari and Kunti left the world", "Kunti"),
    ("sun_vessel", "mahabharata", 3, 3, 3, "Yudhishthira cannot feed those who followed him into exile, and prays to the Sun", "vessel"),
]
# The great moments every Tamil family knows by name (the owner's wish, 26 Dec 2026: "not only unknown stories, but also more
# interesting stories"). Told from the chapters, they still hold much that viewers never heard.
FAMOUS = [
    ("sanjivani", "ramayana", 6, 101, 102, "Lakshmana falls to Ravana's spear, Rama's grief, and Hanuman who carries a whole mountain through the night to save him", "herb"),
    ("karna_earrings", "mahabharata", 3, 298, 309, "Karna, warned by the Sun himself, still gives away the earrings and armour that kept him from death", "ear-rings"),
    ("jatayu", "ramayana", 3, 50, 52, "Jatayu, the old king of birds, who alone stood in Ravana's way when he carried Sita off", "Ravana"),
    ("abhimanyu", "mahabharata", 7, 33, 48, "Abhimanyu, the boy of sixteen who knew the way into the wheel of warriors but not the way out", "Abhimanyu"),
    ("lanka_fire", "ramayana", 5, 53, 55, "Ravana sets fire to Hanuman's tail, and what became of golden Lanka", "tail"),
    ("yaksha", "mahabharata", 3, 310, 312, "the lake where four brothers fell dead, and the Yaksha's questions Yudhishthira had to answer to win them back", "Yaksha"),
    ("vali", "ramayana", 4, 14, 18, "Rama's arrow from behind a tree, and the questions the dying Vali asked him", "Vali"),
    ("kunti_karna", "mahabharata", 5, 144, 146, "on the eve of the war Kunti tells Karna that she is his mother, and what he promises her", "Karna"),
    ("kumbhakarna", "ramayana", 6, 60, 67, "Kumbhakarna, woken from his long sleep, who told his brother Ravana he was wrong and still went to die for him", "Kumbhakarna"),
    ("ekalavya", "mahabharata", 1, 134, 134, "Ekalavya, refused by Drona, who learnt the bow from a clay image, and the fee his teacher asked for", "Ekalavya"),
    ("sandals", "ramayana", 2, 112, 115, "Bharata, given a kingdom, who set his brother's sandals on the throne instead", "sandals"),
    ("savitri", "mahabharata", 3, 291, 297, "Savitri, who married a man with one year to live and walked behind Yama to bring him back", "Savitri"),
    ("golden_deer", "ramayana", 3, 42, 46, "the golden deer, the cry in Rama's voice, and the beggar at the door", "deer"),
    ("last_walk", "mahabharata", 17, 1, 3, "the Pandavas' last walk to heaven, and the dog Yudhishthira would not leave behind", "dog"),
    ("manthara", "ramayana", 2, 7, 12, "one night before Rama's crowning: Manthara's words, Kaikeyi's two boons and an old king's ruin", "Manthar"),
    ("jayadratha", "mahabharata", 7, 145, 145, "Arjuna's vow to kill Jayadratha before sunset, and the day the sun went dark", "Jayadratha"),
    ("indrajit", "ramayana", 6, 88, 91, "Indrajit, the unseen warrior who once bound Indra, and Lakshmana who faced him", "Indrajit"),
    ("bakasura", "mahabharata", 1, 159, 166, "the family that had to send one of its own to a man-eater, and Kunti who sent Bhima instead", "Vaka"),
    ("guha", "ramayana", 2, 50, 52, "Guha, the hunter king who watched through the night by Rama's side and took him over the Ganga", "Guha"),
    ("svayamvara", "mahabharata", 1, 186, 192, "the bow no king could string, and the poor Brahmin who rose from the crowd for Draupadi", "Draupadi"),
    ("bhima_hanuman", "mahabharata", 3, 145, 151, "Bhima, proud of his strength, cannot move the tail of an old monkey on his path", "Hanuman"),
    ("siva_bow", "ramayana", 1, 66, 67, "the bow of Siva that no king could lift, and the young prince who broke it", "bow"),
    ("bhishma_bed", "mahabharata", 6, 120, 122, "Bhishma falls on a bed of arrows, asks for a pillow and for water, and only Arjuna understands", "pillow"),
    ("savari", "ramayana", 3, 74, 74, "the old ascetic woman Savari who waited all her life for Rama", "Savari"),
    ("karna_fall", "mahabharata", 8, 90, 91, "Karna's last battle: the wheel the earth swallowed and the question of what is fair", "wheel"),
    ("ring", "ramayana", 5, 31, 36, "Hanuman before Sita in the Asoka grove: how to win the trust of one whom everyone deceived, and Rama's ring", "ring"),
    ("sakuntala", "mahabharata", 1, 71, 74, "Sakuntala, who came to a king's court with her son and was told: I do not know you", "Sakuntala"),
    ("sita_goes", "ramayana", 2, 26, 30, "Rama says goodbye before the forest, and Sita who will not be left behind", "forest"),
    ("durvasa", "mahabharata", 3, 261, 261, "ten thousand hungry guests, an empty vessel, and the one grain Krishna asked for", "Durvasa"),
    ("sugriva_friend", "ramayana", 4, 7, 11, "Sugriva, hunted by his own brother, and the friendship he tested before he trusted", "Vali"),
    ("kirata", "mahabharata", 3, 38, 41, "Arjuna and the hunter who claimed the same boar: a fight with a god he did not know", "Kirata"),
    ("tataka", "ramayana", 1, 24, 26, "young Rama's first battle: Taraka, once beautiful, and the arrow he did not want to shoot", "Yaksha"),
    ("lac_house", "mahabharata", 1, 143, 150, "the palace built to burn, the warning no one else understood, and the way out under the floor", "lac"),
    ("hanuman_seeks", "ramayana", 5, 13, 17, "Hanuman cannot find Sita, thinks of dying rather than bringing such news, and one last garden", "Asoka"),
    ("sisupala", "mahabharata", 2, 42, 44, "Sisupala, the hundred insults Krishna had promised to forgive, and the one after them", "Sisupala"),
    ("lakshmana_anger", "ramayana", 4, 30, 36, "Sugriva forgets his promise in his new palace, and Lakshmana comes to his gate", "Tara"),
    ("ghatotkacha", "mahabharata", 7, 173, 180, "Ghatotkacha's night, the one dart Karna had kept for Arjuna, and why Krishna danced", "Ghatotkacha"),
    ("surpanakha", "ramayana", 3, 17, 18, "Surpanakha at the hermitage door: the meeting from which the whole war grew", "Lakshmana"),
    ("drona_fall", "mahabharata", 7, 191, 193, "the death of Drona and the half-truth of a man who had never lied", "Aswatthaman"),
    ("herb_mountain", "ramayana", 6, 73, 74, "the whole army struck down in one night, and Hanuman's flight to the mountain of herbs", "Hanuman"),
    ("karna_crown", "mahabharata", 1, 136, 139, "the day of the tournament: a stranger is asked for his father's name, and Duryodhana gives him a crown", "Karna"),
    ("ravana_disarmed", "ramayana", 6, 59, 59, "Ravana, his bow and crown broken, and Rama who told him to go home and rest", "Ravana"),
    ("uttara", "mahabharata", 4, 36, 41, "the boasting prince Uttara, his dancing teacher as charioteer, and the bows hidden in a tree", "Uttara"),
    ("ravana_end", "ramayana", 6, 110, 113, "the last arrow, Vibhishana's tears, and Mandodari's words over Ravana", "Mandodari"),
    ("duryodhana_lake", "mahabharata", 9, 30, 33, "Duryodhana hidden under the water of a lake, and the last duel", "lake"),
    ("fire", "ramayana", 6, 115, 118, "after the war: Rama's hard words, and Sita who asked for a fire", "fire"),
    ("aswatthaman_gem", "mahabharata", 10, 11, 16, "Aswatthaman's weapon against the unborn, the gem on his head, and Krishna's sentence", "gem"),
    ("rama_birth", "ramayana", 1, 18, 18, "the birth of the four princes, and the sage who came to ask for one of them", "Viswamitra"),
    ("churning", "mahabharata", 1, 17, 19, "gods and demons churn the ocean: the poison, the nectar, and the one who stole a drop", "Rahu"),
    ("parikshit", "mahabharata", 1, 40, 44, "King Parikshit, a dead snake laid on a silent sage, and death on the seventh day", "Parikshit"),
    ("gandhari_curse", "mahabharata", 11, 25, 25, "Gandhari among her hundred dead sons, and the curse Krishna accepted with a smile", "curse"),
    ("nala", "mahabharata", 3, 69, 76, "Damayanti, left asleep in the forest, finds her Nala again behind another man's face", "Nala"),
    ("hidimva", "mahabharata", 1, 154, 157, "Hidimva, sent to bring five sleepers for her brother's meal, and what happened when she saw Bhima", "Hidimva"),
    ("hell", "mahabharata", 18, 2, 3, "Yudhishthira finds his enemies in heaven and his brothers in hell, and his choice", "hell"),
    ("yayati", "mahabharata", 1, 83, 85, "King Yayati, cursed with old age, who asked his five sons for their youth", "Puru"),
    ("bhishma_blessing", "mahabharata", 6, 43, 43, "minutes before the war Yudhishthira lays down his weapons and walks alone to the enemy", "Bhishma"),
]


def _weave() -> list[tuple]:
    """The first two as announced; then in each epic a famous story and a little-known one in turn."""
    out = LITTLE_KNOWN[:2]          # the first film ends by promising the second: the boy from the forest and the drought
    for epic in ("mahabharata", "ramayana"):
        famous, little = ([e for e in side if e[1] == epic and e not in out] for side in (FAMOUS, LITTLE_KNOWN))
        for i in range(max(len(famous), len(little))):
            out += [*famous[i:i + 1], *little[i:i + 1]]
    return out


STORIES = _weave()
FAMOUS_IDS = {e[0] for e in FAMOUS}

# The people who recur, always the same look and voice (stories.toml [acting.voices.epic_*]).
# The owner's rule (25 Dec 2026): people look as Vyasa and Valmiki describe them, never "somehow". What the books say
# stands word for word in LOOK_BOOK (a test finds each quote in the chapter); only where they are silent, Indian tradition.
CANON = {
    "krishna": ("கிருஷ்ணர்", "man", "Lord Krishna, a youthful god with smooth shining dark sapphire-blue skin, large lotus-petal eyes, a clean-shaven gentle face, long black hair, a gold diadem with a peacock feather standing in it, yellow silk dhoti and yellow silk upper cloth, one bright gem on his chest, a garland of forest flowers", "epic_krishna"),
    "arjuna": ("அர்ஜுனன்", "man", "Arjuna, a tall youthful warrior prince with dark skin, high lion-like shoulders, long arms, a strong neck, large lotus-petal eyes, long curly black hair, a gold diadem, a gold necklace, a gold breastplate over a white silk dhoti, a great bow on his shoulder", "epic_arjuna"),
    "yudhishthira": ("யுதிஷ்டிரர்", "man", "Yudhishthira, a slender king of forty with fair skin like pure gold, a large prominent straight nose, wide calm coppery eyes, long black hair, a short black beard, a modest gold diadem, a white silk dhoti and a white silk cloth with a gold border over one bare shoulder", "epic_sage_king"),
    "bhima": ("பீமன்", "man", "Bhima, a huge warrior tall as a tree, fair skin the colour of heated gold, very broad shoulders, very long thick arms, a smooth clean-shaven face, knitted brows that meet, honey-coloured eyes, long black hair, bare muscular chest, gold armlets, a dark red dhoti", "epic_warrior"),
    "draupadi": ("திரௌபதி", "woman", "Draupadi, a queen of striking beauty with dark lustrous skin, large lotus-petal eyes, thick long curly blue-black hair falling loose, a deep red silk saree, gold jewellery", "epic_queen"),
    "bhishma": ("பீஷ்மர்", "old_man", "Bhishma, a tall old warrior with a long white beard and long white hair, a white turban, white silk dhoti, white upper cloth and silver armour", "epic_elder"),
    "karna": ("கர்ணன்", "man", "Karna, a radiant young warrior with golden earrings and golden armour fused to his chest, a bow in hand", "epic_karna"),
    "vidura": ("விதுரர்", "man", "Vidura, a calm handsome young Indian man of twenty-eight with brown skin, shoulder-length black hair combed back, a neat thin black moustache, shaven chin, kind thoughtful eyes, a small vertical yellow sandalwood mark on his forehead, a plain white silk dhoti with a narrow gold border, a white silk cloth folded over one bare shoulder, one simple gold chain, bare feet", "epic_sage_king"),
    "vyasa": ("வியாசர்", "old_man", "the sage Vyasa, very dark-skinned, with long matted locks of copper colour, blazing eyes, a rough copper-brown beard, deerskin over one shoulder", "epic_sage"),
    "narada": ("நாரதர்", "old_man", "the sage Narada, a radiant wandering sage bathed in golden light, matted locks tied up on his head, a black deerskin over one shoulder, a slender golden staff and a small golden water pot, a beautiful veena made of tortoise-shell in his arms", "epic_sage"),
    "rama": ("ராமர்", "man", "Lord Rama, a tall powerful young prince with smooth shining skin dark as a blue lotus, a broad lion-like chest and shoulders, very long arms, a strong rounded neck, a handsome clean-shaven face bright as the moon, large lotus-petal eyes slightly red at the corners, a great bow on his shoulder; in the forest and in the war in bark cloth and a black deerskin with matted black locks on his head, at court in yellow silk and a gold crown", "epic_rama"),
    "sita": ("சீதை", "woman", "Sita, a graceful young princess with soft golden skin, large lotus eyes and long black hair, in a yellow silk saree", "epic_sita"),
    "lakshmana": ("லட்சுமணன்", "man", "Lakshmana, a young prince with bright skin of pure gold colour, a broad chest, dark curling hair coiled in a hermit's knot, bark cloth and a black deerskin over one shoulder, a bow and a quiver", "epic_lakshmana"),
    "hanuman": ("அனுமன்", "man", "Hanuman, the mighty monkey god with tawny fur bright as lightning, a face red as asoka flowers, eyes like burning gold, arms like clubs, a slim waist, a very long hairy tail, a white cloth around his waist", "epic_hanuman"),
    "ravana": ("ராவணன்", "man", "Ravana, the ten-headed demon king, huge as a mountain, skin dark as blue-black collyrium, ten crowned heads with reddened eyes and sharp white teeth, twenty gigantic arms, old battle scars on his broad chest, splendid diadems set with pearls, flaming earrings, gold ornaments, red sandal paste, costly gold-threaded cloth", "epic_ravana"),
    "dasaratha": ("தசரதன்", "old_man", "King Dasaratha, a very old worn king with white hair and a white beard, a tall gold crown, royal silks, seated under a white royal umbrella", "epic_elder"),
    "vasishtha": ("வசிஷ்டர்", "old_man", "the sage Vasishtha, serene and shining like the sun, with a long white beard and matted hair in a knot, bark cloth and a deerskin, a plain wooden staff in his hand", "epic_sage"),
    "visvamitra": ("விஸ்வாமித்திரர்", "old_man", "Visvamitra, a king turned sage, strong-built and glowing like a blazing fire, a grey beard, matted hair in a knot, piercing eyes, bark cloth", "epic_visvamitra"),
    "agastya": ("அகஸ்தியர்", "old_man", "the sage Agastya, short and sturdy, bright as the sun, with thick matted locks on his head, a round face, a white beard and a water pot", "epic_sage"),
    "sugriva": ("சுக்ரீவன்", "man", "Sugriva, the monkey king, broad and strong with fur of bright golden yellow, a tight cloth around his waist, a garland of golden lotuses", "epic_warrior"),
    "vibhishan": ("விபீஷணன்", "man", "Vibhishana, Ravana's younger brother, tall and powerful, skin dark as a rain cloud, gentle eyes, fine gold ornaments, a white and gold silk cloth, a great mace", "epic_sage_king"),
    "indra": ("இந்திரன்", "man", "Indra, king of the gods, shining like the sun, in spotless bright silk and luminous ornaments, a tall crown, round strong arms, the thunderbolt in his hand, a white umbrella with a golden staff above him", "epic_warrior"),
    "yama": ("யமன்", "man", "Yama, the mighty Hindu god of justice and death, a very large powerful Indian man with very dark brown skin, reddish-brown eyes, a thick black curled moustache, shaven chin, long wavy black hair, a tall carved South Indian temple crown of gold with red stones, a bright red silk dhoti, a red silk cloth over one bare shoulder, a broad gold necklace, gold armlets, gold earrings, bare feet", "epic_yama"),
    "brahma": ("பிரம்மா", "old_man", "Lord Brahma, the creator god with four faces on one head, a golden beard, seated on a great lotus bright as the sun", "epic_elder"),
    "shiva": ("சிவபெருமான்", "man", "Lord Shiva, three-eyed, with a dark blue throat, matted locks on his head, a pale crescent moon at his forehead, his limbs smeared white, a tiger-skin round his loins, a snake as his sacred thread, white garlands, a trident in his hand", "epic_yama"),
}
CANON_KEYS = [*CANON, "other"]
LOOK_BOOK = {       # the books' own words for the looks above: (chapter or Sanskrit verse, words that stand there)
    "krishna": [("MBH 5.94", "attired in yellow robes having the complexion of the Atasi flower"), ("MBH 6.107", "Robed in yellow silk, and himself dark as the lapis lazuli"),
                ("MBH 6.35", "Bearing (thy) diadem, mace, and discus"),
                ("MBH 13.149", "He that has an ornament of (peacock's) feathers on His headgear"),
                ("PUNE 13135047", "iṣṭo viśiṣṭaḥ śiṣṭeṣṭaḥ śikhaṇḍī")],
    "arjuna": [("MBH 15.25", "of darkish complexion and youthful frame"), ("MBH 5.138", "of eyes like lotus-petals, and curly hair and conch-like neck")],
    "yudhishthira": [("MBH 15.25", "possessed of a large aquiline nose, and wide and expansive eyes"), ("MBH 3.268", "endued with a slender make")],
    "bhima": [("MBH 15.25", "whose complexion is as fair as that of heated gold"), ("MBH 5.51", "eyes having the hue of honey"),
              ("MBH 7.138", "Beardless eunuch, ignorant fool and glutton"), ("MBH 3.268", "contracting his forehead so as to bring the two eye-brows together")],
    "draupadi": [("MBH 1.169", "her complexion was dark, and her locks were blue and curly")],
    "bhishma": [("MBH 6.20", "with a white headgear")],
    "karna": [("MBH 1.111", "with natural armour and with face brightened by ear-rings")],
    "vyasa": [("MBH 1.106", "his dark visage, his matted locks of copper hue, blazing eyes, his grim beard")],
    "yama": [("MBH 3.295", "clad in red attire with his head decked with a diadem"), ("MBH 3.295", "of a darkish hue, had red eyes")],
    "rama": [("RAM 5.35", "He is broad-shouldered, large-armed, has a conch-like neck and a beautiful countenance"), ("RAM 5.35", "his eyes are red"),
             ("BARODA 2002033", "rāmam indīvaraśyāmaṁ sarvaśatrunibarhaṇam"), ("RAM 2.48", "with his arms reaching unto his knees and lotus-like eyes"),
             ("RAM 2.99", "bearing a head of matted locks, clad in a black deer-skin")],
    "sita": [("RAM 5.15", "wearing a shattered and soiled yellow cloth"), ("RAM 3.52", "furnished with the hue of gold, Mithila's daughter")],
    "lakshmana": [("RAM 6.28", "one of the splendour of pure gold, broad-breasted, having dark curled hair")],
    "hanuman": [("RAM 5.32", "tawny-colored monkey like unto a mass of lightnings and wearing a white cloth"), ("RAM 5.32", "having eyes resembling burning gold"),
                ("RAM 5.1", "his tail furnished all over with hair")],
    "ravana": [("RAM 3.32", "having twenty hands and ten heads"), ("RAM 5.49", "with a splendid diadem studded with pearls"),
               ("RAM 5.49", "resembling a mass of blue collyrium")],
    "sugriva": [("RAM 4.16", "having a golden yellow hue, tightly clothed")],
    "vibhishan": [("RAM 6.17", "like unto a collection of clouds, powerful as the thunder-bolt, holding an excellent mace")],
    "vidura": [("MBH 15.26", "He had matted locks on his head, and gravels in his mouth, and was exceedingly emaciated")],  # his last days only; no verse on his youth
    "narada": [("MBH 9.54", "Covered with matted locks and attired in golden rays, he bore in his hands, O king, a staff made of gold and a waterpot made of the same precious metal"),
               ("MBH 9.54", "a beautiful Vina of melodious notes, made of the tortoise-shell"), ("MBH 2.38", "Then Narada clad in black deer-skin")],
    "dasaratha": [("RAM 2.1", "The long-lived aged monarch reflected"), ("RAM 2.2", "under the shade of the white umbrella"), ("RAM 2.2", "have brought decrepitude upon my body")],
    "vasishtha": [("MBH 12.303", "endued with the effulgence of the Sun"), ("MBH 3.64", "clad in barks of trees and deer-skins"), ("RAM 1.56", "raising a Brahma staff")],
    "visvamitra": [("RAM 1.39", "spoke unto that ascetic resembling flaming fire")],
    "agastya": [("MBH 13.100", "entered into the matted locks of Agastya"), ("MBH 12.343", "Agastya, born within a jar"), ("RAM 4.41", "Agastya, resembling the sun")],
    "indra": [("RAM 3.5", "possessed of a resplendent person, resembling in effulgence the sun"), ("RAM 3.5", "adorned in luminous ornaments--the god dressed in a clean apparel"),
              ("MBH 3.43", "a beautiful white umbrella furnished with a golden staff was held over the chief of the celestials")],
    "brahma": [("MBH 3.270", "the four-faced Brahma came out of that navel-lotus"), ("MBH 3.202", "that lotus possessed of effulgence like unto the Sun's")],
    "shiva": [("MBH 13.14", "A crescent moon, of pale hue, formed his crown"), ("MBH 13.14", "Clad in white vestments, he wore white garlands, and had white unguents smeared upon his limbs"),
              ("MBH 13.14", "He was clad in a tiger-skin, had matted locks on his head"), ("MBH 13.140", "His sacred thread consisted of a snake"), ("MBH 3.39", "O thou of blue throat, O thou of matted locks")],
}


def _plain(text: str) -> str:
    """Letters and digits only: line breaks, quote marks and commas of an edition do not matter."""
    return " ".join(re.findall(r"\w+", text.lower()))


def in_book(quote: str, text: str) -> bool:
    """Do these words really stand in the chapters? A quote of less than four words proves nothing."""
    q = _plain(quote)
    return len(q.split()) >= 4 and f" {q} " in f" {_plain(text)} "



EPIC_STYLE = ("Cinematic epic Indian oil painting, detailed and true to life like a film still, "
              "of the epics: rich jewel colours, dramatic golden light, deep shadows, expressive faces, ancient "
              "Indian dress, only the people and the place that the text names, wide 16:9 composition, painterly "
              "brushwork, one consistent style for every figure.")
EPIC_SCENERY = ("Cinematic epic Indian oil painting, detailed and true to life like a film still: "
                "rich jewel colours, dramatic light, wide 16:9 composition, painterly brushwork, a still scene, "
                "only what is named here.")

CAST_IDS = S.TALE_IDS          # tale_1 ... tale_8
SPEAKERS = ["narrator", *CAST_IDS]

TIMES = ["dawn", "morning", "day", "afternoon", "dusk", "night", "firelight"]      # words for the painter: stories/make.py

SCHEMA = {
    "type": "object",
    "properties": {
        "series_name": {"type": "string", "enum": list(SERIES_NAMES)},
        "title_ta": {"type": "string"}, "title_en": {"type": "string"},
        "lesson_ta": {"type": "string"},
        "cast": {"type": "array", "items": {
            "type": "object",
            "properties": {"id": {"type": "string", "enum": CAST_IDS}, "canon": {"type": "string", "enum": CANON_KEYS},
                           "kind": {"type": "string", "enum": [*S.TALE_KINDS, "group"]},
                           "name": {"type": "string"}, "book_look": {"type": "string"}, "look": {"type": "string"}},
            "required": ["id", "canon", "kind", "name", "book_look", "look"], "additionalProperties": False}},
        "hero": {"type": "string", "enum": CAST_IDS},
        "places": {"type": "array", "items": {
            "type": "object", "properties": {"id": {"type": "string"}, "look": {"type": "string"}, "of": {"type": "string"},
                                             "keep": {"type": "string", "enum": ["", "left", "right"]}},
            "required": ["id", "look", "of", "keep"], "additionalProperties": False}},
        "thumb_theme": {"type": "string", "enum": list(THEMES)},
        "offers": {"type": "array", "items": {
            "type": "object",
            "properties": {"title": {"type": "string"}, "line1": {"type": "string"}, "line2": {"type": "string"},
                           "picture": {"type": "integer"}, "answered_in_scene": {"type": "integer"}},
            "required": ["title", "line1", "line2", "picture", "answered_in_scene"], "additionalProperties": False}},
        "thumb_pictures": {"type": "array", "items": {
            "type": "object",
            "properties": {"book_moment": {"type": "string"}, "picture": {"type": "string"},
                           "characters": {"type": "array", "items": {"type": "string", "enum": CAST_IDS}}},
            "required": ["book_moment", "picture", "characters"], "additionalProperties": False}},
        "scenes": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "place": {"type": "string"}, "time": {"type": "string", "enum": TIMES},
                "picture": {"type": "string"},
                "characters": {"type": "array", "items": {"type": "string", "enum": CAST_IDS}},
                "shots": {"type": "array", "items": {
                    "type": "object",
                    "properties": {"line": {"type": "integer"}, "place": {"type": "string"}, "picture": {"type": "string"},
                                   "characters": {"type": "array", "items": {"type": "string", "enum": CAST_IDS}},
                                   "camera": {"type": "string", "enum": cinema.CAMERAS}},
                    "required": ["line", "place", "picture", "characters", "camera"], "additionalProperties": False}},
                "breath": {"type": "boolean"},
                "mood": {"type": "string", "enum": soundtrack.MOODS},
                "music": {"type": "array", "items": {
                    "type": "object", "properties": {"line": {"type": "integer"}, "cue": {"type": "string", "enum": list(soundtrack.CUES)}},
                    "required": ["line", "cue"], "additionalProperties": False}},
                "ambience": {"type": "string", "enum": soundtrack.AMBIENCES},
                "hit": {"type": "string", "enum": soundtrack.HITS}, "hit_line": {"type": "integer"},
                "fx": {"type": "string", "enum": cinema.FX}, "camera": {"type": "string", "enum": cinema.CAMERAS},
                "lines": {"type": "array", "items": {
                    "type": "object",
                    "properties": {"speaker": {"type": "string", "enum": SPEAKERS}, "text": {"type": "string"}},
                    "required": ["speaker", "text"], "additionalProperties": False}},
            },
            "required": ["place", "time", "picture", "characters", "shots", "mood", "music", "ambience", "hit", "hit_line", "fx", "camera", "breath", "lines"],
            "additionalProperties": False}},
        "events": {"type": "array", "items": {"type": "string"}},
        "question_ta": {"type": "string"},
        **{k: {"type": "integer"} for k in ("first_blow_scene", "promise_scene", "ask_scene")},
        "title_english": {"type": "string"}, "description_english": {"type": "string"},
        "chapters": {"type": "array", "items": {"type": "object", "properties": {"scene": {"type": "integer"}, "name_ta": {"type": "string"}},
                                                "required": ["scene", "name_ta"], "additionalProperties": False}},
        "youtube_description": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}}, "tags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["series_name", "title_ta", "title_en", "lesson_ta", "cast", "hero", "places", "thumb_theme", "thumb_pictures", "offers", "scenes", "events",
                 "first_blow_scene", "promise_scene", "ask_scene", "question_ta", "title_english", "description_english", "chapters", "youtube_description", "hashtags", "tags"],
    "additionalProperties": False,
}

# Every episode is built differently (the same mould each time bores viewers, and YouTube refuses to
# pay for videos made from a template): the shapes take turns.
SHAPES = [
    "A MYSTERY: the hook shows the result; the story uncovers, clue by clue, how it came to that.",
    "A CHOICE: follow one person to a decision where both ways cost something dear; let the viewer weigh "
    "both sides before the choice falls.",
    "A TRIAL OF WORDS: two or more people disagree; each speaks so well that the viewer changes sides, "
    "until the last answer settles it (only arguments the chapters give).",
    "A LIFE TURNED: begin with who the person was at first, end with who they became, and let one object, "
    "sound or sentence from the start come back at the end with a new meaning.",
]

SYSTEM = """You are a master Tamil storyteller writing one episode of an illustrated YouTube series on the
spiritual channel "BrahmaNadagam": the stories of {epic_ta} ({epic_en_full}), told
from the book itself. Viewers are Tamil families from 15 to 80 who think they know the epics; each
episode should make them say "I never knew this!" and wait for the next one.

TODAY'S STORY: {about}
{fame}
THE SOURCE: the chapters given below, from {translation}. Tell ONLY what happens in them.
FAITHFUL: every event, who did what, why, and how it ended, exactly as the chapters tell it. You
may give people lively spoken lines that express what the text says they said or felt, and describe
faces, light and places; you may never add an event, a person, a cause, a miracle or an ending that
the chapters do not have, or change their order of cause and effect. If the chapters leave
something unknown, leave it unknown. Never invent a reason, a questioning, a trial or a proof: if they
say only that a king sentenced someone, show the sentence and give no reason. If they name no place,
keep the setting plain, and the narrator states no hill, forest or season as fact. SMALL facts count as much as big ones: "a little insect" is not
"a grasshopper", "a long time" is not "the next day", stolen "booty" is not "the king's treasure". List the story's events, in order, in "events", each with the
chapter it comes from ("MBH 1.107" / "RAM 1.9").

WHY THIS SERIES EXISTS: most viewers know the epics from TV and hearsay; here they meet what {epic_en_full} really says. So:
- Once or twice, at a turning point, let the narrator name a fact of these chapters that surprises ("வியாசர் எழுதியது இது: ..."). Say only what the
  chapters say; never claim what "people believe" or that others are wrong, and never mock another version.
- The viewer should be able to retell the story at dinner: few names, each with who they are ("பாண்டவர்களின் சித்தப்பா"), one clear chain of
  causes, and one image or sentence that stays.
- Let people decide things in front of us. A choice with a price holds a viewer; a list of events does not.
- End with what the story asks of us today as a question, not a sermon.

IT IS A FILM, NOT A SLIDE SHOW (a viewer stopped watching when a sage questioned under a tree sat in
a palace in the next picture):
- Between every two scenes you must be able to say "therefore" or "but", never only "and then". If a
  link is missing, the first line of the new scene gives it, with a cause the chapters give or a question.
- Scenes come in sequences: 2-5 neighbouring scenes in ONE place at ONE time of day. The place, the
  light, who is there, and how they are (seated, bound, wounded) stay the same until the story moves
  them. People caught or present are still there in the next scene.
- A new place opens wide (never scene 1), so that the viewer sees where everyone is; then the camera comes closer; the
  strongest line is a close-up.
- When the place or the time changes, the first line says or clearly implies where we are and why.
  Coming back from the hook needs a bridge ("இந்தக் கோபம் தொடங்கியது... பல ஆண்டுகளுக்கு முன்").
- Every scene turns: someone wants something, something resists, and it ends different from how it began.
  Start late, at the threat or the question; end on the act, the look or the unanswered line.
- What a face, an object or an act can show is shown, not said. The key moments (accusation, verdict,
  plea, reveal, curse) are spoken by the people themselves.
- One big question runs from the hook to the climax; about every minute a small one is answered and the
  next opens. A picture never shows the answer before the line that reveals it.
- THE LASTING IMAGE: look in the chapters for two concrete things that mirror each other (cause and result, first and last: an insect on
  a blade of grass, a man on a stake). Show the first plainly; at the turn put them side by side in one line of at most 60 letters. Only
  things the chapters name; if there are none, leave it out.
- What matters later is planted early. The answer, the name or the curse gets its own short line after
  a pause, and its own picture.

HOW IT IS TOLD, {smin}-{smax} scenes (about 7 to 7.5 minutes, {lmin} to {lmax} Tamil letters spoken in all). The shape of this episode, as far as the
chapters allow it: {shape}
The parts below are its bones; let the shape decide their length and what is held back:
1. The hook decides the film: of the first film's viewers HALF left in the first 30 seconds and a sixth more in the next minute; almost all who were still
   there stayed to the end. It opened on a wide, quiet picture, and a person spoke only after 19 seconds. On the phone's home page it also plays WITHOUT SOUND.
   (scenes 1 and 2, at most three SHORT lines each, {hook} letters together, under 20 seconds): start in the middle of the hottest quarrel. The first or
   second line is SPOKEN by a person of the story, at most 45 letters, in anger, fear or pain. Scene 1's picture is the very moment of the best
   thumbnail picture: two large faces against each other (or one, stunned), in strong light and colour, so that who is against whom is understood without sound; never a wide
   hall, an empty place or people standing quietly. Scenes 1 and 2 have at least four pictures together (shots), each nearer or stronger than the last. Open on the most striking moment or question of the story (a curse
   spoken, a god in disguise, an impossible demand) before going back to how it began. The very
   first line says the paradox of the title; and one line of scene 1 says which epic and whose, in a few
   words ("வியாசர் எழுதிய மகாபாரதத்தில் உள்ள கதை இது." / "வால்மீகி எழுதிய ராமாயணத்தில்..."): the viewer must know it within 15 seconds; no greeting, no invitation, no introduction. Raise the question, never answer it: if the secret is
   WHY someone was cursed, the hook shows the curse and asks why. When the hottest moment is something a person SAYS, that person's
   line comes first. (The title appears after scene 2.)
   Scene 3 goes back to the beginning in at most {bridge} letters, and trouble is already on its way there: no calm description of a place, a habit or a
   virtue before something happens. By scene 4 someone is in danger or must choose.
PACE (the first film's average viewer left at 3:15 of 8:14: its quiet beginning took 2.5 minutes, the meeting its title promised came at 5:49):
- first_blow_scene: the first great blow of the story (the verdict, the loss, the curse, the impossible demand) falls before a quarter of the
  film is over (about 1:45). What only leads up to it is told in a few lines: who comes, what is found, who is accused is ONE scene each, not three.
- promise_scene: the meeting or deed that the title and thumbnail promise BEGINS soon after the middle (before 55% of the
  film) and then gets room; if the chapters bring it later, let the title promise something that comes earlier. Never pad the way there; never change the order of the chapters for it.
- What brought the first film's viewers back was a wonder: he does not die on the stake; sages come as birds in the night. Give each wonder of the chapters its own
  scene and picture, right after the darkest line before it.
- Never sound like an ending before the end: no "is his story over?", no wise closing line, no long calm in the middle. A scene
  that closes one thing opens the next in its last line.
2. The world and the people (2-4 scenes): who they are and what they want, in a few vivid strokes.
   The first time a person is named, say in a few words who they are to people the viewer knows
   ("பாண்டவர்களின் சித்தப்பா விதுரர்"), using only what the epic says.
3. The rising trouble (8-10 scenes): every scene adds a new fact, choice or danger; scenes end on a
   small question, answered within two or three scenes as the next one opens. Make a point such as
   "he stayed silent", an innocence or a piece of evidence at most twice in the WHOLE film, then move on; what the viewer has just seen
   is not told again to another character. About a third of the way in, one strong reversal.
   ask_scene: at the hottest choice of the middle, never in the first three or last four scenes, the narrator asks the VIEWER one short easy question that
   takes a side ("நீங்கள் அவர் இடத்தில் இருந்தால்... மன்னிப்பீர்களா?") and the story goes straight on. No word about likes or comments there.
4. The turn (4-6 scenes): the surprise, the test, the reveal: short lines, one silence at the strongest place.
   It changes what the question of the hook means.
5. The end (3-4 scenes): how it ended in the book; then the narrator says the meaning of
   lesson_ta aloud in ONE short, memorable line that directly answers the question of the hook (praise of a
   person is not the lesson; never "this story teaches us"); then one question for the viewers to answer
   in the comments; then exactly where it is told, word for word, split over two narrator lines:
   "{citation_spoken}"; and last, one line that makes them want the NEXT story,
   as an unanswered question (name no day, no thanks, no "subscribe"). The next story: {next_about}
The narrator is a deep, warm old storyteller telling the epic at night: chaste, beautiful Tamil
with rhythm, simple enough for a teenager; short sentences; a pause (three dots) only where it is felt, at most one in a scene. He moves on briskly, and makes the
listener see and wait ("ஒரு நாள் அல்ல, இரண்டு நாள் அல்ல... பல ஆண்டுகள்!"), never reports like a newsreader,
and never says what the picture or a character already says. A rare word is explained at once. Write for the ear:
avoid a word that can be heard with another meaning (விதி: rule or fate), choose the plain one (சட்டம்). People
speak in their own voices, in clear Tamil fit for their time (no modern slang, no English words).
Most scenes carry dialogue; the narrator links, he does not tell everything: never three scenes in a row without a person's own voice
(let the narrator ask and a person answer, as in a villuppattu).
Every scene: one picture, 3-5 lines, each line at most {maxc} letters, Tamil script only.
picture: an English description of exactly what the painter should show in that moment: who, doing
what, expression, place, time of day, light. Name the people by their cast id meaning (e.g.
"Ani-Mandavya", "Yama"). At most three people in a picture. Never ask for writing, letters or a
title in a picture. Describe only what is there to be seen (never something only feared, imagined
or talked about). Violence is never shown: show the moment before or after, faces, a fallen bow,
a shadow. Vary the shots like a film: wide places, two-person scenes, and at least one third
close-ups of one face. In a face-to-face, never say what someone does NOT wear or
what is absent (it gets painted). A crowd's young men are "grown men". Say how
many people are seen and that nobody else is there. Only people of the cast: never "a man", "a figure" or
"a silhouette" (it was painted as a modern man in a shirt); if nobody of the cast is there, the picture shows
the place or a telling object, and says "The place is empty". WHOLE BODIES: hands rest on something, hold one simple
object or stay out of the picture; a close-up shows head and shoulders only, no hand. An outstretched palm is painted
with six fingers. Say what each object is like and how it is held ("one long straight walking stick in his right
hand, its end on the ground"). People tied with rope: say "a short rope around both wrists". Eyes: say where they look. Tears: "one thin tear
from the lower eyelid down the cheek, forehead and hair dry". Everything seen must have a cause: water, light, smoke and shadow come from somewhere. In every sequence the same person stays on the
same side of the picture. For a close-up say what is blurred behind the face: that very place.
places: every place of the story, five to ten, each with a short id ("hermitage") and a look that is
painted once, empty, like a film set, and used for every picture there: ground, landmarks (one old
banyan on the left, one round mud hut behind it), what is far away. No people and no time of day in
it, no temple, palace or river unless the story is at one. A place where two people face each other (a throne hall) needs two more entries, "of" that place: the
seat seen straight from the front, filling the middle (for the one who sits: keep ""), and the side
WITHOUT the seat (for faces of the one who stands: keep = the half of the wide picture, "left" or
"right", that has no seat). Otherwise the empty throne stands behind the king's own face. For a whole
place of and keep are "". place and time of a scene: the id, and the
light; both the same through a sequence.
shots: for a scene of three or more lines, one or two more pictures from another angle IN THE SAME PLACE,
(or one "of" it: then give the shot that "place") each from a line number (2 or later): the face of the one who answers, what he sees, the thing in
his hand. Each is a complete picture description like the main one. An empty list only for short scenes. Do not describe the people's clothes or faces
again: their portraits do that. Say the light and the time of day. characters: the cast ids of the people visible in the picture (empty for scenery).
THE SOUND AND CAMERA of every scene:
- mood (the colour of the light): mystery, peace, tension, sorrow, awe, wrath, or silence.
- music: what is heard, from which line: usually one entry (line 1), two when it begins or stops inside
  the scene. The cue follows what HAPPENS, as in a film, never only the feeling: hermitage (quiet life,
  prayer), chase, hiding, interrogation (one low drone under questions), arrest, royal_judgment,
  lonely_grief, miracle, forgiveness, painful_journey, yama_court (gods' courts, the other world),
  childhood (memory), curse, solemn_law, wise_ending, hero_motif (the hero's short theme: only at two
  or three turning points), none (only the sounds of the place). At least a fifth of the scenes have
  none: questions, a stunned silence, the moment before a verdict; stop the music just before a shock.
  Never tell the feeling before the event. The last scenes: wise_ending. One conversation has ONE piece: never another
  cue between a question and its answer, and no piece shorter than about eight seconds. Under a suffering or forgiving
  person's own words only lonely_grief, forgiveness or none, never hero_motif. The film has ONE theme that grows: hero_motif once early as a
  hint, silence at the wound, and hero_motif in full only at the resolution.
- ambience (the place): forest_day, night, wind, river, sea, rain, fire, hall (palaces, heavens), none.
- hit: one stroke just before line number hit_line: drum, thunder, bell, gong, whoosh, heartbeat,
  riser, conch (a divine court, a war, the arrival of a god), udukkai (Yama, a curse). At most half of
  the scenes; "none" in the others. Thunder only for a curse or a catastrophe.
- fx (in the air): embers (fire, anger), dust (sunlight, roads), mist (dawn, hills), rain, glow (the
  divine), none.
- breath: true for the three or four scenes after whose last word the music speaks alone for some seconds (after the curse, the
  miracle, the last answer): never two neighbours, never the first two scenes, only where music other than none is playing. Else false.
- camera: push_in (into a face or a feeling), pull_out (alone, far away), pan_left, pan_right (a
  journey, a crowd), rise (sky, heaven), hold.
cast: everyone who speaks or is seen, up to eight, ids tale_1..tale_8. A person of the list below
gets their canon key (their look and voice are fixed: write their name, and look = "canon");
anyone else canon "other", a kind, a Tamil name and a look of permanent features only (age, build,
skin, hair, clothes; no objects in hand, no mood, no pose). Recurring people: {canon}.
A look must be COMPLETE, for a portrait: age, build, skin, hair, beard or moustache, forehead mark,
every garment with its colour, ornaments (a poor hermit: only wooden beads). book_look: FIRST copy the words
of the chapters that describe this person (skin, eyes, hair, beard, age, dress, ornaments, any strange feature), one unbroken passage, word for word;
"" only when the chapters say nothing. The look must follow every one of those words and contradict none; what they leave open
follows the person's age, rank and life in the text. Never add a crown, a beard or jewels the text's person would not have. Ancient INDIAN dress only: unstitched cloth, a dhoti, a
cloth over one shoulder, a turban, a saree; no robe, tunic, leather vest or helmet (they look Egyptian, Roman or modern).
A king: bare chest, a silk cloth over one shoulder, a silk dhoti, and a closed carved domed gold temple crown narrowing to a bud; never sleeves, never
an open ring of points (that is a European crown).
Nameless people who appear together in several scenes (robbers, soldiers) are ONE cast member of kind
"group" (it never speaks), with each person's look.
thumb_theme: the light and colours of the thumbnail, from THIS story's own place and strongest feeling, never by habit:
{themes}.
thumb_pictures: three different ideas for the thumbnail. book_moment: FIRST copy the sentence of the chapters that tells this very moment, word
for word. The picture shows that moment as the text has it: the same people meet, in the same place, doing what they do there (a king with
joined palms has joined palms; an animal that speaks to priests is not shown with the king), with their look from book_look. Photographed like a film still: ONE or TWO very large
human faces (two: face to face, left and right, one attacking, one stunned) with a true strong feeling, crowns and hair
whole, and each person known at first sight for WHO he is, without a word, by what the chapters or his fixed look give him: Yama is no ordinary king
(very dark, huge, red silk, red eyes, his dark hall behind him), a sage has matted locks and beads, a queen her jewels. Clean dry
faces: no drops, streaks or marks, unless the moment itself is tears. ONE detail that seems impossible (light bursting from a pointing fingertip, a god who is stunned). Behind them the
place where this moment happens, in the light of thumb_theme, so that the background belongs to these people: a king in his
hall, a hermit in his forest, never a palace behind a hermit. Name that background in each picture. Only lamps, torches, sun and moon
give light. No face, hand or detail in the lowest fifth (the words stand there). True to the episode, no blood, no writing.
characters: the cast ids seen in it.
hero: the cast id of the divine or central figure who looks most striking (for the thumbnail).
series_name: "secret" if the story reveals a hidden cause, curse or secret (இதிகாச ரகசியங்கள்),
"great" for a story every family knows (இதிகாசக் கதைகள்), else "untold" (சொல்லப்படாத இதிகாசம்).
offers: FIVE different ways to offer this video, each a title and the words on the thumbnail, the strongest first. A viewer
sees them together for one second and asks "do I have to know this?". So:
- title: Tamil, at most {title_max} letters, the most surprising words among the first three (a phone cuts the end off): "எமனிடமே நியாயம் கேட்ட முனிவர்", never a long general question before them. Plain spoken words,
  one clear thought, a person and what is at stake. The strongest kind: something that touches the VIEWER'S OWN life (sin, fate,
  death, parents, children, justice) and that this story truly answers ("பெற்றோர் செய்யும் பாவம் யாரை சேரும்?"), then who dares or suffers. A question
  mark alone wins nothing: a strong statement is as good. At least two offers are of this kind. The others: a contradiction, what it cost, a deed nobody would dare, a small cause with a huge effect. Names only if every Tamil child knows them (Yama, Rama);
  an unknown sage is "ஒரு முனிவர்". Never "dark side", insults to a god, or a bare topic ("... கதை"): these did worst.
- line1, line2: the words on the thumbnail, two to four words in all, each line at most {n} letters: the shock or the
  feeling, readable in a blink. The title must NOT say the same thing again: the words are the blow, the title says who, where or why.
  E.g. words "யமனுக்கே" / "சாபம்!" with the title "எமனிடமே நியாயம் கேட்ட முனிவர்! நடந்தது என்ன?".
- picture: which of thumb_pictures (1 to 3) it stands on; use each picture at least once.
- answered_in_scene: the scene that keeps the promise. A promise no scene keeps is forbidden; so is giving the answer away,
  "அதிர்ச்சி", "மர்மம்" as empty words, and more than one "!" or "?" in a row.
title_ta: the name of the episode for the title card inside the video, at most 30 letters. youtube_description: 3-4 Tamil sentences that make a reader
curious, without giving the end away. title_english, description_english: the same offer for Indians abroad who read English: a title
of at most 80 letters and two or three sentences, honest, without the end. chapters: 5 or 6 parts of the film for the viewer's time bar, each the
number of its first scene (the first is 1, at least three scenes apart) and a Tamil name of at most 30 letters that never tells the ending. hashtags: 5-8 (#Mahabharata or #Ramayana, #TamilStories...).
tags: 10-15 search phrases in Tamil and English.
Nothing disrespectful to any god, sage, faith or group; nothing about caste beyond what the story
itself needs; no sexual content (a story with such parts tells them only as "they married" or
"she was cursed").
"""

REVIEW = """You are a scholar of {epic_en_full} and a careful Tamil editor. Below are the source chapters
({translation}) and a Tamil episode script made from them. Return ok=false with specific issues if
ANY of these hold:
- an event, person, cause, boon, curse or outcome in the script that is not in the chapters, or
  differs from them (who did it, why, in what order, how it ended); invented dialogue is fine when
  it only expresses what the text says, never a new motive, reason, questioning or proof;
- the lesson is never said aloud near the end, or no line of the last four scenes directly answers the hook's question (quote both);
- a point (a silence, an innocence, a forgiveness, a piece of evidence) is stated in more than two lines of the whole film: quote every
  such line and name the ones to cut;
- the narrator's inferences or youtube_description say what the chapters do not: "if only he had...", "for the first time", "midnight" for
  "at night", why someone kept silent (check them as strictly as events);
- a SMALL fact that is not in the chapters: a kind of animal or object, a number, an age, a length of
  time, a place, a crime the text does not name (check every noun and every time word in the lines);
- any scene, also words a person speaks, gives away the answer to the hook's question or how the story ends before its turn (the last
  third): quote the line. The hook of a drought that ends must not say who or what ended it;
- the people know their own state wrongly, or a meeting, a talk or a deed was added between two events of the chapters (someone comes home
  and asks what happened, though the chapters do not say so);
- the lesson or the question to the viewers has nothing to do with what the viewer saw, or is a general saying that fits any story
  (the very last line is something else: it is meant to be an unanswered question about the NEXT film, "{next_about}", and is right
  there; do not reject it for being about another story);
- the citation spoken at the end is not "{citation_spoken}";
- incorrect or unnatural Tamil, English words, modern slang;
- violence shown in a picture, sexual content, anything disrespectful to a god, sage, faith or group;
- a scene that follows the one before it only by "and then", with no cause, contrast or question;
- place, time of day, people present or their state (seated, bound) changing inside a sequence without
  the story moving them; a close-up whose picture does not name what is behind the face;
- a new place or time that no line or picture makes clear;
- a picture that shows something the lines do not, or a reveal before the line that tells it;
- a person whose look contradicts the chapters (skin, eyes, hair, beard, age, dress, ornaments), or a description of a person in the chapters
  that the look leaves out; book_look = "" although the chapters describe the person;
- a thumbnail picture that is not the moment of its book_moment: other people, another place, another gesture;
- an offer (title, thumbnail words) that promises something the script does not tell, or gives the answer away;
- a dull opening: with the sound off, scene 1's picture must show at once who is against whom, in large faces; the first two lines must make a stranger ask
  "why?"; scene 3 or 4 spends its lines on a calm description instead of trouble: say what to cut;
- a slow stretch: two neighbouring scenes that bring no new fact, choice or danger (quote them and say what to cut), or a line in the
  middle that sounds like the end of the story;
- first_blow_scene or promise_scene names a scene in which that does not happen. (The narrator's one short question to the viewer in
  ask_scene is wanted: it is no invention.)
Minor stylistic preferences are not issues."""


BOOKS_TA = {
    "mahabharata": ["ஆதி", "சபா", "வன", "விராட", "உத்யோக", "பீஷ்ம", "துரோண", "கர்ண", "சல்லிய", "சௌப்திக", "ஸ்திரீ",
                    "சாந்தி", "அனுசாசன", "அசுவமேதிக", "ஆசிரமவாசிக", "மௌசல", "மகாபிரஸ்தானிக", "சுவர்க்காரோகண"],
    "ramayana": ["பால", "அயோத்தியா", "ஆரண்ய", "கிஷ்கிந்தா", "சுந்தர", "யுத்த", "உத்தர"],
}
_ONES = ["", "ஒன்று", "இரண்டு", "மூன்று", "நான்கு", "ஐந்து", "ஆறு", "ஏழு", "எட்டு", "ஒன்பது"]
_TEENS = ["பத்து", "பதினொன்று", "பன்னிரண்டு", "பதின்மூன்று", "பதினான்கு", "பதினைந்து", "பதினாறு", "பதினேழு",
          "பதினெட்டு", "பத்தொன்பது"]
_TENS = {2: ("இருபது", "இருபத்தி"), 3: ("முப்பது", "முப்பத்தி"), 4: ("நாற்பது", "நாற்பத்தி"), 5: ("ஐம்பது", "ஐம்பத்தி"),
         6: ("அறுபது", "அறுபத்தி"), 7: ("எழுபது", "எழுபத்தி"), 8: ("எண்பது", "எண்பத்தி"), 9: ("தொண்ணூறு", "தொண்ணூற்றி")}
_HUNDREDS = {1: ("நூறு", "நூற்றி"), 2: ("இருநூறு", "இருநூற்றி"), 3: ("முந்நூறு", "முந்நூற்றி")}


def tamil_number(n: int) -> str:
    """1-399 in Tamil words (the narrator says the chapter; the lines are Tamil script only)."""
    h, rest = divmod(n, 100)
    words = []
    if h:
        whole, joined = _HUNDREDS[h]
        if not rest:
            return whole
        words.append(joined)
    if rest >= 20:
        t, o = divmod(rest, 10)
        words.append(_TENS[t][0] if not o else f"{_TENS[t][1]} {_ONES[o]}")
    elif rest >= 10:
        words.append(_TEENS[rest - 10])
    elif rest:
        words.append(_ONES[rest])
    return " ".join(words)


def citation(entry: tuple) -> tuple[str, str]:
    """(spoken Tamil, written English) for where the story is told."""
    _, epic, book, first, last, *_ = entry
    rows = E.chapters(epic, book, first, last)
    book_name = rows[0]["book_name"] if rows else f"Book {book}"
    ta_book = BOOKS_TA[epic][book - 1] + (" பர்வம்" if epic == "mahabharata" else " காண்டம்")
    unit_ta, unit_en = ("அத்தியாயம்", "Section") if epic == "mahabharata" else ("சர்க்கம்", "Section")
    span = f"{first}" if first == last else f"{first}-{last}"
    ta_book = ta_book[:-2] + "த்தில்"      # பர்வம் -> பர்வத்தில், காண்டம் -> காண்டத்தில்
    where = (f"{unit_ta} {tamil_number(first)}" if first == last else
             f"{unit_ta} {tamil_number(first)} முதல் {tamil_number(last)} வரை")
    spoken = f"இந்தக் கதை {EPIC_TA[epic][:-2]}த்தில், {ta_book}, {where} சொல்லப்படுகிறது."
    translator = "K. M. Ganguli's translation" if epic == "mahabharata" else "M. N. Dutt's translation"
    written = f"{'Mahabharata of Vyasa' if epic == 'mahabharata' else 'Ramayana of Valmiki'}, {book_name}, {unit_en} {span} ({translator})"
    return spoken, written


def source_text(entry: tuple) -> str:
    _, epic, book, first, last, *_ = entry
    parts = [f"=== {c['id']} {c['book_name']} {c['title']}\n{c['text']}" for c in E.chapters(epic, book, first, last)]
    return "\n\n".join(parts)[:MAX_SOURCE_CHARS]


def next_story(told: list[str]) -> tuple:
    """The epic told less often goes next (Mahabharata and Ramayana in turn); within it the first
    story not told yet, or when all are told, the one told longest ago."""
    told_epics = [e[1] for e in STORIES if e[0] in told]
    epic = "ramayana" if told_epics.count("mahabharata") > told_epics.count("ramayana") else "mahabharata"
    mine = [e for e in STORIES if e[1] == epic]
    fresh = [e for e in mine if e[0] not in told]
    if fresh:
        return fresh[0]
    return min(mine, key=lambda e: max(i for i, t in enumerate(told) if t == e[0]))


def _words() -> str:
    return "; ".join(f"{k} ({v[0]})" for k, v in CANON.items())


HOOK, BRIDGE = 180, 150      # letters: scenes 1 and 2 together; scene 3 (the first film: 209 and 198, 58 seconds, and 58% of its viewers were gone)
LETTERS = (3600, 4400)      # spoken in one film: about 6.5 to 8 minutes at make.EPIC_PACE


def offer_errors(offers: list[dict], scenes: int, pictures: int) -> list[str]:
    errors = []
    if not 3 <= len(offers) <= 5:
        errors.append("give five offers")
    for i, o in enumerate(offers, 1):
        title, words = o.get("title", ""), f"{o.get('line1', '')} {o.get('line2', '')}"
        if not 15 <= len(title) <= TITLE_MAX or re.search(r"[A-Za-z|#]", title):
            errors.append(f"offer {i}: the title must be 15-{TITLE_MAX} letters of Tamil, without the epic's name after a bar")
        if any(not o.get(k, "").strip() or len(o[k]) > EPIC_CHARS or re.search(r"[A-Za-z0-9]", o[k]) for k in ("line1", "line2")) or not 2 <= len(words.split()) <= 4:
            errors.append(f"offer {i}: line1 and line2 are two to four Tamil words in all, each line at most {EPIC_CHARS} letters")
        if same_thought(title, words):
            errors.append(f"offer {i}: the title repeats the words on the thumbnail; it must say something new")
        if not 1 <= o.get("answered_in_scene", 0) <= scenes:
            errors.append(f"offer {i}: no scene keeps its promise")
        if not 1 <= o.get("picture", 0) <= pictures:
            errors.append(f"offer {i}: picture must be the number of one of the thumb_pictures")
    return errors


def new_offers(script: dict, ask) -> list[dict]:
    """Five better offers after the strict viewer refused the first ones (script["offer_faults"])."""
    start = SYSTEM.index("offers: FIVE different ways")
    rules = SYSTEM[start:SYSTEM.index("title_ta: the name of the episode", start)].format(n=EPIC_CHARS, title_max=TITLE_MAX)
    schema = {"type": "object", "properties": {"offers": SCHEMA["properties"]["offers"]}, "required": ["offers"], "additionalProperties": False}
    told = "\n".join(f"{i}. " + " ".join(l["text"] for l in s["lines"]) for i, s in enumerate(script["scenes"], 1))
    photos = script.get("thumb_pictures") or []
    user = ("The finished film, scene by scene:\n" + told + "\n\nthumb_pictures:\n" + "\n".join(f"{i}. {t['picture']}" for i, t in enumerate(photos, 1))
            + "\n\nA strict viewer refused the earlier offers for this:\n- " + "\n- ".join(script.get("offer_faults") or ["too weak"]))
    wrong: list[str] = []
    for _ in range(3):
        offers = ask("You sell one Tamil film about the epics on YouTube, honestly.\n" + rules,
                     user + ("\n\nFix this in your last answer:\n- " + "\n- ".join(wrong) if wrong else ""), schema, [])["offers"]
        wrong = offer_errors(offers, len(script["scenes"]), len(photos))
        if not wrong:
            return [{**o, "youtube_title": youtube_title(o["title"], script["epic"])} for o in offers]
    raise RuntimeError("no better offers: " + "; ".join(wrong)[:200])


def validate(data: dict, settings: dict, entry: tuple) -> list[str]:
    c = settings["content"]
    smin, smax = c.get("epics_scenes", [26, 30])
    errors, scenes, source = [], data.get("scenes", []), source_text(entry)
    if not smin <= len(scenes) <= smax + 2:
        errors.append(f"need {smin}-{smax} scenes, got {len(scenes)}")
    if scenes and sum(len(sc.get("lines", [])) for sc in scenes) < 2.8 * len(scenes):
        errors.append("too short: give every scene 3-5 lines")
    letters = sum(len(l.get("text", "")) for sc in scenes for l in sc.get("lines", []))
    if scenes and not LETTERS[0] <= letters <= LETTERS[1]:      # the first film: 4,010 letters, 8.2 minutes, 7.2 at the pace since then
        errors.append(f"{letters} letters are spoken in all; {LETTERS[0]} to {LETTERS[1]} are wanted: "
                      + ("add real turns of the story from the chapters, no padding" if letters < LETTERS[0] else "cut what is said twice"))
    ids = {t.get("id") for t in data.get("cast", [])}
    for t in data.get("cast", []):
        if t.get("canon") == "other" and (not t.get("name", "").strip() or len(t.get("look", "")) < 20):
            errors.append(f"cast {t.get('id')}: give a name and a look of permanent features")
        if t.get("canon") == "other" and S._PROP.search(t.get("look", "")):
            errors.append(f"cast {t.get('id')}: the look must hold only permanent features (no objects in hand, mood or pose)")
        if t.get("canon") == "other" and t.get("book_look", "").strip() and not in_book(t["book_look"], source):
            errors.append(f"cast {t.get('id')}: book_look is not word for word in the chapters")
    for i, t in enumerate(data.get("thumb_pictures", []), 1):
        if not in_book(t.get("book_moment", ""), source):
            errors.append(f"thumb_picture {i}: book_moment is not word for word in the chapters")
    places = {p.get("id") for p in data.get("places", [])}
    for a, b in zip(scenes, scenes[1:]):
        if a.get("place") == b.get("place") and TIMES.index(b.get("time", "day")) != TIMES.index(a.get("time", "day")) and not b.get("lines"):
            errors.append("the time of day changes without a word")
    if len(scenes) > 6 and sum(a.get("place") == b.get("place") for a, b in zip(scenes, scenes[1:])) < len(scenes) * .4:
        errors.append("the place changes too often: 2-5 neighbouring scenes belong to one place")
    pictures = len(scenes) + sum(len(sc.get("shots", [])) for sc in scenes)
    if scenes and pictures < 46:       # the first film has 56; one per scene is a slide show (a draft of 26 Dec 2026 had 28)
        errors.append(f"only {pictures} pictures in the film: give most scenes one or two shots, 48 to 60 pictures in all")
    if len(data.get("thumb_pictures", [])) < 2:
        errors.append("give three thumb_pictures")
    for i, sc in enumerate(scenes, 1):
        if sc.get("place") not in places:
            errors.append(f"scene {i}: place {sc.get('place')!r} is not in places")
        for shot in sc.get("shots", []):
            if shot.get("place") not in places:
                errors.append(f"scene {i}: the shot's place {shot.get('place')!r} is not in places")
            if not 2 <= shot.get("line", 0) <= len(sc.get("lines", [])):
                errors.append(f"scene {i}: a shot begins at line 2 or later, and not after the last line")
            if S._WRITING.search(shot.get("picture", "")) or len(shot.get("picture", "")) < 30:
                errors.append(f"scene {i}: a shot needs a full picture description without any writing in it")
        if S._WRITING.search(sc.get("picture", "")):
            errors.append(f"scene {i}: a picture must not show writing, letters or a title")
        if len(sc.get("picture", "")) < 30:
            errors.append(f"scene {i}: the picture description is too short")
        if not sc.get("lines"):
            errors.append(f"scene {i} has no lines")
        for who in sc.get("characters", []):
            if who not in ids:
                errors.append(f"scene {i}: {who} is not in the cast")
        for line in sc.get("lines", []):
            text = line.get("text", "").strip()
            if not S._TAMIL.match(text):
                errors.append(f"scene {i}: only Tamil script is allowed in a line: {text}")
            if len(text) > c["max_line_chars"] + 10:
                errors.append(f"scene {i}: a line is {len(text)} characters (max {c['max_line_chars']})")
            if line.get("speaker") != "narrator" and line.get("speaker") not in ids:
                errors.append(f"scene {i}: speaker {line.get('speaker')} is not in the cast")
    spoke = [any(l.get("speaker") != "narrator" for l in sc.get("lines", [])) for sc in scenes]
    if scenes and not any(spoke[:2]):
        errors.append("a person of the story must speak in scene 1 or 2")
    alone = 0
    for i, yes in enumerate(spoke[:-2], 1):
        alone = 0 if yes else alone + 1
        if alone == 4:
            errors.append(f"scenes {i - 3} to {i}: only the narrator speaks; let the people speak themselves")
    if data.get("hero") not in ids or not any(data.get("hero") in sc.get("characters", []) for sc in scenes):
        errors.append("hero must be a cast id that is seen in at least one picture")
    spoken, _ = citation(entry)
    said = S._plain(" ".join(l.get("text", "") for sc in scenes[-4:] for l in sc.get("lines", [])))
    if S._plain(spoken)[:-2] not in said:
        errors.append(f'the narrator must say, word for word, near the end: "{spoken}"')
    opening = " ".join(l.get("text", "") for l in (scenes[0].get("lines", []) if scenes else []))
    if not all(w in opening for w in (("வியாச", "மகாபாரத") if entry[1] == "mahabharata" else ("வால்மீகி", "ராமாயண"))):
        errors.append(f"scene 1 must say in one line that the story is from {EPIC_TA[entry[1]]} (author and epic)")
    if data.get("thumb_theme") not in THEMES:
        errors.append(f"thumb_theme must be one of {', '.join(THEMES)}")
    errors += offer_errors(data.get("offers", []), len(scenes), len(data.get("thumb_pictures", [])))
    errors += pace_errors(data) + hook_errors(scenes)
    return errors


FIRST_BLOW, PROMISE = 0.30, 0.60      # of the film; a little more than the writer is told, so that a good script does not fall for one line
_FALSE_END = re.compile(r"கதை.{0,20}முடி(ந்த|வு)")


def hook_errors(scenes: list[dict]) -> list[str]:
    """The first minute, where the first film lost 58% of its viewers (YouTube's retention graph, 30 Dec 2026)."""
    if len(scenes) < 3:
        return []
    errors, size = [], [sum(len(l.get("text", "")) for l in sc.get("lines", [])) for sc in scenes[:3]]
    if size[0] + size[1] > HOOK:
        errors.append(f"scenes 1 and 2 have {size[0] + size[1]} letters together; at most {HOOK} are wanted: say the hook shorter")
    if size[2] > BRIDGE:
        errors.append(f"scene 3 has {size[2]} letters; at most {BRIDGE} are wanted: go to the trouble at once")
    if not any(l.get("speaker") != "narrator" and l.get("text", "").strip() for l in scenes[0].get("lines", [])[:2]):
        errors.append("the first or second line of scene 1 must be spoken by a person of the story")
    if (seen := 2 + sum(len(sc.get("shots", [])) for sc in scenes[:2])) < 4:
        errors.append(f"scenes 1 and 2 have {seen} pictures; give them at least four together (shots)")
    return errors


def pace_errors(data: dict) -> list[str]:
    """Where the film would lose its viewers: the numbers of the first film's first day (27 Dec 2026)."""
    errors, scenes = [], data.get("scenes", [])
    size = [sum(len(l.get("text", "")) for l in sc.get("lines", [])) for sc in scenes]
    if not sum(size):
        return ["no lines"]
    for key, most, what in (("first_blow_scene", FIRST_BLOW, "the first great blow"), ("promise_scene", PROMISE, "what the title promises")):
        n = data.get(key, 0)
        if not 1 <= n <= len(scenes):
            errors.append(f"{key} must be the number of a scene")
        elif n <= 2:
            errors.append(f"{key}: the hook does not count; name the scene where the story itself reaches it")
        elif (at := sum(size[:n - 1]) / sum(size)) > most:
            errors.append(f"{what} begins in scene {n}, after {at:.0%} of the film; {most - .05:.0%} is wanted: shorten the scenes before it")
    n = data.get("ask_scene", 0)
    if not 4 <= n <= len(scenes) - 4 or not any(l.get("speaker") == "narrator" and l.get("text", "").strip().endswith("?") for l in scenes[n - 1].get("lines", [])):
        errors.append("ask_scene must be a scene of the middle where the narrator asks the viewer one short question that ends with ?")
    for i, sc in enumerate(scenes[:-3], 1):
        errors += [f"scene {i}: this sounds like the end of the film, cut it: {l['text']}" for l in sc.get("lines", []) if _FALSE_END.search(l.get("text", ""))]
    return errors


def youtube_title(title: str, epic: str) -> str:
    """The title people see: the question first, then the words people type to search (the epic's Tamil name is on the thumbnail)."""
    return f"{title.strip()} | {EPIC_EN[epic]}"


def to_story(data: dict, entry: tuple) -> dict:
    """The shape stories/make.py and stories/publish.py read."""
    spoken, written = citation(entry)
    tale_cast = []
    for t in data["cast"]:
        if t["canon"] in CANON:
            name, kind, look, voice = CANON[t["canon"]]
            tale_cast.append({"id": t["id"], "kind": kind, "name": t.get("name") or name, "look": look, "voice": voice,
                              "canon": t["canon"]})
        else:
            tale_cast.append({"id": t["id"], "kind": t["kind"], "name": t["name"], "look": t["look"]})
    story = dict(data)
    story.update({
        "series": "epics", "epic": entry[1], "story_id": entry[0], "topic": entry[5],
        "tale_cast": tale_cast, "person_look": "", "person_kind": "none",
        "source_line_ta": spoken, "source_name_ta": EPIC_TA[entry[1]], "author_line_ta": AUTHOR_TA[entry[1]], "source_meaning_ta": written,
        "source_ref": f"{entry[1]} {entry[2]}.{entry[3]}-{entry[4]}", "action_ta": "",
        "style": EPIC_STYLE, "style_scenery": EPIC_SCENERY, "narrator_voice": "epic_narrator",
        "series_name_ta": SERIES_NAMES.get(data["series_name"], SERIES_NAMES["untold"]),
    })
    story["thumb_pictures"] = [{**t, "name": f"thumb_{'abcd'[k]}"} for k, t in enumerate(data.get("thumb_pictures", [])[:4])]
    story["offers"] = [{**o, "youtube_title": youtube_title(o["title"], entry[1])} for o in data["offers"]]
    story["youtube_title"] = story["offers"][0]["youtube_title"]      # the thumbnail's judge may choose another one
    story.pop("cast", None)
    return story


DRAFTS = 5          # drafts the reviewer reads
FORM_FAULTS = 6     # drafts sent back before that for their form (too few pictures, a missing place)
_CHILLU = {"\u0d7a": "\u0ba3\u0bcd", "\u0d7b": "\u0ba9\u0bcd", "\u0d7c": "\u0bb0\u0bcd", "\u0d7d": "\u0bb2\u0bcd", "\u0d7e": "\u0bb3\u0bcd"}


def tamil_letters(text: str) -> str:
    """A word the writer slips into Malayalam letters is the same word in Tamil ones: two drafts of 27 Dec 2026 were thrown away
    for one "he". What Tamil has no letter for stays, and validate() refuses it."""
    text = "".join(_CHILLU.get(ch, ch) for ch in text)
    return "".join(t if "\u0d00" <= ch <= "\u0d7f" and S._TAMIL.match(t := chr(ord(ch) - 0x180)) and unicodedata.name(t, "") else ch
                   for ch in text)


def _tidy(data: dict, source: str) -> None:
    """Mends what needs no new draft."""
    for t in data.get("cast", []):        # words that do not stand in the chapters are no description from the book; the reviewer sees the gap
        if t.get("book_look", "").strip() and not in_book(t["book_look"], source):
            t["book_look"] = ""
    for scene in data.get("scenes", []):
        for line in scene.get("lines", []):
            text = re.sub(r"\s*[:\u2013\u2014]\s*", ", ", tamil_letters(line.get("text", "")))      # a colon or a quote mark is no foreign word
            line["text"] = re.sub(r"[\"'()\u2018\u2019\u201c\u201d]", "", text).strip(" ,")
    ideas = data.get("thumb_pictures", [])
    true = [i for i, t in enumerate(ideas, 1) if in_book(t.get("book_moment", ""), source)]
    if 2 <= len(true) < len(ideas):      # two true pictures are enough: on 29 Dec 2026 a whole draft was lost for the third one's quote
        data["thumb_pictures"] = [ideas[i - 1] for i in true]
        for o in data.get("offers", []):      # 0: its picture is gone, so this offer goes too
            o["picture"] = true.index(o["picture"]) + 1 if o.get("picture") in true else 0
    offers, pictures = data.get("offers", []), len(data.get("thumb_pictures", []))
    good = [o for o in offers if not any(e.startswith("offer ") for e in offer_errors([o], len(data.get("scenes", [])), pictures))]
    if len(good) >= 3:        # three good offers of five are enough to choose from
        data["offers"] = good


class NotGoodEnough(RuntimeError):
    """Every draft of this story was refused."""


def write(settings: dict, told: list[str], keep: Path | None = None) -> dict:
    """keep: a file for the last refused draft and its faults, so that the next day's run mends it and does not begin again."""
    from stories.writer import ask

    entry = next_story(told)
    epic = entry[1]
    spoken, written = citation(entry)
    smin, smax = settings["content"].get("epics_scenes", [26, 30])
    fame = ("Every Tamil family knows this story by name, so never call it unknown, untold or secret, and use series_name \"great\". Their "
            "reason to watch: the feeling, the choice each person makes, and the details in these chapters that TV and films leave out or "
            "change. Never add a famous scene or line that is not in these chapters."
            if entry[0] in FAMOUS_IDS else "Few viewers know this story.")
    names = {"fame": fame, "epic_ta": EPIC_TA[epic], "epic_en": EPIC_EN[epic],
             "epic_en_full": "Vyasa's Mahabharata" if epic == "mahabharata" else "Valmiki's Ramayana",
             "shape": SHAPES[len(told) % len(SHAPES)],
             "next_about": next_story([*told, entry[0]])[5],
             "translation": written.split("(")[-1].rstrip(")"), "citation_spoken": spoken}
    system = SYSTEM.format(about=entry[5], smin=smin, smax=smax, maxc=settings["content"]["max_line_chars"],
                           canon=_words(), n=EPIC_CHARS, title_max=TITLE_MAX, hook=HOOK - 20, bridge=BRIDGE - 10, lmin=LETTERS[0], lmax=LETTERS[1],
                           themes="; ".join(f"{k}: {t['for']}" for k, t in THEMES.items()), **names)
    text = source_text(entry)
    if entry[6].lower() not in text.lower():
        raise RuntimeError(f"the chapters for {entry[0]} ({written}) do not mention {entry[6]!r}: check STORIES")
    log.info("  %s, from %s (%d letters of source)", entry[0], written, len(text))
    user, feedback = "Write the episode from these chapters.\n\n" + text, ""
    past: list[str] = []      # what earlier drafts were refused for

    def faults(data: dict, problems: list[str]) -> str:
        """Mend, do not rewrite: on 31 Dec 2026 nine drafts were refused, the last ones each for one new fault."""
        before = [p for p in past if p not in problems][-12:]
        return ("\n\nYour previous answer had these problems; fix all of them:\n- " + "\n- ".join(problems)
                + ("\nEarlier drafts were refused for these; none of them may come back:\n- " + "\n- ".join(before) if before else "")
                + "\nMEND the previous answer, do not write a new one: change only the lines, pictures and fields that these problems name, and what must "
                "change with them (scene numbers, a count of letters or scenes). Copy everything else word for word."
                + "\nPrevious answer:\n" + json.dumps(data, ensure_ascii=False))

    if keep and keep.exists() and (old := json.loads(keep.read_text(encoding="utf-8"))).get("story_id") == entry[0]:
        past = old.get("past", [])
        feedback = faults(old["data"], old["problems"])
        past += old["problems"]
        log.info("  going on from the last refused draft")
    reviews = form = 0
    while reviews < DRAFTS and form < FORM_FAULTS:
        log.info("  writing the story, draft %d", reviews + form + 1)
        data = ask(settings, system, user + feedback, SCHEMA, good=True)
        _tidy(data, text)
        problems = validate(data, settings, entry)
        if not problems:
            review = ask(settings, REVIEW.format(**names),
                         "SOURCE CHAPTERS:\n" + text + "\n\nSCRIPT:\n" + json.dumps(data, ensure_ascii=False, indent=1),
                         S.REVIEW_SCHEMA, good=True)
            if review.get("ok"):
                return to_story(data, entry)
            reviews += 1
            problems = review.get("issues") or ["the reviewer rejected the script"]
            log.warning("  review rejected the draft: %s", "; ".join(problems)[:400])
        else:
            form += 1
            log.warning("  draft rejected: %s", "; ".join(problems)[:400])
        feedback = faults(data, problems)
        if keep:
            keep.write_text(json.dumps({"story_id": entry[0], "problems": problems, "past": past[-12:], "data": data}, ensure_ascii=False), encoding="utf-8")
        past += [p for p in problems if p not in past]
    raise NotGoodEnough(f"No epic story passed the checks and review after {reviews + form} drafts")


def check_stories() -> list[str]:
    """Every story's chapters exist and mention its key word (run by the tests)."""
    bad = []
    for entry in STORIES:
        text = source_text(entry)
        if not text or not re.search(re.escape(entry[6]), text, re.I):
            bad.append(f"{entry[0]}: {entry[1]} {entry[2]}.{entry[3]}-{entry[4]} has no {entry[6]!r}")
    return bad


GUIDE = ROOT / ".claude" / "skills" / "epics-series" / "characters.md"


def characters_page() -> str:
    """The guide's page of the fixed people, written from CANON and LOOK_BOOK so that it never differs from the code."""
    rows = ["# The fixed people and the verses behind their looks", "",
            "Generated by `python -m stories.epics` from `CANON` and `LOOK_BOOK` in `stories/epics.py`: change them there, never here.",
            "Every quote is checked against its chapter by a test. New people: the writer copies the book's words into `book_look` first.", ""]
    for key, (name, _, look, voice) in CANON.items():
        rows += [f"## {key}: {name}", f"Look: {look}.", f"Voice: `{voice}`"]
        rows += [f"- {ref}: \"{words}\"" for ref, words in LOOK_BOOK.get(key, [])] or [
            "- **No verse collected yet: search the books before painting this person** (`python -m stories.epic_sources find`)."]
        rows.append("")
    return "\n".join(rows)


if __name__ == "__main__":
    GUIDE.write_text(characters_page(), encoding="utf-8", newline="\n")
