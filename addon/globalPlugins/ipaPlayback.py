# -*- coding: utf-8 -*-
# Fluent phoneme playback via IBM TTS (Eloquence / ECI) SPR annotations.
# Part of the Accessible Phonetics project.
#
# Translates RP IPA into IBM TTS's Symbolic Phonetic Representation (SPR),
# wraps it in a British-English language switch, and sends it STRAIGHT to the
# synth driver (bypassing NVDA's symbol/dictionary processing, which otherwise
# mangles the backquote codes). The driver keeps ECI in annotated mode always;
# we force its "backquote voice tags" flag on ourselves.
#
# Reading model (designed by the project owner):
#   typing            -> each phoneme announced by name (ipaKeyboard)
#   space / enter     -> the completed word is spoken fluently (ipaKeyboard
#                        calls speakIpaFluent below)
#   fluent reading ON -> up/down arrow reads the whole line fluently;
#                        ctrl+left/right reads the word fluently;
#                        plain left/right stays character-by-character.
#
# Gestures:
#   NVDA+alt+f  toggle fluent phonetic reading (lines, words, say all, selection)
#   NVDA+alt+a  toggle the playback dialect (British RP / General American)

import os
import json
import re

import globalPluginHandler
import synthDriverHandler
import speech
import controlTypes
import api
import textInfos
import ui
import wx
import config
import globalVars
from logHandler import log

# --- IPA -> SPR (British English SPR table) ----------------------------------
IPA_TO_SPR = {
	# two-character phonemes (matched first)
	"iː": "i", "ɑː": "a", "ɔː": "c", "uː": "u", "ɜː": "R",
	"eɪ": "e", "aɪ": "Y", "ɔɪ": "O", "aʊ": "W", "əʊ": "o",
	# Centering diphthongs: IBM TTS's British rules turn vowel + r into its own
	# one-syllable Ix, Ex and Ux. Sending Ix itself makes two syllables ("hee-uh").
	"ɪə": "Ir", "eə": "Er", "ʊə": "Ur",
	# Oxford's dictionaries write these three RP vowels their own way.
	"ʌɪ": "Y", "ɛː": "Er", "əː": "R",
	"tʃ": "C", "dʒ": "J",
	# consonants
	"p": "p", "b": "b", "t": "t", "d": "d", "k": "k", "g": "g",
	"m": "m", "n": "n", "ŋ": "G", "f": "f", "v": "v", "θ": "T", "ð": "D",
	"s": "s", "z": "z", "ʃ": "S", "ʒ": "Z", "h": "h",
	"l": "l", "r": "r", "j": "y", "w": "w",
	"ɡ": "g", "ɹ": "r",   # alternative IPA glyphs sometimes used in materials
	# monophthongs
	"ɪ": "I", "e": "E", "æ": "A", "ɒ": "@", "ʊ": "U", "ʌ": "H",
	"ɜ": "R", "ə": "x", "ɑ": "a", "ɔ": "c",
	# stress marks
	"ˈ": "1", "ˌ": "2",
	# General American course symbols, accepted in either dialect
	"ɛ": "E",     # GA writes DRESS as epsilon
	"oʊ": "o",    # GA GOAT
	"ɝ": "R",     # stressed r-colored NURSE
	"ɚ": "R",     # unstressed schwar (butter)
	"ɾ": "t",     # flap (writer); nearest RP rendering is t
	"ʔ": "t",     # glottal stop; nearest RP rendering is t
	"ʍ": "hw",    # voiceless w (which) = h+w
	"̩": "",  # syllabic mark: handled specially in the translators
}

# The AMERICAN English SPR table (IBM TTS manual, pages 184-186). Same symbol letters
# as British except: LOT merges into "a" (father-bother), the vowel + r spellings
# stay rhotic, and the flap "F" exists.
IPA_TO_SPR_US = dict(IPA_TO_SPR)
IPA_TO_SPR_US.update({
	"ɒ": "a",     # lot = father (no ɒ in GA)
	"ɾ": "F",     # flap is a real symbol in the US table
	"ɚ": "R",
	"ɝ": "R",
	"ər": "R",    # the same vowel, as American dictionaries often write it
	"ʔ": "?",     # glottal stop is a real symbol in the US table
})

# The bare-letter convention of American course materials: FACE as plain e.
# Applied ONLY under the GA dialect and ONLY inside tokens that contain at least
# one real IPA symbol, so ordinary English words in mixed lines are never
# reinterpreted.
GA_BARE_SPR = {"e": "e"}
GA_BARE_ESPEAK = {"e": "eI"}

# Plain i and u: the weak vowels of happy and thank you, which modern dictionaries
# write with no length mark (/ˈhæpi/, /ˈɪnfluəns/). They are not phonemes of their
# own, and they stay out of the tables above because _isTranslatable reads those.
# IBM TTS has no separate symbols: unstressed i and u are exactly what it says
# itself in "happy" and "influence".
PLAIN_VOWEL_SPR = {"i": "i", "u": "u"}
# eSpeak, as (weak, stressed). Its English has a weak i but no short u: its own
# "influence" is 'Influ:@ns, and the unstressed position does the shortening.
PLAIN_VOWEL_ESPEAK = {"i": ("i", "i:"), "u": ("u:", "u:")}

# Other plain letters, for words already judged to be transcriptions: a is the
# vowel of cat, as Oxford's dictionaries write it (/ˈhapi/, /kat/), o the vowel of
# go, x the sound of loch. They stay out of the tables too: "a", "at" or "man"
# must stay English.
PLAIN_SOUND_SPR = {"a": "A", "o": "o", "x": "k"}
PLAIN_SOUND_ESPEAK = {"a": "a", "o": "oU", "x": "x"}

# Every vowel letter a transcription can contain.
_VOWEL_LETTERS = frozenset("iuɪeæɒʊʌɜəɑɔaoɛɝɚ")

# Other ways of writing the same symbols, or the nearest one the tables can play
# for a narrower symbol. Each is IPA and nothing else, so each marks a word as IPA.
IPA_ALTERNATIVES = {
	"ʧ": "tʃ", "ʤ": "dʒ", "ʦ": "ts", "ʣ": "dz",   # ligatures
	"͡": "", "͜": "",   # tie bars, as in t͡ʃ
	"̍": "̩",   # the syllabic mark written above a letter with a descender
	"꞉": "ː",
	"ɫ": "l", "ɐ": "ʌ", "ɘ": "ə", "ᵊ": "ə", "ɨ": "ɪ", "ᵻ": "ɪ", "ᵿ": "ʊ", "ʉ": "u",
	"ɵ": "ʊ", "ɞ": "ɜ", "ɻ": "r", "ʀ": "r", "ʁ": "r", "ʋ": "v", "ɣ": "g",
}

# Lookalike letters from other alphabets, which fonts and typists use for IPA
# symbols. They are ordinary letters elsewhere, so they do not mark a word as IPA.
IPA_LOOKALIKES = {
	"ǝ": "ə", "ә": "ə", "α": "ɑ", "ε": "ɛ", "υ": "ʊ", "ı": "ɪ", "∫": "ʃ", "ӡ": "ʒ", "ȝ": "ʒ",
}

_ALTERNATIVE_SYMBOLS = str.maketrans({**IPA_ALTERNATIVES, **IPA_LOOKALIKES})
_ASCII_LENGTH = re.compile(u"(?<=[%s]):" % u"".join(_VOWEL_LETTERS))
_ASCII_STRESS = re.compile(u"['’′ʹˊ](?=\\S*[%s])" % u"".join(_VOWEL_LETTERS))
_OPTIONAL_R = re.compile(r"\(r\)?")

# IBM TTS cannot say a sound on its own without a vowel. A word with no vowel
# (/ʃ/, a line of a symbol chart) is spoken by its symbols' names instead: the
# names the keyboard and trainer use. A plain consonant letter says itself.
SYMBOL_NAMES = {
	"tʃ": "ch sound", "dʒ": "j, the jam sound", "j": "y, the yes sound",
	"ŋ": "eng", "θ": "theta", "ð": "eth", "ʃ": "esh", "ʒ": "ezh",
	"ɾ": "flap", "ʔ": "glottal stop", "ʍ": "voiceless w", "ɡ": "g", "ɹ": "r",
	"ˈ": "primary stress", "ˌ": "secondary stress", "ː": "long", "̩": "syllabic",
}

# SPR symbols that count as a vowel (where a primary-stress digit may go).
SPR_VOWELS = frozenset("iIEAa@cUuHRxeYOWoX")

