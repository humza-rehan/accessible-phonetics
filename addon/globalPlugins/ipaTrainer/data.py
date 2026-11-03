# -*- coding: utf-8 -*-
# Curriculum data for the Accessible Phonetics trainer.
# All transcriptions are Received Pronunciation, restricted to the project's
# 44-phoneme inventory plus the two weak vowels (plain i in happy, plain u in
# thank you). Syllabic consonants without a schwa are avoided or given
# schwa-ful variants.

# ---------------------------------------------------------------------------
# Level 1/2: every key on the Modern layout.
# (symbol, spoken name, key description, example words)
# Grouped so the guided tour comes in short sittings.
# ---------------------------------------------------------------------------

GROUPS = [
	("Familiar consonants", [
		("p", "p", "the P key, unchanged", "pat, spin, happy"),
		("b", "b", "the B key, unchanged", "bat, cabin, web"),
		("t", "t", "the T key, unchanged", "top, star, cat"),
		("d", "d", "the D key, unchanged", "dog, ladder, bed"),
		("k", "k", "the K key, unchanged", "cat, sky, back"),
		("g", "g", "the G key, unchanged", "go, beggar, dog"),
		("m", "m", "the M key, unchanged", "man, summer, ham"),
		("n", "n", "the N key, unchanged", "no, dinner, run"),
		("f", "f", "the F key, unchanged", "fan, offer, leaf"),
		("v", "v", "the V key, unchanged", "van, oven, love"),
		("s", "s", "the S key, unchanged", "sun, kiss, bus"),
		("z", "z", "the Z key, unchanged", "zoo, rose, buzz"),
		("h", "h", "the H key, unchanged", "hat, behind"),
		("l", "l", "the L key, unchanged", "leg, yellow, fall"),
		("r", "r", "the R key, unchanged", "red, sorry, carry"),
		("w", "w", "the W key, unchanged", "wet, away, queen"),
	]),
	("The two tricky letters", [
		("j", "y, the yes sound", "the Y key. In phonetics the yes sound is written with the letter j", "yes, yellow, beyond"),
		("dʒ", "j, the jam sound", "the J key. It types two characters at once, d and ezh", "jam, bridge, graduate"),
	]),
	("Plain vowels", [
		("æ", "ash", "the A key", "cat, trap, bad"),
		("e", "e", "the E key", "bed, said, many"),
		("ɪ", "short i", "the I key", "sit, him, myth"),
		("ɒ", "short o", "the O key", "hot, watch, want"),
		("ʌ", "short u", "the U key", "cup, love, blood"),
	]),
	("The Shift layer", [
		("ɑː", "long ah", "Shift and A", "father, car, palm"),
		("iː", "long e", "Shift and E", "see, machine, feet"),
		("aɪ", "eye sound", "Shift and I", "my, time, try"),
		("əʊ", "oh sound", "Shift and O", "go, boat, show"),
		("uː", "long oo", "Shift and U", "flew, moon, blue"),
		("ɔː", "long aw", "Shift and Q", "thought, law, more"),
		("ə", "schwa", "Shift and X", "about, sofa, doctor"),
		("ʊ", "short oo", "Shift and G", "good, foot, full"),
		("ɜː", "long er", "Shift and R", "bird, learn, word"),
		("eɪ", "ay sound", "Shift and D", "say, rain, play"),
		("ɔɪ", "oy sound", "Shift and B", "boy, coin, enjoy"),
		("aʊ", "ow sound", "Shift and C", "now, house, cow"),
		("ɪə", "ear sound", "Shift and H", "here, near, serious"),
		("eə", "air sound", "Shift and W", "hair, care, where"),
		("ʊə", "oor sound", "Shift and T", "tour, pure, cure"),
	]),
	("The Alt Gr layer", [
		("ŋ", "eng", "Alt Gr and N. Alt Gr is the Alt key on the right side of the space bar", "ring, singer, think"),
		("θ", "theta", "Alt Gr and T", "thin, bath, nothing"),
		("ð", "eth", "Alt Gr and D", "this, father, breathe"),
		("ʃ", "esh", "Alt Gr and S", "ship, nation, wish"),
		("ʒ", "ezh", "Alt Gr and Z", "pleasure, vision, garage"),
		("tʃ", "ch sound", "Alt Gr and C. It types two characters at once, t and esh", "chair, watch, nature"),
		("ˈ", "primary stress", "Alt Gr and P. Type it just before the stressed syllable", "before the loudest syllable"),
		("ˌ", "secondary stress", "Alt Gr and L", "before a lightly stressed syllable"),
	]),
	("The weak vowels", [
		("i", "happy vowel", "Alt Gr and I. It is a plain i with no length mark, short and unstressed", "happy, lazy, library"),
		("u", "thank you vowel", "Alt Gr and U. It is a plain u with no length mark, short and unstressed", "thank you, influence, annual"),
	]),
]