# Every non-ASCII character that appears in any IPA_TO_SPR key, and every other
# way of writing an IPA symbol. A token containing one of these is treated as an
# IPA transcription when reading.
IPA_MARKER_CHARS = frozenset(
	ch for key in IPA_TO_SPR for ch in key if ord(ch) >= 128
) | frozenset(IPA_ALTERNATIVES)

# Four IPA symbols are ordinary letters somewhere else: æ in Danish, ð in
# Icelandic, θ in Greek, ŋ in Sami. On their own they only mark a word whose
# other letters could all be IPA too, which leaves out Encyclopædia and θεός.
_SHARED_MARKERS = frozenset("æðθŋ")
_TRANSCRIPTION_LETTERS = (frozenset(ch for key in IPA_TO_SPR for ch in key)
	| frozenset(PLAIN_VOWEL_SPR) | frozenset(PLAIN_SOUND_SPR))


# ---------------------------------------------------------------------------
# Playback dialect: Received Pronunciation (rp) or General American (ga).
# Persisted so a user sets it once. Toggled with NVDA+Alt+A.
# ---------------------------------------------------------------------------

_dialect = None   # lazy-loaded cache: "rp" | "ga"


def _dialectPath():
	return os.path.join(globalVars.appArgs.configPath, "accessiblePhoneticsPlayback.json")


def _loadSettings():
	try:
		with open(_dialectPath(), "r", encoding="utf-8") as f:
			data = json.load(f)
		return data if isinstance(data, dict) else {}
	except Exception:
		return {}


def _saveSettings(data):
	try:
		with open(_dialectPath(), "w", encoding="utf-8") as f:
			json.dump(data, f)
		return True
	except Exception:
		log.error("ipaPlayback: could not save playback settings", exc_info=True)
		return False


def getDialect():
	global _dialect
	if _dialect is None:
		value = _loadSettings().get("dialect")
		_dialect = value if value in ("rp", "ga") else "rp"
	return _dialect


def setDialect(value):
	global _dialect
	_dialect = value if value in ("rp", "ga") else "rp"
	data = _loadSettings()
	data["dialect"] = _dialect
	_saveSettings(data)


def _sprTable():
	return IPA_TO_SPR_US if getDialect() == "ga" else IPA_TO_SPR


def _voiceLanguageAnnotation():
	"""The `l annotation for the user's own IBM TTS voice: 65536 -> `l1.0
	(American English), 65537 -> `l1.1 (British), 0x60100 -> `l6.0.1.

	A language switch made with an annotation outlasts the utterance, and the
	driver only sends a switch of its own when IT thinks the language changed.
	So playback must hand the engine back in the user's own language - a fixed
	one would leave a British or Spanish voice speaking American English."""
	try:
		value = int(synthDriverHandler.getSynth().voice)
	except Exception:
		return u"`l1.0"
	language, dialect, variant = value >> 16, value & 0xFF, (value >> 8) & 0xFF
	if language <= 0:
		return u"`l1.0"
	if variant:
		return u"`l%d.%d.%d" % (language, dialect, variant)
	return u"`l%d.%d" % (language, dialect)


def _langWrap():
	"""(opening, closing) ECI language annotations: open in the playback
	dialect (`l1.1 British English, `l1.0 General American), close in the
	user's own voice language."""
	opening = u"`l1.0" if getDialect() == "ga" else u"`l1.1"
	return (opening, _voiceLanguageAnnotation())


SYLLABIC_MARK = "̩"

# Marks, in an SPR on its way out, where a word must be split (see _sprBrackets).
_SPR_SPLIT = "|"

# British vowels that IBM TTS changes when stressed and before r + vowel, however
# the SPR is written: /ˈmeri/ plays as "Mary", /ˈmɪrə/ as "meer-uh".
_BEFORE_R_VOWELS = frozenset("eɛɪʊ")
_R_THEN_VOWEL = re.compile(u"[ˈˌ.]*[rɹ][ˈˌ.]*[%s]" % u"".join(_VOWEL_LETTERS))


def _normalizedIpa(ipa):
	"""IPA with every other way of writing its symbols replaced by the one the
	tables use: capitals, ligatures, lookalike letters, a plain colon for length
	(ʃi:p), an apostrophe for stress (ɪn'fɔːm), and Oxford's optional r, which RP
	only says before a vowel (ˈfɑːðə(r))."""
	ipa = ipa.lower().translate(_ALTERNATIVE_SYMBOLS)
	ipa = _ASCII_LENGTH.sub("ː", ipa)
	ipa = _ASCII_STRESS.sub("ˈ", ipa)
	return _OPTIONAL_R.sub("r" if getDialect() == "ga" else "", ipa)


def _plainVowelIsWeak(ipa, index):
	"""Whether the plain i or u at ipa[index] is a weak, unstressed vowel. Not
	if it is the first vowel after a stress mark: that syllable is stressed, and
	IBM TTS spells out a word with a stress digit and a no-stress digit in one
	syllable. American books also write the vowels of see and zoo this way, so
	there it is weak only when another vowel or a later stress mark says so."""
	before = re.split(r"\s", ipa[:index])[-1]
	after = re.split(r"\s", ipa[index:])[0]
	mark = max(before.rfind("ˈ"), before.rfind("ˌ"))
	afterVowel = any(ch in _VOWEL_LETTERS for ch in before[mark + 1:])
	if getDialect() == "ga":
		return afterVowel or (mark < 0 and ("ˈ" in after or "ˌ" in after))
	return afterVowel or mark < 0


def ipa_to_spr(ipa):
	"""Translate a string of IPA symbols to an SPR string (spaces preserved),
	using the current dialect's SPR table."""
	ipa = _normalizedIpa(ipa)
	ga = getDialect() == "ga"
	table = _sprTable()
	# GA bare letters only inside genuine transcriptions (see GA_BARE_SPR).
	bare = ga and any(ch in IPA_MARKER_CHARS for ch in ipa)
	out = []
	i, n = 0, len(ipa)
	while i < n:
		one = ipa[i]
		if one == SYLLABIC_MARK:
			# Attaches to the PRECEDING consonant: n̩ = a syllable of its own.
			if out:
				last = out.pop()
				if ga and last == "n":
					out.append("N")        # real US syllabic-nasal symbol
				else:
					out.append("x" + last)  # schwa + consonant elsewhere
			i += 1; continue
		two = ipa[i:i + 2]
		if two in table:
			out.append(table[two]); i += 2; continue
		if one in PLAIN_VOWEL_SPR:
			# SPR's no-stress digit: _applyStress passes over this vowel.
			out.append(("0" if _plainVowelIsWeak(ipa, i) else "") + PLAIN_VOWEL_SPR[one])
			i += 1; continue
		if one in PLAIN_SOUND_SPR:
			out.append(PLAIN_SOUND_SPR[one]); i += 1; continue
		if bare and one in GA_BARE_SPR:
			out.append(GA_BARE_SPR[one]); i += 1; continue
		if one in table:
			out.append(table[one])
			if not ga and one in _BEFORE_R_VOWELS and _R_THEN_VOWEL.match(ipa, i + 1):
				out.append(_SPR_SPLIT)
			i += 1; continue
		if one.isspace():
			out.append(" "); i += 1; continue
		i += 1   # unknown character (slashes, brackets, arrows...) -> skip
	return "".join(out)


# SPR reduced vowels: never given default stress, and a word whose only vowel
# is one of these is a weak form by definition (ə "a", ðə "the", əv "of"...).
_REDUCED = "xX"

# RP transcriptions of common function words whose vowel is NOT a schwa but
# which should still read as weak forms. The engine can't know word classes
# from raw phonemes, so this small closed list carries that knowledge.
WEAK_WORDS = frozenset((
	"ɪz", "ɪn", "ɪt", "ɪts", "ɪf", "æz", "ænd", "æt", "æm", "ɒv", "ðæn",
	"hæz", "hæd", "wɒz", "kæn", "ʃæl",
))


def _applyStress(sprWord, weak=False):
	"""Shape one word's prominence.

	SPR input bypasses the engine's text analyzer - the part that gives
	sentences their rhythm by accenting content words and reducing function
	words - so every word comes out with equal weight unless we mark it
	ourselves. Rules, in order:
	  * a stress digit the user actually typed (ˈ/ˌ) always wins;
	  * weak words (schwa-vowel words, or the WEAK_WORDS list) stay unmarked;
	  * everything else gets a primary stress on its first FULL vowel (never
	    on a schwa or a vowel marked 0 - "əbaʊt" must be a-BOUT, not UH-bout,
	    and "riækt" must be re-ACT);
	  * a multi-syllable word with only reduced vowels still needs one stress
	    for SPR validity - first vowel takes it, in place of any 0;
	  * a multi-syllable word typed with only a secondary stress has its first
	    secondary promoted to primary: IBM TTS rejects such a word without a
	    primary and spells the SPR out character by character."""
	vowels = [ch for ch in sprWord if ch in SPR_VOWELS]
	if "1" in sprWord:
		return sprWord
	if "2" in sprWord:
		if len(vowels) > 1:
			return sprWord.replace("2", "1", 1)
		return sprWord
	if weak:
		return sprWord
	if len(vowels) <= 1 and all(v in _REDUCED for v in vowels):
		return sprWord   # schwa-only monosyllable = weak form
	res, placed = "", False
	for ch in sprWord:
		if not placed and ch in SPR_VOWELS and ch not in _REDUCED and not res.endswith("0"):
			res += "1"; placed = True
		res += ch
	if placed:
		return res
	if len(vowels) > 1:   # multi-syllable, all reduced: validity demands a 1
		res, placed = "", False
		for ch in sprWord:
			if not placed and ch in SPR_VOWELS:
				res = res[:-1] if res.endswith("0") else res
				res += "1"; placed = True
			res += ch
		return res
	return sprWord


def _cleanStress(spr):
	"""An SPR whose stress digits each lead to a vowel of their own. IBM TTS spells
	out a digit with no vowel after it (a stress mark typed last) and two digits
	in one syllable: of two marks with no vowel between them, the stronger stays."""
	strength = {"1": 3, "2": 2, "0": 1}
	chars, unresolved = [], None
	for ch in spr:
		if ch in strength:
			if unresolved is None:
				unresolved = len(chars)
				chars.append(ch)
			elif strength[ch] > strength[chars[unresolved]]:
				chars[unresolved] = ch
			continue
		if ch in SPR_VOWELS or ch == "N":
			unresolved = None
		chars.append(ch)
	if unresolved is not None:
		del chars[unresolved]
	return "".join(chars)


def _endsStressed(spr):
	"""Whether the vowel at the end of this SPR carries a stress digit."""
	for ch in reversed(spr[:-1]):
		if ch in "12":
			return True
		if ch == "0" or ch in SPR_VOWELS:
			return False
	return False


def _sprBrackets(spr):
	"""A finished SPR as one `[...] bracket, or more where a stressed vowel comes
	before r (see _BEFORE_R_VOWELS). Only a word break stops IBM TTS changing that
	vowel, so the rest of the word goes in a bracket of its own, with `00 taking
	its accent off so that it still sounds like one word: `[.1vE] `00 `[.r0i]."""
	parts = spr.split(_SPR_SPLIT)
	words = [parts[0]]
	for part in parts[1:]:
		if _endsStressed(words[-1]):
			words.append(part)
		else:
			words[-1] += part
	out = [u"`[." + _applyStress(words[0]) + u"]"]
	for word in words[1:]:
		accent = u"" if "1" in word else u"`00 "
		out.append(accent + u"`[." + _applyStress(word) + u"]")
	return u" ".join(out)


# Characters that separate words inside a token: ʃɪp/ʃiːp, ʃɪp—ʃiːp, ʃɪp,ʃiːp.
_WORD_BREAK = re.compile(u"[/,;|‖—–→=+~…&]+")


def _ibmSpeech(core):
	"""One token judged to be IPA -> what IBM TTS is sent for it."""
	pieces = (_sprBracket(word) or _symbolNames(word) for word in _WORD_BREAK.split(core) if word)
	return u" ".join(piece for piece in pieces if piece)


def _annotationParts(ipa):
	"""IPA text -> list of `[...] brackets, or symbol names for a word with no
	vowel, with their prosody punctuation kept."""
	parts = []
	for tok in ipa.split():
		core, trail = _splitTrailingPunct(tok)
		b = _ibmSpeech(core)
		if b:
			parts.append(b + trail)
	return parts


def build_annotation(ipa):
	"""IPA string -> full annotated ECI string, or None if nothing translatable."""
	parts = _annotationParts(ipa)
	if not parts:
		return None
	emb = _currentVoiceEmbeds()
	# Dialect wrap (British or General American), with the user's voice
	# characteristics re-asserted after each language switch.
	opening, closing = _langWrap()
	return opening + u" " + emb + u" ".join(parts) + u" " + closing + u" " + emb


def isSpeechEnabled():
	"""Direct synthesizer calls must respect NVDA's automatic speech mode."""
	try:
		return speech.getState().speechMode == speech.SpeechMode.talk
	except Exception:
		# Never bypass a speech setting that we could not read.
		log.debugWarning("ipaPlayback: speech mode unavailable")
		return False


def _allowSpeechCancel():
	"""Let the Control key silence our playback.

	Direct-to-synth playback bypasses NVDA's speech pipeline, so NVDA's
	"speech has already been cancelled" latch (_speechState.beenCanceled,
	reset only inside NVDA's own speak()) stays armed - and cancelSpeech(),
	which the Control key triggers, returns immediately without stopping the
	synthesizer. Disarming the latch after every direct utterance makes
	Control behave exactly as it does for normal speech."""
	try:
		from speech import speech as _speechInternals
		_speechInternals._speechState.beenCanceled = False
	except Exception:
		log.debugWarning("ipaPlayback: could not reset beenCanceled", exc_info=True)


_backquoteRepairDone = False


def repairBackquoteSetting(synth=None):
	"""Undo, once, what versions before 2.0.8 did to IBM TTS.

	They switched the driver's "Enable backquote voice tags" setting on and
	never switched it back, so NVDA saved it into the user's configuration -
	where it makes every backquote in ordinary text an engine command, even
	after the add-on is removed. Switch it back off (the driver's default)
	exactly once and remember that, so anyone who turns it on deliberately
	afterwards keeps it. NVDA's saved copy goes off too, because the driver
	reloads from it, at a switch of synthesizer for one. An earlier repair
	missed that and was undone that way, so this one keeps a new record and
	also reaches installs that already have the old one."""
	global _backquoteRepairDone
	if _backquoteRepairDone:
		return
	if synth is None:
		synth = synthDriverHandler.getSynth()
	if not hasattr(synth, "backquoteVoiceTags"):
		return   # not IBM TTS: try again when it is
	data = _loadSettings()
	if not data.get("backquoteSavedSettingRepaired"):
		try:
			if synth.backquoteVoiceTags:
				synth.backquoteVoiceTags = False
			config.conf["speech"][synth.name]["backquoteVoiceTags"] = False
		except Exception as error:
			log.error("ipaPlayback: could not reset backquoteVoiceTags (%s)" % type(error).__name__)
			return
		data.pop("backquoteTagsRepaired", None)
		data["backquoteSavedSettingRepaired"] = True
		if not _saveSettings(data):
			return
	_backquoteRepairDone = True


def speakAnnotated(annotated, allowCancel=True):
	"""Send a raw annotated string directly to the IBM TTS driver.

	allowCancel=True re-arms NVDA's cancellation gate so the Control key can
	stop playback, as it stops normal speech."""
	if not isSpeechEnabled():
		return False
	synth = synthDriverHandler.getSynth()
	if not hasattr(synth, "backquoteVoiceTags"):
		ui.message("Current synthesizer is not IBM TTS; phonetic playback needs it.")
		return False
	repairBackquoteSetting(synth)
	# The driver strips backquotes unless "backquote voice tags" is on, and it
	# applies that setting inside speak() itself. So switch it on for this one
	# call only and put the user's own setting straight back: it must never be
	# left on, or NVDA saves it into their configuration.
	try:
		previous = bool(synth.backquoteVoiceTags)
	except Exception:
		previous = False
	try:
		if not previous:
			synth.backquoteVoiceTags = True
	except Exception as error:
		log.error("ipaPlayback: could not enable backquoteVoiceTags (%s)" % type(error).__name__)
	try:
		synth.speak([annotated])
		if allowCancel:
			_allowSpeechCancel()
		return True
	except Exception as error:
		log.error("ipaPlayback: synth.speak failed (%s)" % type(error).__name__)
		return False
	finally:
		if not previous:
			try:
				synth.backquoteVoiceTags = False
			except Exception as error:
				log.error("ipaPlayback: could not restore backquoteVoiceTags (%s)" % type(error).__name__)