ALL_KEYS = [item for _, items in GROUPS for item in items]

# General American symbols: known to Explore mode (and the playback tables),
# but not part of the RP level curriculum.
GA_KEYS = [
	("ɛ", "epsilon", "Alt Gr and E", "the American dress vowel: bed, said"),
	("oʊ", "oh sound", "Alt Gr and O", "the American goat vowel: go, boat"),
	("ɝ", "stressed schwar", "Alt Gr and R", "the American bird vowel: bird, hurt"),
	("ɚ", "schwar", "Alt Gr and X", "the American butter vowel: butter, teacher"),
	("ɾ", "flap", "Alt Gr and F", "the American flap: writer, water"),
	("ʔ", "glottal stop", "Alt Gr and G", "kitten, uh-oh"),
	("ʍ", "voiceless w", "Alt Gr and W", "which, whine, for speakers who keep it distinct"),
	("̩", "syllabic", "Alt Gr and M, typed after the consonant", "button, bottle"),
]

# ---------------------------------------------------------------------------
# Production levels: type the transcription of an English word.
# (english prompt, accepted transcriptions - first one is the model answer)
# ---------------------------------------------------------------------------

WORDS_SMALL = [
	("ship", ["ʃɪp"]),
	("cat", ["kæt"]),
	("bed", ["bed"]),
	("dog", ["dɒg"]),
	("cup", ["kʌp"]),
	("see", ["siː"]),
	("day", ["deɪ"]),
	("my", ["maɪ"]),
	("boy", ["bɔɪ"]),
	("now", ["naʊ"]),
	("go", ["gəʊ"]),
	("thin", ["θɪn"]),
	("this", ["ðɪs"]),
	("sing", ["sɪŋ"]),
	("book", ["bʊk"]),
	("food", ["fuːd"]),
]

# Minimal pairs: the discrimination skill exams test.
WORDS_PAIRS = [
	("ship", ["ʃɪp"]), ("sheep", ["ʃiːp"]),
	("sit", ["sɪt"]), ("seat", ["siːt"]),
	("cot", ["kɒt"]), ("caught", ["kɔːt"]),
	("full", ["fʊl"]), ("fool", ["fuːl"]),
	("cat", ["kæt"]), ("cut", ["kʌt"]),
	("hat", ["hæt"]), ("heart", ["hɑːt"]),
	("chair", ["tʃeə"]), ("cheer", ["tʃɪə"]),
	("bird", ["bɜːd"]), ("bored", ["bɔːd"]),
]

# Multi-syllable words: primary stress mark REQUIRED; where a secondary
# stress exists, the variant without it is also accepted.
WORDS_BIG = [
	("about", ["əˈbaʊt"]),
	("butter", ["ˈbʌtə"]),
	("teacher", ["ˈtiːtʃə"]),
	("machine", ["məˈʃiːn"]),
	("banana", ["bəˈnɑːnə"]),
	("computer", ["kəmˈpjuːtə"]),
	("tomorrow", ["təˈmɒrəʊ"]),
	("important", ["ɪmˈpɔːtənt"]),
	("language", ["ˈlæŋgwɪdʒ"]),
	("understand", ["ˌʌndəˈstænd", "ʌndəˈstænd"]),
	("photograph", ["ˈfəʊtəgrɑːf"]),
	("together", ["təˈgeðə"]),
]