def speakIpaFluent(ipaText, allowCancel=True):
	"""Speak text that is entirely IPA fluently - every word is played as a
	transcription. Returns True if something was spoken. Called by the
	phonetic keyboard on word completion and by the trainer's listening
	exercises. Dispatches on the active synthesizer."""
	backend = currentBackend()
	if backend == "ibm":
		ann = build_annotation(ipaText)
		if not ann:
			return False
		return speakAnnotated(ann, allowCancel=allowCancel)
	if backend == "espeak":
		utterance = buildEspeakIpa(ipaText)
		if not utterance.strip():
			return False
		return _espeakSpeak(utterance, allowCancel=allowCancel)
	return False


def _hasVowelSound(word):
	"""Whether a word has a vowel or a syllabic consonant (American N) in it."""
	return any(ch in SPR_VOWELS or ch == "N" for ch in ipa_to_spr(word))


def _sprBracket(token):
	"""One IPA token -> its `[...] SPR annotation, or None if it has no sound
	IBM TTS can play."""
	# Anything with no vowel sound, such as a lone stress mark or a lone consonant
	# in a symbol chart, is an invalid SPR that ECI would spell out character by
	# character.
	if not _hasVowelSound(token):
		return None
	spr = _cleanStress(ipa_to_spr(token).strip())
	return _sprBrackets(_applyStress(spr, weak=(token in WEAK_WORDS)))


def _symbolNames(word):
	"""The spoken names of a word's symbols, '' if it has none (see SYMBOL_NAMES).
	Unknown characters are skipped, as in ipa_to_spr."""
	word = _normalizedIpa(word)
	names, i, n = [], 0, len(word)
	while i < n:
		two = word[i:i + 2]
		if two in SYMBOL_NAMES:
			names.append(SYMBOL_NAMES[two]); i += 2; continue
		one = word[i]
		if one in SYMBOL_NAMES:
			names.append(SYMBOL_NAMES[one])
		elif one in IPA_TO_SPR:
			names.append(one)
		i += 1
	return u" ".join(names)


# Punctuation that shapes prosody: kept and passed to the engine so sentences
# keep their pauses and melody. Everything else clinging to a token (slashes,
# quotes, brackets) is just stripped.
_PROSODY_PUNCT = ".,!?;:"
_STRIP_LEAD = u"\"'([{/‘“"
_STRIP_TRAIL = u"\"')]}/’”" + _PROSODY_PUNCT


def _splitTrailingPunct(token):
	"""Return (core, trailingProsodyPunct) for one whitespace-split token."""
	trail = u""
	while token and token[-1] in _STRIP_TRAIL:
		ch = token[-1]
		if ch == ":" and token[-2:-1] in _VOWEL_LETTERS and _hasIpaMarker(token):
			break   # a plain colon as a length mark: ʃi:
		token = token[:-1]
		if ch in _PROSODY_PUNCT:
			trail = ch + trail
	while token and token[0] in _STRIP_LEAD:
		token = token[1:]
	return token, trail


# All seven voice-characteristic annotations from the IBM manual (page 158):
# tag letter -> the ECIVoiceParam attribute whose live value it re-asserts.
_VPARAM_TAGS = (
	("vb", "eciPitchBaseline"),
	("vf", "eciPitchFluctuation"),   # 0 = monotone; this one carries "life"
	("vh", "eciHeadSize"),
	("vr", "eciRoughness"),
	("vy", "eciBreathiness"),
	("vs", "eciSpeed"),
	("vv", "eciVolume"),
)


def _currentVoiceEmbeds():
	"""The user's current voice characteristics as backquote annotations.

	Voice characteristics persist "until a new voice or speaker is specified"
	(IBM manual) - and a `l language switch selects a new voice, resetting them
	to factory defaults. The driver itself re-asserts speed and volume at every
	utterance start for the same reason. We re-assert ALL seven characteristics
	after each switch so phonetic playback keeps the user's own voice settings.
	Returns "" if the driver internals are unavailable."""
	try:
		from synthDrivers import _ibmeci
		from synthDrivers._ibmeci import ECIVoiceParam
		bits = []
		for tag, name in _VPARAM_TAGS:
			bits.append(u"`%s%d" % (tag, _ibmeci.getVParam(getattr(ECIVoiceParam, name))))
		return u" ".join(bits) + u" "
	except Exception:
		return u""


def buildMixedUtterance(text):
	"""One synth-ready string for a line that may mix plain words and IPA.

	CONSECUTIVE IPA tokens are grouped into a single British-English switch
	block. Each `l language switch makes ECI reset its prosody - an audible
	hard pause - so wrapping every word individually made multi-word lines
	read "word. word. word." One switch per run keeps the speech connected."""
	emb = _currentVoiceEmbeds()
	opening, closing = _langWrap()
	parts = []   # final utterance pieces
	run = []     # pending consecutive IPA-token annotations
	def flushRun():
		if run:
			parts.append(opening + u" " + emb + u" ".join(run) + u" " + closing + u" " + emb)
			del run[:]
	for token, core, trail, isIpa in _tokenKinds(text):
		if isIpa:
			ann = _ibmSpeech(core)
			if ann:
				run.append(ann + trail)
				continue
		flushRun()
		# Backquote tags are live during playback: document text must never
		# be able to issue engine commands.
		parts.append(token.replace(u"`", u" "))
	flushRun()
	return u" ".join(parts)


def containsIpa(text):
	return any(_hasIpaMarker(_splitTrailingPunct(token)[0]) for token in text.split())


# Plain-letter words that look like English spelling and never like an RP
# transcription: th, sh, wh or ph; a doubled letter (ee, ll, ss...); a final e
# or r after another letter (the DRESS vowel never ends an RP word, and RP is
# non-rhotic; a lone e or r is a symbol in a chart); or several letters with no
# vowel, which can only be an abbreviation (vs, st, km).
_ENGLISH_SPELLING = re.compile(r"th|sh|wh|ph|(.)\1|.[er]$|^[^eiu]{2,}$")

# /phonemic/ and [phonetic] spans: the standard way prose marks a transcription.
_DELIMITED = re.compile(r"/[^/\s][^/]*/|\[[^\]]+\]")


def _hasIpaMarker(core):
	markers = [ch for ch in core if ch in IPA_MARKER_CHARS]
	if not markers:
		return False
	if any(ch not in _SHARED_MARKERS for ch in markers):
		return True
	return all(ch in _TRANSCRIPTION_LETTERS or not ch.isalpha() for ch in core)


def _isLoneSymbol(core):
	return core in IPA_TO_SPR or core in PLAIN_VOWEL_SPR or core in SYMBOL_NAMES


def _tokenKinds(text):
	"""Split a line that may mix English and IPA into
	[(token, core, trailingProsodyPunct, isIpa)], deciding per word:
	  1. a word with an IPA-only character (ʃ ɪ ə ː ˈ ...) is IPA;
	  2. a plain-letter word inside /slashes/ or [brackets] is IPA when every
	     letter is an IPA symbol (/bed/, /tel miː/, /e/, /kat/);
	  3. any other plain-letter word is English - unless the whole line is a
	     transcription (every word in it could be IPA) and the word does not
	     look like English spelling (_ENGLISH_SPELLING). That keeps
	     "ðɪs ɪz ə test." in one connected transcription, while "the", "then",
	     "we" or "here" beside a transcription stay English. A plain i or u
	     counts as an IPA symbol only at the end of a word (see _isTranslatable)."""
	matches = list(re.finditer(r"\S+", text))
	split = [_splitTrailingPunct(m.group()) for m in matches]
	spans = []
	for m in _DELIMITED.finditer(text):
		inner = [_splitTrailingPunct(word)[0] for word in m.group()[1:-1].split()]
		if any(_hasIpaMarker(c) or _isTranslatable(c, delimited=True) for c in inner):
			spans.append(m.span())
	wholeLine = all(
		_hasIpaMarker(core) or _isTranslatable(core)
		or not any(ch.isalpha() for ch in core)   # numbers, punctuation
		for core, _trail in split)
	# A line of lone symbols is a chart, not speech. A comma after each keeps them
	# apart: IBM TTS links neighbouring vowels with an r (ɑː ɒ as "ar ɒ").
	chart = len(split) > 1 and all(_isLoneSymbol(core) for core, _trail in split)
	out = []
	for m, (core, trail) in zip(matches, split):
		delimited = any(start <= m.start() < end for start, end in spans)
		if chart:
			trail = trail or u","
		if _hasIpaMarker(core):
			isIpa = True
		elif not _isTranslatable(core, delimited):
			isIpa = False
		elif delimited:
			isIpa = True
		else:
			isIpa = wholeLine and not _ENGLISH_SPELLING.search(core)
		out.append((m.group(), core, trail, isIpa))
	return out