# The weak vowels: plain i and u are the model answers, the older books' short
# vowels are accepted too, and the long vowels are not. Library may also lose
# its schwa. A one-syllable word needs no stress mark, so thank may go without.
# No "very" here: IBM TTS's British SPR input turns e before r into the vowel of
# hair (/ˈmeri/ plays as "Mary"), and a played answer must not teach that.
WORDS_WEAK = [
	("happy", ["ˈhæpi", "ˈhæpɪ"]),
	("lazy", ["ˈleɪzi", "ˈleɪzɪ"]),
	("library", ["ˈlaɪbrəri", "ˈlaɪbrərɪ", "ˈlaɪbri", "ˈlaɪbrɪ"]),
	("money", ["ˈmʌni", "ˈmʌnɪ"]),
	("city", ["ˈsɪti", "ˈsɪtɪ"]),
	("busy", ["ˈbɪzi", "ˈbɪzɪ"]),
	("thank you",["θæŋk ju", "ˈθæŋk ju", "θæŋk jʊ", "ˈθæŋk jʊ"]),
	("influence", ["ˈɪnfluəns", "ˈɪnflʊəns"]),
	("annual", ["ˈænjuəl", "ˈænjʊəl"]),
]

# ---------------------------------------------------------------------------
# Sentence and paragraph levels: checked word by word; every word has a list
# of accepted forms (weak forms first - they are the model answers).
# ---------------------------------------------------------------------------

SENTENCES = [
	("this is a test",
		[["ðɪs"], ["ɪz"], ["ə"], ["test"]]),
	("the cat sat on the mat",
		[["ðə"], ["kæt"], ["sæt"], ["ɒn"], ["ðə"], ["mæt"]]),
	("she can see the sheep",
		[["ʃiː", "ʃi"], ["kən", "kæn"], ["siː"], ["ðə"], ["ʃiːp"]]),
	("i want a cup of tea",
		[["aɪ"], ["wɒnt"], ["ə"], ["kʌp"], ["əv", "ɒv"], ["tiː"]]),
	("the lazy cat is happy",
		[["ðə"], ["ˈleɪzi", "ˈleɪzɪ"], ["kæt"], ["ɪz"], ["ˈhæpi", "ˈhæpɪ"]]),
	("thank you for the money",
		[["θæŋk", "ˈθæŋk"], ["ju", "jʊ"], ["fə", "fɔː"], ["ðə"], ["ˈmʌni", "ˈmʌnɪ"]]),
]

PARAGRAPHS = [
	("the sun is hot. the boy can swim. he swims in the sea",
		[["ðə"], ["sʌn"], ["ɪz"], ["hɒt"],
		 ["ðə"], ["bɔɪ"], ["kən", "kæn"], ["swɪm"],
		 ["hiː", "hi"], ["swɪmz"], ["ɪn"], ["ðə"], ["siː"]]),
	("my father has a car. the car is red. we go to town in it",
		[["maɪ"], ["ˈfɑːðə"], ["hæz", "həz"], ["ə"], ["kɑː"],
		 ["ðə"], ["kɑː"], ["ɪz"], ["red"],
		 ["wiː", "wi"], ["gəʊ"], ["tə", "tuː", "tu"], ["taʊn"], ["ɪn"], ["ɪt"]]),
]

# ---------------------------------------------------------------------------
# Recognition levels: hear the transcription played fluently, type the word.
# (ipa to play, accepted English answers)
# ---------------------------------------------------------------------------

RECOG_SMALL = [
	("ʃɪp", ["ship"]),
	("kæt", ["cat"]),
	("deɪ", ["day"]),
	("bɔɪ", ["boy"]),
	("siː", ["see", "sea"]),
	("θɪn", ["thin"]),
	("sɪŋ", ["sing"]),
	("bʊk", ["book"]),
	("fuːd", ["food"]),
	("gəʊ", ["go"]),
	("ˈhæpi", ["happy"]),
	("ˈleɪzi", ["lazy"]),
	("ˈlaɪbrəri", ["library"]),
	("ˈmʌni", ["money"]),
	("θæŋk ju", ["thank you"]),
]

RECOG_PAIRS = [
	("ʃiːp", ["sheep"]),
	("ʃɪp", ["ship"]),
	("siːt", ["seat"]),
	("sɪt", ["sit"]),
	("kɔːt", ["caught", "court"]),
	("kɒt", ["cot"]),
	("fuːl", ["fool"]),
	("fʊl", ["full"]),
	("hɑːt", ["heart"]),
	("hæt", ["hat"]),
]

RECOG_SENTENCES = [
	("ðə kæt sæt ɒn ðə mæt", ["the cat sat on the mat"]),
	("aɪ wɒnt ə kʌp əv tiː", ["i want a cup of tea"]),
	("ʃiː kən siː ðə ʃiːp", ["she can see the sheep"]),
	("ðə ˈleɪzi kæt ɪz ˈhæpi", ["the lazy cat is happy"]),
]