def _isTranslatable(core, delimited=False):
	"""Whether every character of a plain-letter word is an IPA symbol the
	tables can play (test, pen, bed - but not church: c is no IPA symbol). A
	plain i or u counts only at the end of a word, where the weak vowels stand
	(peni, ju), and a plain a or o not at all: "is", "big", "up" or "man" beside a
	transcription must stay English. Inside /slashes/ or [brackets] (delimited),
	which say it is a transcription, all four count wherever they are (/kat/)."""
	if not core:
		return False
	i, n = 0, len(core)
	while i < n:
		if core[i:i + 2] in IPA_TO_SPR:
			i += 2
		elif (core[i] in IPA_TO_SPR or (core[i] in PLAIN_VOWEL_SPR and i == n - 1)
				or (delimited and core[i] in "iuao")):
			i += 1
		else:
			return False
	return True


# ---------------------------------------------------------------------------
# eSpeak backend (fallback for machines without IBM TTS)
#
# NVDA's bundled eSpeak accepts phoneme input in double square brackets
# ([[...]]) and its driver already passes the espeakPHONEMES flag. But the
# driver's text preprocessing deliberately mangles literal "[" characters, so
# a raw [[...]] string sent through synth.speak never survives. NVDA's own
# PhonemeCommand path is a stub (its IPA table has three entries). We
# therefore translate IPA fully ourselves and hand the finished utterance to
# _espeak.speak() - the same queue the driver itself uses, one level below
# the mangling.
# ---------------------------------------------------------------------------

IPA_TO_ESPEAK = {
	# two-character phonemes (matched first)
	"iː": "i:", "ɑː": "A:", "ɔː": "O:", "uː": "u:", "ɜː": "3:",
	"eɪ": "eI", "aɪ": "aI", "ɔɪ": "OI", "aʊ": "aU", "əʊ": "oU",
	"ɪə": "i@", "eə": "e@", "ʊə": "U@",
	"ʌɪ": "aI", "ɛː": "e@", "əː": "3:",   # Oxford's way of writing RP vowels
	"tʃ": "tS", "dʒ": "dZ",
	# consonants
	"p": "p", "b": "b", "t": "t", "d": "d", "k": "k", "g": "g",
	"m": "m", "n": "n", "ŋ": "N", "f": "f", "v": "v", "θ": "T", "ð": "D",
	"s": "s", "z": "z", "ʃ": "S", "ʒ": "Z", "h": "h",
	"l": "l", "r": "r", "j": "j", "w": "w",
	"ɡ": "g", "ɹ": "r",
	# monophthongs (DRESS is capital E in eSpeak's English phoneme set)
	"ɪ": "I", "e": "E", "æ": "a", "ɒ": "0", "ʊ": "U", "ʌ": "V",
	"ɜ": "3:", "ə": "@", "ɑ": "A:", "ɔ": "O:",
	# stress marks (same position convention as IPA: before the syllable)
	"ˈ": "'", "ˌ": ",",
	# General American course symbols
	"ɛ": "E", "oʊ": "oU", "ɝ": "3:", "ɚ": "3", "ɾ": "t",
	"ʔ": "?", "ʍ": "hw",
	"̩": "",  # syllabic mark: handled specially in the tokenizer
}

# Under the General American dialect a few phonemes render differently on
# eSpeak: the centering diphthongs become rhotic vowel+r, and the flap and the
# schwa + r of American dictionaries are real phonemes of its own.
ESPEAK_GA_OVERRIDES = {
	"ɪə": "Ir",
	"eə": "Er",
	"ʊə": "Ur",
	"ɾ": "t#",
	"ər": "3",
}

# The voice each dialect is spoken in, whatever voice the user has chosen. The
# phoneme names mean something else in any other language's table.
ESPEAK_DIALECT_VOICES = {"rp": "en-GB-x-rp", "ga": "en-US"}

ESPEAK_VOWELS = frozenset((
	"i", "I", "E", "a", "0", "V", "U", "@", "i:", "A:", "O:", "u:", "3:", "3",
	"eI", "aI", "OI", "aU", "i@", "e@", "U@",
	"oU", "Ir", "Er", "Ur", "n-",
))
ESPEAK_REDUCED = frozenset(("@", "3"))
ESPEAK_STRESS = frozenset(("'", ","))
ESPEAK_UNSTRESSED = "%"   # eSpeak's own no-stress mark, placed before a vowel


def ipa_to_espeak_tokens(ipa):
	"""IPA string -> list of eSpeak phoneme tokens (unknown chars skipped)."""
	ipa = _normalizedIpa(ipa)
	ga = (getDialect() == "ga")
	bare = ga and any(ch in IPA_MARKER_CHARS for ch in ipa)
	out, i, n = [], 0, len(ipa)
	while i < n:
		one = ipa[i]
		if one == SYLLABIC_MARK:
			if out:
				last = out.pop()
				if ga and last == "n":
					out.append("n-")   # real American syllabic n
				else:
					out.append("@")
					out.append(last)   # syllabic consonant = schwa + consonant
			i += 1; continue
		two = ipa[i:i + 2]
		if ga and two in ESPEAK_GA_OVERRIDES:
			out.append(ESPEAK_GA_OVERRIDES[two]); i += 2; continue
		if two in IPA_TO_ESPEAK:
			out.append(IPA_TO_ESPEAK[two]); i += 2; continue
		if one in PLAIN_VOWEL_ESPEAK:
			weakForm, stressedForm = PLAIN_VOWEL_ESPEAK[one]
			if _plainVowelIsWeak(ipa, i):
				out += [ESPEAK_UNSTRESSED, weakForm]
			else:
				out.append(stressedForm)
			i += 1; continue
		if one in PLAIN_SOUND_ESPEAK:
			out.append(PLAIN_SOUND_ESPEAK[one]); i += 1; continue
		if bare and one in GA_BARE_ESPEAK:
			out.append(GA_BARE_ESPEAK[one]); i += 1; continue
		if ga and one in ESPEAK_GA_OVERRIDES:
			out.append(ESPEAK_GA_OVERRIDES[one]); i += 1; continue
		if one in IPA_TO_ESPEAK:
			out.append(IPA_TO_ESPEAK[one])
		i += 1
	return out


def _applyStressEspeak(tokens, weak=False):
	"""Same prominence rules as the SPR backend, on eSpeak tokens."""
	if any(t in ESPEAK_STRESS for t in tokens):
		return tokens
	vowels = [t for t in tokens if t in ESPEAK_VOWELS]
	if weak:
		return tokens
	if len(vowels) <= 1 and all(v in ESPEAK_REDUCED for v in vowels):
		return tokens
	for i, t in enumerate(tokens):
		if t in ESPEAK_VOWELS and t not in ESPEAK_REDUCED and tokens[i - 1:i] != [ESPEAK_UNSTRESSED]:
			return tokens[:i] + ["'"] + tokens[i:]
	if len(vowels) > 1:
		for i, t in enumerate(tokens):
			if t in ESPEAK_VOWELS:
				start = i - 1 if tokens[i - 1:i] == [ESPEAK_UNSTRESSED] else i
				return tokens[:start] + ["'"] + tokens[i:]
	return tokens


def _espeakWord(token):
	"""One IPA token -> its [[...]] block, or None if untranslatable."""
	tokens = ipa_to_espeak_tokens(token)
	if not any(t not in ESPEAK_STRESS for t in tokens):
		return None
	if not any(t in ESPEAK_VOWELS or t.isalpha() for t in tokens):
		return None
	tokens = _applyStressEspeak(tokens, weak=(token in WEAK_WORDS))
	return u"[[" + u"".join(tokens) + u"]]"


def _espeakSafePlain(text):
	"""Plain text sent through the raw eSpeak path must not contain characters
	that would open a phoneme block or an SSML tag."""
	return text.replace("[", " ").replace("<", " ").replace(">", " ")


def _espeakSpeech(core, typed=False):
	"""One token judged to be IPA -> what eSpeak is sent for it. A consonant alone
	is all but silent on eSpeak (a lone b, or r in an American voice), so a word
	with no vowel is spoken by name, as on IBM TTS. Typed, its name has just been
	said at the keypress, so the sound is played instead where eSpeak has one."""
	pieces = []
	for word in _WORD_BREAK.split(core):
		if word and (typed or _hasVowelSound(word)):
			pieces.append(_espeakWord(word) or _symbolNames(word))
		elif word:
			pieces.append(_symbolNames(word))
	return u" ".join(piece for piece in pieces if piece)


def _espeakInDialect(parts):
	"""Phoneme blocks in the voice of the playback dialect. The space before the
	closing tag is needed: eSpeak reads a tag straight after ]] aloud. The user's
	own voice, speed and volume come straight back."""
	return u'<voice xml:lang="%s">%s </voice>' % (ESPEAK_DIALECT_VOICES[getDialect()], u" ".join(parts))


def buildEspeakUtterance(text):
	"""Mixed line -> one eSpeak utterance mirroring buildMixedUtterance."""
	parts = []
	run = []
	def flushRun():
		if run:
			parts.append(_espeakInDialect(run))
			del run[:]
	for token, core, trail, isIpa in _tokenKinds(text):
		if isIpa:
			block = _espeakSpeech(core)
			if block:
				run.append(block + trail)
				continue
		flushRun()
		parts.append(_espeakSafePlain(token))
	flushRun()
	return u" ".join(parts)


def buildEspeakIpa(ipa):
	"""Text that is entirely IPA -> one eSpeak utterance (every word played as
	a transcription), mirroring build_annotation."""
	parts = []
	for token in ipa.split():
		core, trail = _splitTrailingPunct(token)
		block = _espeakSpeech(core, typed=True)
		if block:
			parts.append(block + trail)
	return _espeakInDialect(parts) if parts else u""


def _espeakSpeak(text, allowCancel=True):
	"""Queue a raw utterance on NVDA's eSpeak, below the driver's escaping."""
	if not isSpeechEnabled():
		return False
	try:
		from synthDrivers import _espeak
		_espeak.speak(text)
		if allowCancel:
			_allowSpeechCancel()
		return True
	except Exception as error:
		log.error("ipaPlayback: eSpeak direct speak failed (%s)" % type(error).__name__)
		return False


# ---------------------------------------------------------------------------
# Backend dispatch
# ---------------------------------------------------------------------------

def currentBackend():
	"""'ibm' | 'espeak' | None for the active synthesizer."""
	synth = synthDriverHandler.getSynth()
	if synth is None:
		return None
	if hasattr(synth, "backquoteVoiceTags"):
		return "ibm"
	if getattr(synth, "name", "") == "espeak":
		return "espeak"
	return None


def speakFluentText(text):
	"""Speak a line/selection that may mix plain words and IPA, on whichever
	supported synthesizer is active. Returns True if spoken."""
	backend = currentBackend()
	if backend == "ibm":
		return speakAnnotated(buildMixedUtterance(text))
	if backend == "espeak":
		return _espeakSpeak(buildEspeakUtterance(text))
	return False


# Longest selection (characters) read as fluent connected speech. Beyond this a
# selection is left to NVDA's own announcement, so "select all" of a big document
# can never turn into minutes of playback.
_MAX_FLUENT_SELECTION = 1000

# How often (ms) to look for the caret after sending a key, and how long to keep
# looking when NVDA's own setting cannot be read.
_CARET_POLL_MS = 10
_CARET_TIMEOUT_MS = 100


def _speechTextOf(info, *args, **kwargs):
	"""What NVDA itself would say for this text, as plain text: the line with its
	field information ("heading level 2", "link", "list with 3 items"). Takes
	speakTextInfo's arguments, and its caches stay right for the next line."""
	kwargs.pop("priority", None)
	try:
		pieces = []
		for sequence in speech.getTextInfoSpeech(info, *args[:7], **kwargs):
			pieces.extend(item for item in sequence if isinstance(item, str))
		return u" ".join(pieces)
	except Exception as error:
		log.debugWarning("ipaPlayback: field information unavailable (%s)" % type(error).__name__)
		return info.text


class GlobalPlugin(globalPluginHandler.GlobalPlugin):

	scriptCategory = "Accessible Phonetics"

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self._fluent = False
		self._sayAllActive = False
		self._sayAllGeneration = 0
		self._sayAllObj = None
		self._sayAllMode = "caret"   # "caret" | "review"
		self._readGeneration = 0
		self._handlersRegistered = False
		self._origSpeakSelectionChange = None
		# Switch off the backquote setting older versions left on - now, and
		# when the user later switches to IBM TTS.
		try:
			repairBackquoteSetting()
		except Exception as error:
			log.error("ipaPlayback: backquote repair failed (%s)" % type(error).__name__)
		self._synthChanged = getattr(synthDriverHandler, "synthChanged", None)
		if self._synthChanged is not None:
			self._synthChanged.register(self._onSynthChanged)

	def terminate(self, *args, **kwargs):
		if self._synthChanged is not None:
			try:
				self._synthChanged.unregister(self._onSynthChanged)
			except Exception:
				pass
		self._removeSelectionHook()
		self._stopSayAll()
		super().terminate(*args, **kwargs)

	def _onSynthChanged(self, synth=None, **kwargs):
		try:
			repairBackquoteSetting(synth)
		except Exception as error:
			log.error("ipaPlayback: backquote repair failed (%s)" % type(error).__name__)

	# ----- fluent navigation ------------------------------------------------

	FLUENT_GESTURES = {
		"kb:upArrow": "fluentLine",
		"kb:downArrow": "fluentLine",
		"kb:control+leftArrow": "fluentWord",
		"kb:control+rightArrow": "fluentWord",
		"kb:control+upArrow": "fluentParagraph",
		"kb:control+downArrow": "fluentParagraph",
		# Any other navigation that lands on a line reads it fluently too.
		"kb:control+home": "fluentLine",
		"kb:control+end": "fluentLine",
		"kb:pageUp": "fluentLine",
		"kb:pageDown": "fluentLine",
	}

	def script_toggleFluent(self, gesture):
		self._fluent = not self._fluent
		if self._fluent:
			for g, s in self.FLUENT_GESTURES.items():
				self.bindGesture(g, s)
			# Say-all lives on a layout-dependent key.
			try:
				layout = config.conf["keyboard"]["keyboardLayout"]
			except Exception:
				layout = "desktop"
			sayAllKey = "kb:NVDA+downArrow" if layout == "desktop" else "kb:NVDA+a"
			self.bindGesture(sayAllKey, "fluentSayAll")
			reviewKey = "kb:numpadPlus" if layout == "desktop" else "kb:NVDA+shift+a"
			self.bindGesture(reviewKey, "fluentReviewSayAll")
			self._installSelectionHook()
			ui.message("Fluent phonetic reading on")
		else:
			self._removeSelectionHook()
			self._stopSayAll()
			self.clearGestureBindings()
			self.bindGestures(self.__gestures)
			ui.message("Fluent phonetic reading off")
	script_toggleFluent.__doc__ = "Toggle fluent phonetic reading of lines and words while navigating"

	@staticmethod
	def _nativeScript(gesture, obj, keepCaretScripts=False):
		"""NVDA's own script for this key, when it must run instead of the
		fluent caret read: browse mode's navigation, and any application- or
		control-specific script (Excel's cell navigation, PowerPoint's slide
		navigation, Outlook's address book, IME candidate lists...). NVDA's
		generic caret movement in editable text (scripts named caret_...) is
		exactly what fluent reading replaces, so that never counts - except for
		paragraphs (keepCaretScripts): only NVDA's own paragraph script knows the
		user's paragraph style setting, so it moves and fluent reading speaks.

		Looked up in the same order NVDA itself uses after the global plugins:
		application, browse mode, focused control, then ancestors whose script
		propagates to their children (Excel's worksheet, for a focused cell)."""
		def scriptOf(owner):
			getScript = getattr(owner, "getScript", None)
			if getScript is None:
				return None
			try:
				return getScript(gesture)
			except Exception:
				return None

		def ownScript(script):
			if not keepCaretScripts and getattr(script, "__name__", "").startswith("script_caret_"):
				return None   # generic caret movement: fluent reading's job
			return script

		script = scriptOf(getattr(obj, "appModule", None))
		if script:
			return ownScript(script)
		ti = getattr(obj, "treeInterceptor", None)
		if ti and getattr(ti, "isReady", True) and not getattr(ti, "passThrough", False):
			script = scriptOf(ti)
			if script:
				return script
		script = scriptOf(obj)
		if script:
			return ownScript(script)
		try:
			ancestors = list(api.getFocusAncestors())
		except Exception:
			ancestors = []
		for ancestor in reversed(ancestors):
			script = scriptOf(ancestor)
			if script and getattr(script, "canPropagate", False):
				return ownScript(script)
		return None

	def _runOriginal(self, gesture, obj, paragraph=False):
		"""Run NVDA's own script for this key, if it has one that must win,
		replacing only the IPA speech it produces. Returns True if it ran.

		CursorManager speaks the destination TextInfo BEFORE committing its
		selection. Reading the focused object afterwards loses that virtual
		cursor (and can read an entirely different control). The scoped hook
		uses the exact range the native script is about to announce.

		With NVDA's paragraph style set to single or multi line break, its
		paragraph scripts speak the paragraph as a series of messages instead.
		Those are held while the script runs, then spoken as one fluent
		utterance if they hold IPA, or replayed exactly as they were if not.
		"""
		script = self._nativeScript(gesture, obj, keepCaretScripts=paragraph)
		if script is None:
			return False
		original = speech.speakTextInfo
		originalMessage = speech.speakMessage
		heldMessages = []

		def heldMessage(*args, **kwargs):
			heldMessages.append((args, kwargs))

		holdMessages = paragraph and "aragraph" in getattr(script, "__name__", "")

		def fluentTextInfo(info, *args, **kwargs):
			# speakTextInfo(info, useCache, formatConfig, unit, reason, ...)
			reason = kwargs.get("reason", args[3] if len(args) > 3 else None)
			try:
				if self._fluent and reason == controlTypes.OutputReason.CARET and isSpeechEnabled():
					if containsIpa(info.text) and currentBackend() is not None:
						speech.cancelSpeech()
						if speakFluentText(_speechTextOf(info, *args, **kwargs)):
							return True
			except Exception as error:
				log.debugWarning("ipaPlayback: browse playback failed (%s)" % type(error).__name__)
			return original(info, *args, **kwargs)

		speech.speakTextInfo = fluentTextInfo
		if holdMessages:
			speech.speakMessage = heldMessage
		try:
			script(gesture)
		finally:
			speech.speakTextInfo = original
			if holdMessages:
				speech.speakMessage = originalMessage
				self._speakHeldMessages(heldMessages, originalMessage)
		return True

	def _speakHeldMessages(self, heldMessages, speakMessage):
		"""Speak what a paragraph script said: fluently when it holds IPA,
		otherwise exactly as NVDA would have."""
		texts = [args[0] for args, kwargs in heldMessages
			if args and isinstance(args[0], str)]
		joined = u" ".join(texts)
		try:
			if (self._fluent and texts and len(texts) == len(heldMessages)
					and isSpeechEnabled() and containsIpa(joined)
					and currentBackend() is not None):
				speech.cancelSpeech()
				if speakFluentText(joined):
					return
		except Exception as error:
			log.debugWarning("ipaPlayback: paragraph playback failed (%s)" % type(error).__name__)
		for args, kwargs in heldMessages:
			speakMessage(*args, **kwargs)

	def _navRead(self, gesture, unit, paragraph=False):
		self._stopSayAll()
		obj = api.getFocusObject()
		if self._runOriginal(gesture, obj, paragraph=paragraph):
			return
		bookmark = self._caretBookmark()
		gesture.send()
		self._readGeneration += 1
		try:
			timeout = config.conf["editableText"]["caretMoveTimeoutMs"]
		except Exception:
			timeout = _CARET_TIMEOUT_MS
		wx.CallLater(_CARET_POLL_MS, self._readAfterCaretMoves, self._readGeneration,
			bookmark, unit, timeout // _CARET_POLL_MS)

	@staticmethod
	def _caretBookmark():
		try:
			return api.getCaretObject().makeTextInfo(textInfos.POSITION_CARET).bookmark
		except Exception:
			return None

	def _readAfterCaretMoves(self, generation, bookmark, unit, triesLeft):
		"""Read as soon as the caret has moved. Slow applications move it well after
		the key is sent, and a fixed wait would read the old line there, so keep
		looking for as long as NVDA itself would. At the last try, read what is
		there: the caret may have had nowhere to go."""
		if generation != self._readGeneration:
			return   # another key has been pressed since
		if triesLeft > 0 and bookmark is not None and self._caretBookmark() == bookmark:
			wx.CallLater(_CARET_POLL_MS, self._readAfterCaretMoves, generation, bookmark, unit, triesLeft - 1)
			return
		self._readCaretUnit(unit)

	def script_fluentLine(self, gesture):
		self._navRead(gesture, textInfos.UNIT_LINE)

	def script_fluentWord(self, gesture):
		self._navRead(gesture, textInfos.UNIT_WORD)

	def script_fluentParagraph(self, gesture):
		self._navRead(gesture, textInfos.UNIT_PARAGRAPH, paragraph=True)

	# ----- fluent selection ---------------------------------------------------
	# NVDA announces a selection change by calling speech.speakSelectionChange,
	# which reads the selected text through its normal pipeline (so a transcription
	# comes out symbol by symbol). While fluent reading is on we wrap that one
	# function: if the newly selected text is a transcription, speak it as one
	# connected utterance instead and skip the original entirely - so the symbols
	# are never voiced at all (no first-symbol leak, no timing race). Everything
	# else - plain text, unselecting, huge selections - falls straight through to
	# NVDA's own handling.

	def _installSelectionHook(self):
		if self._origSpeakSelectionChange is not None:
			return
		self._origSpeakSelectionChange = speech.speakSelectionChange
		orig = self._origSpeakSelectionChange

		def hook(oldInfo, newInfo, speakSelected=True, speakUnselected=True,
				generalize=False, priority=None):
			try:
				# generalize = the underlying text changed and the bounds are
				# unreliable; leave those to NVDA.
				if (self._fluent and not generalize
						and currentBackend() is not None and isSpeechEnabled()):
					chunks = self._selectionDeltas(
						oldInfo, newInfo, speakSelected, speakUnselected)
					# Announce only what actually changed - the word being selected
					# or unselected - and only when every changed piece is a
					# transcription we can voice. Anything else falls through.
					if chunks and all(
							containsIpa(t) and len(t) <= _MAX_FLUENT_SELECTION
							for t, _ in chunks):
						# Suppress NVDA only after playback actually succeeds.
						# An unsupported voice or a driver failure must leave
						# the normal selection announcement available.
						if all(speakFluentText(u"%s %s" % (text.strip(), kind))
								for text, kind in chunks):
							return
			except Exception as error:
				log.debugWarning("ipaPlayback: selection hook failed (%s)" % type(error).__name__)
			return orig(oldInfo, newInfo, speakSelected=speakSelected,
				speakUnselected=speakUnselected, generalize=generalize,
				priority=priority)

		speech.speakSelectionChange = hook

	@staticmethod
	def _selectionDeltas(oldInfo, newInfo, speakSelected=True, speakUnselected=True):
		"""The pieces of a selection that actually changed, mirroring NVDA's own
		speakSelectionChange logic: a list of (text, "selected" | "unselected")
		for just the added/removed spans - never the whole selection. Empty spans
		are dropped."""
		selected = []
		unselected = []
		if newInfo.isCollapsed and oldInfo.isCollapsed:
			return []
		startToStart = newInfo.compareEndPoints(oldInfo, "startToStart")
		startToEnd = newInfo.compareEndPoints(oldInfo, "startToEnd")
		endToStart = newInfo.compareEndPoints(oldInfo, "endToStart")
		endToEnd = newInfo.compareEndPoints(oldInfo, "endToEnd")
		if speakSelected and oldInfo.isCollapsed:
			selected.append(newInfo.text)                       # fresh selection
		elif speakUnselected and newInfo.isCollapsed:
			unselected.append(oldInfo.text)                     # fully deselected
		elif startToEnd > 0 or endToStart < 0:                  # moved, no overlap
			if speakSelected:
				selected.append(newInfo.text)
			if speakUnselected:
				unselected.append(oldInfo.text)
		else:                                                   # overlap: end deltas
			if speakSelected and startToStart < 0:
				t = newInfo.copy(); t.setEndPoint(oldInfo, "endToStart")
				selected.append(t.text)
			if speakSelected and endToEnd > 0:
				t = newInfo.copy(); t.setEndPoint(oldInfo, "startToEnd")
				selected.append(t.text)
			if speakUnselected and startToStart > 0:
				t = oldInfo.copy(); t.setEndPoint(newInfo, "endToStart")
				unselected.append(t.text)
			if speakUnselected and endToEnd < 0:
				t = oldInfo.copy(); t.setEndPoint(newInfo, "startToEnd")
				unselected.append(t.text)
		chunks = [(t, u"selected") for t in selected if t and t.strip()]
		chunks += [(t, u"unselected") for t in unselected if t and t.strip()]
		return chunks

	def _removeSelectionHook(self):
		if self._origSpeakSelectionChange is not None:
			try:
				speech.speakSelectionChange = self._origSpeakSelectionChange
			except Exception:
				pass
			self._origSpeakSelectionChange = None

	# ----- fluent say-all -----------------------------------------------------
	# NVDA's own say-all reads through its normal pipeline (symbol names), so
	# fluent mode brings its own: speak the current line fluently, wait for the
	# synthesizer's done signal, advance the caret one line, repeat. Control
	# cancels (speechCanceled stops the loop).

	def _nativeSayAll(self, gesture, review=False):
		"""NVDA's own say all, used whenever fluent reading cannot take over:
		an unsupported synthesizer, a speech mode other than talk (on-demand
		mode still gets NVDA's say all), or no text to read. Sending the key on
		instead would type NVDA+key into the application."""
		self._stopSayAll()
		import globalCommands
		commands = globalCommands.commands
		script = commands.script_review_sayAll if review else commands.script_sayAll
		return script(gesture)

	def script_fluentSayAll(self, gesture):
		if not isSpeechEnabled() or currentBackend() is None:
			return self._nativeSayAll(gesture)
		try:
			# NVDA returns the ready browse document here in reading mode,
			# and the actual focused control in forms/editing mode.
			obj = api.getCaretObject()
			obj.makeTextInfo(textInfos.POSITION_CARET)
		except Exception:
			return self._nativeSayAll(gesture)   # not a caret control
		self._stopSayAll()
		speech.cancelSpeech()
		self._sayAllObj = obj
		self._sayAllMode = "caret"
		self._sayAllActive = True
		self._registerSayAllHandlers()
		self._sayAllSpeakCurrent()
	script_fluentSayAll.__doc__ = "Fluent phonetic say all from the caret"

	def script_fluentReviewSayAll(self, gesture):
		if not isSpeechEnabled() or currentBackend() is None:
			return self._nativeSayAll(gesture, review=True)
		try:
			api.getReviewPosition().copy()
		except Exception:
			return self._nativeSayAll(gesture, review=True)   # no review position
		self._stopSayAll()
		speech.cancelSpeech()
		self._sayAllObj = None
		self._sayAllMode = "review"
		self._sayAllActive = True
		self._registerSayAllHandlers()
		self._sayAllSpeakCurrent()
	script_fluentReviewSayAll.__doc__ = "Fluent phonetic say all from the review cursor"

	def _sayAllInfo(self):
		"""A fresh TextInfo at the current say-all position for the active mode."""
		if self._sayAllMode == "review":
			return api.getReviewPosition().copy()
		if api.getCaretObject() is not self._sayAllObj:
			raise RuntimeError("The reading document changed")
		return self._sayAllObj.makeTextInfo(textInfos.POSITION_CARET)

	def _sayAllCommit(self, info):
		"""Move the caret or review cursor to follow the reading."""
		if self._sayAllMode == "review":
			api.setReviewPosition(info)
		else:
			info.updateCaret()
			# Match native say-all: follow the virtual caret without invoking
			# the browse selection setter, which can switch to forms mode.
			if api.isCursorManager(info.obj):
				import braille
				import vision
				braille.handler.handleCaretMove(info.obj)
				vision.handler.handleCaretMove(info.obj)
			if config.conf["reviewCursor"]["followCaret"]:
				api.setReviewPosition(info, isCaret=True)

	def _registerSayAllHandlers(self):
		if self._handlersRegistered:
			return
		try:
			synthDriverHandler.synthDoneSpeaking.register(self._onSynthDone)
			speech.speechCanceled.register(self._onSpeechCanceled)
			self._handlersRegistered = True
		except Exception:
			log.error("ipaPlayback: could not register say-all handlers", exc_info=True)

	def _unregisterSayAllHandlers(self):
		if not self._handlersRegistered:
			return
		try:
			synthDriverHandler.synthDoneSpeaking.unregister(self._onSynthDone)
		except Exception:
			pass
		try:
			speech.speechCanceled.unregister(self._onSpeechCanceled)
		except Exception:
			pass
		self._handlersRegistered = False

	def _stopSayAll(self):
		self._sayAllActive = False
		self._sayAllGeneration += 1
		self._sayAllObj = None
		self._unregisterSayAllHandlers()

	def _onSpeechCanceled(self, **kwargs):
		if self._sayAllActive:
			self._stopSayAll()

	def _onSynthDone(self, **kwargs):
		if self._sayAllActive:
			wx.CallAfter(self._sayAllAdvance, self._sayAllGeneration)

	def _sayAllSpeakCurrent(self):
		if not self._sayAllActive:
			return
		if not isSpeechEnabled():
			self._stopSayAll()
			return
		try:
			info = self._sayAllInfo()
			info.expand(textInfos.UNIT_LINE)
			text = info.text
		except Exception:
			self._stopSayAll()
			return
		if text and text.strip():
			spoken = _speechTextOf(info, unit=textInfos.UNIT_LINE, reason=controlTypes.OutputReason.SAYALL)
			if not self._speakLineDirect(spoken):
				self._stopSayAll()   # unsupported synthesizer
		else:
			wx.CallLater(1, self._sayAllAdvance, self._sayAllGeneration)

	def _sayAllAdvance(self, generation=None):
		if generation is not None and generation != self._sayAllGeneration:
			return   # completion/blank-line callback from a previous reading
		if not self._sayAllActive:
			return
		if not isSpeechEnabled():
			self._stopSayAll()
			return
		try:
			info = self._sayAllInfo()
			line = info.copy()
			line.expand(textInfos.UNIT_LINE)
			if info.move(textInfos.UNIT_LINE, 1) == 0:
				self._stopSayAll()   # end of document/object
				return
			# With no line break after it, an edit control's last line has no line
			# below, yet the move still succeeds, to the very end of the text. That
			# is the same line, and it would be read twice.
			landed = info.copy()
			landed.expand(textInfos.UNIT_LINE)
			if landed.compareEndPoints(line, "startToStart") == 0:
				self._stopSayAll()
				return
			self._sayAllCommit(info)
		except Exception:
			self._stopSayAll()
			return
		self._sayAllSpeakCurrent()

	def _speakLineDirect(self, text):
		"""One line through the direct synth channel: IPA fluently, plain text
		as-is (so the same done-signal drives the loop for every line)."""
		if not isSpeechEnabled():
			return False
		backend = currentBackend()
		if backend is None:
			return False
		if containsIpa(text):
			return speakFluentText(text)
		if backend == "ibm":
			synth = synthDriverHandler.getSynth()
			try:
				# Backquote tags are live on this synth: strip any from user text.
				synth.speak([text.replace("`", " ")])
				_allowSpeechCancel()
				return True
			except Exception as error:
				log.error("ipaPlayback: plain line speak failed (%s)" % type(error).__name__)
				return False
		return _espeakSpeak(_espeakSafePlain(text))

	@staticmethod
	def _followCaret(obj, info):
		"""What NVDA's own caret scripts do besides speaking. Applications that
		report no caret movement would otherwise leave braille and the review
		cursor behind, and a typed word half finished."""
		try:
			import braille
			import review
			import vision
			speech.clearTypedWordBuffer()
			review.handleCaretMove(info.copy())
			braille.handler.handleCaretMove(obj)
			vision.handler.handleCaretMove(obj)
		except Exception as error:
			log.debugWarning("ipaPlayback: could not follow the caret (%s)" % type(error).__name__)

	def _readCaretUnit(self, unit):
		try:
			obj = api.getCaretObject()
			info = obj.makeTextInfo(textInfos.POSITION_CARET)
			self._followCaret(obj, info)
			info.expand(unit)
			text = info.text
		except Exception:
			return   # not a text control; focus events will have spoken it
		if not text or not text.strip():
			ui.message("blank")
			return
		if containsIpa(text):
			speech.cancelSpeech()
			if speakFluentText(_speechTextOf(info, unit=unit, reason=controlTypes.OutputReason.CARET)):
				return
			# Unsupported synthesizer: degrade to normal reading rather than
			# erroring on every caret move.
		# Plain text: exactly NVDA's normal reading (symbols, dictionaries...).
		speech.speakTextInfo(info, unit=unit, reason=controlTypes.OutputReason.CARET)

	def script_toggleDialect(self, gesture):
		newValue = "ga" if getDialect() == "rp" else "rp"
		setDialect(newValue)
		ui.message("Playback dialect: %s" % (
			"General American" if newValue == "ga"
			else "Received Pronunciation, British"))
	script_toggleDialect.__doc__ = "Toggle phonetic playback dialect between British RP and General American"

	__gestures = {
		"kb:NVDA+alt+f": "toggleFluent",
		"kb:NVDA+alt+a": "toggleDialect",
	}
