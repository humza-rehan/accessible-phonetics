# -*- coding: utf-8 -*-
# Accessible Phonetics trainer: audio-first curriculum for learning
# the Modern IPA keyboard and exam-style transcription, run entirely inside
# NVDA as an accessible wx window. Open with NVDA+Alt+P, or from the
# Accessible Phonetics submenu in NVDA's Tools menu, which also opens the user
# guide, the issues page, and resets trainer progress.
# (NVDA+Alt+J, K, L and T are NVDA's own braille commands.)
#
# While a session window is in front, the trainer switches the phonetic
# keyboard itself - on for questions answered in IPA, off for listening
# questions answered in English - and gives the user's own setting back the
# moment the window loses focus or closes.
#
# Level ladder (mastery-gated, progress saved per Windows user):
#   1 Guided tour        - each key explained, then pressed (no penalties)
#   2 Key drill          - random prompts until every key is correct
#   3 Small words        - type transcriptions of short words
#   4 Word recognition   - hear a transcription played fluently, type the word
#   5 Tricky words       - minimal pairs + multi-syllable with stress required
#   6 Pair recognition   - hear minimal-pair members, type the right word
#   7 Sentences          - weak forms and connected transcription
#   8 Sentence recognition
#   9 Paragraphs
# Plus: Explore mode (press anything, hear all about it) and Exam mode
# (timed mixed drill, scored, no hints).
#
# Strictness: Standard (an error re-queues that item plus two extra reps) or
# Hardcore (an error resets the whole level). Guided tour never penalises.

import os
import json
import random
import unicodedata

import wx
import gui
import globalPluginHandler
import globalVars
import speech
import ui
from logHandler import log

from . import data
from globalPlugins import ipaKeyboard
from globalPlugins import ipaPlayback
from globalPlugins.ipaTypingEcho import PHONEME_NAMES

PROGRESS_FILE = "accessiblePhonetics.json"

ISSUES_URL = "https://github.com/humza-rehan/accessible-phonetics/issues"

RESET_QUESTION = ("Start the trainer again from Level 1? "
	"Every level you have cleared will be locked again. "
	"Your strictness setting is kept.")

# Width (pixels) at which a prompt wraps on screen, so low-vision users see all of it.
PROMPT_WRAP = 480


# --------------------------------------------------------------------------
# Answer normalisation and speaking helpers
# --------------------------------------------------------------------------

def normalizeIpa(text):
	"""Canonical form for comparing IPA answers."""
	text = unicodedata.normalize("NFC", text or "")
	text = text.replace("ɡ", "g").replace("ɹ", "r")
	for ch in "/[]()":
		text = text.replace(ch, "")
	return "".join(text.split())


def normalizeIpaWords(text):
	"""Token list for sentence/paragraph answers (punctuation ignored)."""
	text = unicodedata.normalize("NFC", text or "")
	text = text.replace("ɡ", "g").replace("ɹ", "r")
	for ch in "/[]().,!?;:":
		text = text.replace(ch, " ")
	return [w for w in text.split() if w]


def normalizeEnglish(text):
	text = (text or "").lower()
	for ch in ".,!?;:'\"":
		text = text.replace(ch, " ")
	return " ".join(text.split())


def ipaAsNames(ipa):
	"""Speak-able rendering of an IPA string as symbol names ('esh, short i, p')."""
	# Corrections must distinguish the IPA symbol typed with Y from the
	# affricate typed with J, including plain /j/ inside a whole word.
	names = dict(PHONEME_NAMES, j="y, the yes sound", i="happy vowel", u="thank you vowel")
	names["dʒ"] = "j, the jam sound"
	out, i, n = [], 0, len(ipa)
	while i < n:
		two = ipa[i:i + 2]
		if two in names:
			out.append(names[two]); i += 2; continue
		one = ipa[i]
		if one in names:
			out.append(names[one])
		elif not one.isspace():
			out.append(one)
		else:
			out.append(",")
		i += 1
	return ", ".join(out)


# --------------------------------------------------------------------------
# Session queue: the mastery engine (pure logic, unit-testable)
# --------------------------------------------------------------------------

class SessionQueue:

	def __init__(self, items, hardcore=False, guided=False):
		self._initial = list(items)
		self.hardcore = hardcore
		self.guided = guided
		self.queue = list(items)
		self.errors = 0

	@property
	def current(self):
		return self.queue[0] if self.queue else None

	@property
	def remaining(self):
		return len(self.queue)

	@property
	def total(self):
		return len(self._initial)

	def markCorrect(self):
		if self.queue:
			self.queue.pop(0)
		return not self.queue   # True = level complete

	def markWrong(self):
		self.errors += 1
		if self.guided:
			return "retry"          # guided tour: stay on the item, no penalty
		if self.hardcore:
			self.queue = list(self._initial)
			random.shuffle(self.queue)
			return "reset"
		# Standard: current item goes to the back, plus two extra reps at
		# random later positions.
		item = self.queue.pop(0)
		self.queue.append(item)
		for _ in range(2):
			pos = random.randint(min(1, len(self.queue)), len(self.queue))
			self.queue.insert(pos, item)
		return "requeue"


# --------------------------------------------------------------------------
# Items and level definitions
# --------------------------------------------------------------------------

def _keyItem(entry, guided):
	symbol, name, keydesc, examples = entry
	return {"kind": "key", "symbol": symbol, "name": name,
			"keydesc": keydesc, "examples": examples, "guided": guided}

def _produce(prompt, accept):
	return {"kind": "produce", "prompt": prompt, "accept": accept}

def _produceSeq(prompt, words):
	return {"kind": "produceSeq", "prompt": prompt, "words": words}

def _recognize(ipa, accept):
	return {"kind": "recognize", "ipa": ipa, "accept": accept}


def buildLevels():
	"""Ordered list of (levelId, title, guided, makeItems)."""
	def keysGuided():
		return [_keyItem(e, True) for _, items in data.GROUPS for e in items]
	def keysDrill():
		items = [_keyItem(e, False) for e in data.ALL_KEYS]
		random.shuffle(items); return items
	def smallWords():
		items = [_produce(p, a) for p, a in data.WORDS_SMALL]
		random.shuffle(items); return items
	def recogSmall():
		items = [_recognize(i, a) for i, a in data.RECOG_SMALL]
		random.shuffle(items); return items
	def trickyWords():
		items = [_produce(p, a) for p, a in data.WORDS_PAIRS + data.WORDS_BIG + data.WORDS_WEAK]
		random.shuffle(items); return items
	def recogPairs():
		items = [_recognize(i, a) for i, a in data.RECOG_PAIRS]
		random.shuffle(items); return items
	def sentences():
		return [_produceSeq(p, w) for p, w in data.SENTENCES]
	def recogSentences():
		return [_recognize(i, a) for i, a in data.RECOG_SENTENCES]
	def paragraphs():
		return [_produceSeq(p, w) for p, w in data.PARAGRAPHS]

	return [
		("guided", "Level 1: Guided tour of every key", True, keysGuided),
		("drill", "Level 2: Key drill", False, keysDrill),
		("words", "Level 3: Small words", False, smallWords),
		("recogWords", "Level 4: Word recognition", False, recogSmall),
		("tricky", "Level 5: Tricky words and stress", False, trickyWords),
		("recogPairs", "Level 6: Minimal pair recognition", False, recogPairs),
		("sentences", "Level 7: Sentences", False, sentences),
		("recogSent", "Level 8: Sentence recognition", False, recogSentences),
		("paragraphs", "Level 9: Paragraphs", False, paragraphs),
	]


def checkAnswer(item, raw):
	"""True if raw user input answers the item."""
	kind = item["kind"]
	if kind == "produce":
		ans = normalizeIpa(raw)
		return any(ans == normalizeIpa(a) for a in item["accept"])
	if kind == "produceSeq":
		words = normalizeIpaWords(raw)
		expect = item["words"]
		if len(words) != len(expect):
			return False
		return all(w in [normalizeIpa(v) for v in variants]
					for w, variants in zip(words, expect))
	if kind == "recognize":
		ans = normalizeEnglish(raw)
		return any(ans == normalizeEnglish(a) for a in item["accept"])
	return False


def modelAnswerSpeech(item):
	"""How to speak the correct answer after a miss."""
	kind = item["kind"]
	if kind == "key":
		return "%s is %s." % (item["name"], item["keydesc"])
	if kind == "produce":
		return "The answer is: %s." % ipaAsNames(item["accept"][0])
	if kind == "produceSeq":
		model = " ".join(v[0] for v in item["words"])
		return "The answer is: %s." % ipaAsNames(model)
	if kind == "recognize":
		return "The answer is: %s." % item["accept"][0]
	return ""


def promptSpeech(item, drill=False):
	kind = item["kind"]
	if kind == "key":
		if item.get("guided") and not drill:
			return ("%s. As in: %s. It is typed with %s. Press it now." %
					(item["name"], item["examples"], item["keydesc"]))
		return "Press: %s" % item["name"]
	if kind == "produce":
		return "Type the transcription of: %s" % item["prompt"]
	if kind == "produceSeq":
		return "Type the transcription of: %s" % item["prompt"]
	if kind == "recognize":
		return "Listen, then type the English words you heard. Press F2 to hear it again."
	return ""


# --------------------------------------------------------------------------
# Progress persistence
# --------------------------------------------------------------------------

def _progressPath():
	return os.path.join(globalVars.appArgs.configPath, PROGRESS_FILE)

def loadProgress():
	try:
		with open(_progressPath(), "r", encoding="utf-8") as f:
			progress = json.load(f)
		# A file that has been damaged or edited must not stop the trainer opening.
		if isinstance(progress, dict) and isinstance(progress.get("cleared", []), list):
			return progress
	except Exception:
		pass
	return {"hardcore": False, "cleared": []}

def saveProgress(progress):
	try:
		with open(_progressPath(), "w", encoding="utf-8") as f:
			json.dump(progress, f)
		return True
	except Exception:
		log.error("ipaTrainer: could not save progress", exc_info=True)
		return False

def resetProgress():
	"""Lock every level again but keep the strictness choice. True on success."""
	progress = loadProgress()
	progress["cleared"] = []
	return saveProgress(progress)


# --------------------------------------------------------------------------
# User guide
# --------------------------------------------------------------------------

def userGuidePath():
	"""The installed user guide, in the user's language where there is one."""
	try:
		import addonHandler
		path = addonHandler.getCodeAddon().getDocFilePath()
		if path and os.path.isfile(path):
			return path
	except Exception:
		log.error("ipaTrainer: NVDA could not find the user guide", exc_info=True)
	# This file is globalPlugins/ipaTrainer/__init__.py inside the add-on.
	path = os.path.abspath(os.path.join(os.path.dirname(__file__),
		os.pardir, os.pardir, "doc", "en", "readme.html"))
	return path if os.path.isfile(path) else None


# --------------------------------------------------------------------------
# Session window
# --------------------------------------------------------------------------

class SessionFrame(wx.Frame):
	"""Runs one level, the explore mode, or the exam."""

	def __init__(self, parent, title, mode, queue=None, onCleared=None, intro=""):
		super().__init__(parent, title=title,
			style=wx.DEFAULT_FRAME_STYLE & ~(wx.RESIZE_BORDER | wx.MAXIMIZE_BOX))
		self.mode = mode            # "level" | "explore" | "exam"
		self.queue = queue
		self.onCleared = onCleared
		self._intro = intro         # said once, before the first prompt
		self._keyboardBefore = None  # the user's own keyboard state, while we hold it
		self._closed = False
		self._timers = []
		self._timer = None
		self._examCorrect = 0
		self._examTotal = 0
		self._examStart = None

		panel = self._panel = wx.Panel(self)
		sizer = wx.BoxSizer(wx.VERTICAL)
		self.promptLabel = wx.StaticText(panel, label=title)
		sizer.Add(self.promptLabel, 0, wx.ALL, 8)
		entryLabel = wx.StaticText(panel, label="Your answer:")
		sizer.Add(entryLabel, 0, wx.LEFT | wx.RIGHT, 8)
		self.entry = wx.TextCtrl(panel, style=wx.TE_PROCESS_ENTER)
		sizer.Add(self.entry, 0, wx.EXPAND | wx.ALL, 8)
		row = wx.BoxSizer(wx.HORIZONTAL)
		repeatBtn = wx.Button(panel, label="&Repeat prompt (F1)")
		hearBtn = wx.Button(panel, label="&Hear again (F2)")
		closeBtn = wx.Button(panel, label="&Close (Escape)")
		row.Add(repeatBtn, 0, wx.ALL, 4)
		row.Add(hearBtn, 0, wx.ALL, 4)
		row.Add(closeBtn, 0, wx.ALL, 4)
		sizer.Add(row, 0, wx.ALL, 4)
		panel.SetSizerAndFit(sizer)
		self.Fit()

		self.entry.Bind(wx.EVT_TEXT, self.onText)
		self.entry.Bind(wx.EVT_TEXT_ENTER, self.onEnter)
		repeatBtn.Bind(wx.EVT_BUTTON, lambda e: self.speakPrompt())
		hearBtn.Bind(wx.EVT_BUTTON, lambda e: self.hearAgain())
		closeBtn.Bind(wx.EVT_BUTTON, lambda e: self.Close())
		self.Bind(wx.EVT_CHAR_HOOK, self.onKey)
		self.Bind(wx.EVT_CLOSE, self.onClose)
		self.Bind(wx.EVT_WINDOW_DESTROY, self.onDestroy)
		self.Bind(wx.EVT_ACTIVATE, self.onActivate)

		self.entry.SetFocus()
		if self.mode == "exam":
			import time
			self._examStart = time.time()
		if self.mode == "explore":
			self._schedule(400, self._speak,
				"Explore mode. The phonetic keyboard is on while this window is open: "
				"press any key to hear about it. Escape closes.")
		else:
			self._schedule(400, self.speakPrompt)

	# ----- helpers -----

	def _isAlive(self):
		if self._closed:
			return False
		try:
			return bool(self) and not self.IsBeingDeleted()
		except RuntimeError:
			return False

	def _schedule(self, milliseconds, callback, *args):
		"""Own every delayed action and guard callbacks already queued by wx."""
		if not self._isAlive():
			return None
		def run():
			if timer not in self._timers:
				return
			self._timers.remove(timer)
			if self._timer is timer:
				self._timer = None
			if self._isAlive():
				callback(*args)
		timer = wx.CallLater(milliseconds, run)
		self._timers.append(timer)
		return timer

	def _cancelDebounce(self):
		if self._timer is None:
			return
		timer, self._timer = self._timer, None
		try:
			timer.Stop()
		except RuntimeError:
			pass
		if timer in self._timers:
			self._timers.remove(timer)

	def _stopTimers(self):
		self._closed = True
		timers, self._timers = self._timers, []
		self._timer = None
		for timer in timers:
			try:
				timer.Stop()
			except RuntimeError:
				pass

	def _speak(self, text):
		if self._isAlive():
			speech.speakMessage(text)

	# ----- the phonetic keyboard follows the question -----

	def _wantsPhonetic(self):
		"""True/False: the keyboard the current question is answered with;
		None when there is no question."""
		if self.mode == "explore":
			return True
		item = self.queue.current if self.queue else None
		if not item:
			return None
		return item["kind"] != "recognize"

	def _applyKeyboard(self, activating=False):
		"""Switch the keyboard for the current question, silently - the prompt
		already says whether to type IPA or English. Only while this window
		is in front (activating: it is just coming to the front); the user's
		own state is remembered to give back."""
		if not self._isAlive() or not (activating or self.IsActive()):
			return
		wanted = self._wantsPhonetic()
		if wanted is None:
			return
		if self._keyboardBefore is None:
			self._keyboardBefore = bool(ipaKeyboard.ACTIVE)
		ipaKeyboard.setActive(wanted, announce=False)

	def _restoreKeyboard(self):
		if self._keyboardBefore is None:
			return
		before, self._keyboardBefore = self._keyboardBefore, None
		ipaKeyboard.setActive(before, announce=False)

	def onActivate(self, event):
		try:
			if event.GetActive():
				self._applyKeyboard(activating=True)
			else:
				self._restoreKeyboard()
		finally:
			event.Skip()

	def speakPrompt(self):
		if not self._isAlive():
			return
		item = self.queue.current if self.queue else None
		if not item:
			return
		prompt = promptSpeech(item, drill=(self.mode == "exam"))
		self.promptLabel.SetLabel(prompt)
		self.promptLabel.Wrap(PROMPT_WRAP)
		self._panel.Fit()
		self.Fit()
		self._applyKeyboard()
		intro, self._intro = self._intro, ""
		self._speak(intro + prompt)
		if item["kind"] == "recognize":
			self._schedule(300, self._playIpa, item["ipa"])

	def _playIpa(self, ipa):
		if not self._isAlive() or not ipaPlayback.isSpeechEnabled():
			return
		try:
			if ipaPlayback.currentBackend() is None:
				self._speak(
					"This listening exercise requires IBM TTS/Eloquence or NVDA's eSpeak synthesizer. "
					"Switch to one of these synthesizers, then press F2 to hear it.")
				return
			if ipaPlayback.speakIpaFluent(ipa):
				return
		except Exception as error:
			# Speech driver exceptions can contain the text they were given.
			log.error("ipaTrainer: playback failed (%s)" % type(error).__name__)
		# A supported driver can also fail to play. Do not confuse that with
		# an unsupported voice or break the user's Speech Off setting.
		if ipaPlayback.isSpeechEnabled():
			self._speak("Phonetic playback failed. Press F2 to try again.")

	def hearAgain(self):
		if not self._isAlive():
			return
		item = self.queue.current if self.queue else None
		if item and item["kind"] == "recognize":
			self._playIpa(item["ipa"])
		else:
			self.speakPrompt()
		self.entry.SetFocus()

	def onKey(self, event):
		if not self._isAlive():
			return
		code = event.GetKeyCode()
		if code == wx.WXK_ESCAPE:
			self.Close()
		elif code == wx.WXK_F1:
			self.speakPrompt()
		elif code == wx.WXK_F2:
			self.hearAgain()
		else:
			event.Skip()

	# ----- input handling -----

	def onText(self, event):
		if not self._isAlive():
			return
		if self.mode == "explore":
			self._debounce(self.exploreEvaluate)
			return
		item = self.queue.current if self.queue else None
		if item and item["kind"] == "key":
			self._debounce(self.keyEvaluate)

	def _debounce(self, fn):
		self._cancelDebounce()
		self._timer = self._schedule(150, fn)

	def onEnter(self, event):
		if not self._isAlive():
			return
		item = self.queue.current if self.queue else None
		if not item:
			return
		if item["kind"] == "key":
			self._cancelDebounce()
			self.keyEvaluate()
			return
		raw = self.entry.GetValue()
		if not raw.strip():
			return
		self.entry.ChangeValue("")
		self.judge(checkAnswer(item, raw))

	def keyEvaluate(self):
		if not self._isAlive():
			return
		item = self.queue.current if self.queue else None
		if not item or item["kind"] != "key":
			return
		text = self.entry.GetValue().strip()
		if not text:
			return
		# EVT_TEXT can arrive once per character in a keyboard's output burst.
		# The debounce combines that burst; after it settles, a prefix such as
		# plain D for /dʒ/ is a completed wrong answer, not an endless wait.
		self.entry.ChangeValue("")
		self.judge(text == item["symbol"])

	def exploreEvaluate(self):
		if not self._isAlive():
			return
		text = self.entry.GetValue().strip()
		if not text:
			return
		self.entry.ChangeValue("")
		info = EXPLORE_LOOKUP.get(text)
		if info:
			name, keydesc, examples = info
			if ipaKeyboard.ACTIVE:
				# The keyboard has just said the name, at the keypress.
				self._speak("%s. As in: %s." % (keydesc, examples))
			else:
				self._speak("%s. %s. As in: %s." % (name, keydesc, examples))
		else:
			self._speak(ipaAsNames(text))

	# ----- judging -----

	def judge(self, correct):
		if not self._isAlive():
			return
		if self.mode == "exam":
			self._examTotal += 1
			if correct:
				self._examCorrect += 1
				self._speak("Correct.")
			else:
				self._speak("Wrong. " + modelAnswerSpeech(self.queue.current))
			done = self.queue.markCorrect()   # exam always advances
			if done:
				self.finishExam()
			else:
				self._schedule(600, self.speakPrompt)
			return

		item = self.queue.current
		if correct:
			done = self.queue.markCorrect()
			if done:
				self.finishLevel()
				return
			self._speak("Correct. %d to go." % self.queue.remaining)
			self._schedule(700, self.speakPrompt)
			return
		outcome = self.queue.markWrong()
		if outcome == "retry":
			self._speak("Not quite. " + modelAnswerSpeech(item) + " Try again.")
			self._schedule(900, self.speakPrompt)
		elif outcome == "reset":
			self._speak("Wrong. " + modelAnswerSpeech(item) +
				" Hardcore mode: the level starts over.")
			self._schedule(1300, self.speakPrompt)
		else:
			self._speak("Wrong. " + modelAnswerSpeech(item) +
				" It will come around again.")
			self._schedule(1300, self.speakPrompt)

	def finishLevel(self):
		if not self._isAlive():
			return
		self._speak("Level complete! %d items, %d errors along the way." %
			(self.queue.total, self.queue.errors))
		if self.onCleared:
			try:
				self.onCleared()
			except Exception:
				log.error("ipaTrainer: onCleared failed", exc_info=True)
		self._schedule(1800, self.Close)

	def finishExam(self):
		if not self._isAlive():
			return
		import time
		mins = (time.time() - self._examStart) / 60.0
		self._speak("Exam finished. Score: %d out of %d, in %.1f minutes." %
			(self._examCorrect, self._examTotal, mins))
		self._schedule(4000, self.Close)

	def onClose(self, event):
		self._restoreKeyboard()
		self._stopTimers()
		event.Skip()

	def onDestroy(self, event):
		# Child destruction events can propagate to the frame as well.
		if event.GetEventObject() is self:
			self._restoreKeyboard()
			self._stopTimers()
		event.Skip()


# Explore-mode lookup: typed symbol -> (name, key description, examples)
EXPLORE_LOOKUP = {
	sym: (name, keydesc, examples)
	for sym, name, keydesc, examples in data.ALL_KEYS + data.GA_KEYS
}


# --------------------------------------------------------------------------
# Menu window
# --------------------------------------------------------------------------

class TrainerFrame(wx.Frame):

	# Said before the first question of the first level or exam started from
	# this window (Explore mode explains itself).
	KEYBOARD_NOTE = "The trainer switches the phonetic keyboard on and off for you. "

	def __init__(self, parent):
		super().__init__(parent, title="Accessible Phonetics Trainer",
			style=wx.DEFAULT_FRAME_STYLE & ~(wx.RESIZE_BORDER | wx.MAXIMIZE_BOX))
		self.progress = loadProgress()
		self.levels = buildLevels()
		self._keyboardNoteDue = True

		panel = wx.Panel(self)
		sizer = wx.BoxSizer(wx.VERTICAL)
		sizer.Add(wx.StaticText(panel, label="Choose a level:"), 0, wx.ALL, 8)
		self.levelList = wx.ListBox(panel, choices=self._levelChoices())
		sizer.Add(self.levelList, 1, wx.EXPAND | wx.ALL, 8)
		self.strictBox = wx.RadioBox(panel, label="Strictness",
			choices=["Standard: mistakes repeat that item",
					"Hardcore: one mistake resets the level"])
		self.strictBox.SetSelection(1 if self.progress.get("hardcore") else 0)
		sizer.Add(self.strictBox, 0, wx.EXPAND | wx.ALL, 8)
		row = wx.BoxSizer(wx.HORIZONTAL)
		startBtn = wx.Button(panel, label="&Start level")
		exploreBtn = wx.Button(panel, label="E&xplore mode")
		examBtn = wx.Button(panel, label="&Exam mode")
		closeBtn = wx.Button(panel, label="&Close")
		for b in (startBtn, exploreBtn, examBtn, closeBtn):
			row.Add(b, 0, wx.ALL, 4)
		sizer.Add(row, 0, wx.ALL, 4)
		panel.SetSizerAndFit(sizer)
		self.Fit()

		startBtn.Bind(wx.EVT_BUTTON, self.onStart)
		self.levelList.Bind(wx.EVT_LISTBOX_DCLICK, self.onStart)
		exploreBtn.Bind(wx.EVT_BUTTON, self.onExplore)
		examBtn.Bind(wx.EVT_BUTTON, self.onExam)
		closeBtn.Bind(wx.EVT_BUTTON, lambda e: self.Close())
		self.strictBox.Bind(wx.EVT_RADIOBOX, self.onStrict)
		self.Bind(wx.EVT_CHAR_HOOK, self.onKey)

		if self.levelList.GetCount():
			self.levelList.SetSelection(self._firstUncleared())
		self.levelList.SetFocus()

	def onKey(self, event):
		code = event.GetKeyCode()
		if code == wx.WXK_ESCAPE:
			self.Close()
		elif code in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and wx.Window.FindFocus() is self.levelList:
			# A list box does not act on Enter by itself.
			self.onStart(event)
		else:
			event.Skip()

	def _levelChoices(self):
		cleared = set(self.progress.get("cleared", []))
		out = []
		for i, (lid, title, _g, _mk) in enumerate(self.levels):
			state = "cleared" if lid in cleared else (
				"available" if self._isUnlocked(i) else "locked")
			out.append("%s - %s" % (title, state))
		return out

	def _isUnlocked(self, index):
		if index == 0:
			return True
		cleared = set(self.progress.get("cleared", []))
		return self.levels[index - 1][0] in cleared

	def _firstUncleared(self):
		cleared = set(self.progress.get("cleared", []))
		for i, (lid, *_rest) in enumerate(self.levels):
			if lid not in cleared:
				return i
		return 0

	def onStrict(self, event):
		self.progress["hardcore"] = (self.strictBox.GetSelection() == 1)
		saveProgress(self.progress)

	def _takeKeyboardNote(self):
		if self._keyboardNoteDue:
			self._keyboardNoteDue = False
			return self.KEYBOARD_NOTE
		return ""

	def onStart(self, event):
		i = self.levelList.GetSelection()
		if i == wx.NOT_FOUND:
			return
		if not self._isUnlocked(i):
			ui.message("That level is locked. Clear the one before it first.")
			return
		lid, title, guided, makeItems = self.levels[i]
		queue = SessionQueue(makeItems(),
			hardcore=self.progress.get("hardcore", False), guided=guided)
		def cleared():
			done = set(self.progress.get("cleared", []))
			done.add(lid)
			self.progress["cleared"] = sorted(done)
			saveProgress(self.progress)
			self.levelList.Set(self._levelChoices())
			# Set() empties the selection: without this, Start level does nothing.
			self.levelList.SetSelection(self._firstUncleared())
		SessionFrame(self, title, "level", queue, cleared,
			intro=self._takeKeyboardNote()).Show()

	def onExplore(self, event):
		SessionFrame(self, "Explore mode", "explore").Show()

	def onExam(self, event):
		items = []
		keyPool = [_keyItem(e, False) for e in data.ALL_KEYS]
		items += random.sample(keyPool, 8)
		producePool = ([_produce(p, a) for p, a in
			data.WORDS_SMALL + data.WORDS_PAIRS + data.WORDS_BIG + data.WORDS_WEAK])
		items += random.sample(producePool, 8)
		recogPool = [_recognize(i, a) for i, a in
			data.RECOG_SMALL + data.RECOG_PAIRS]
		items += random.sample(recogPool, 4)
		random.shuffle(items)
		queue = SessionQueue(items, hardcore=False, guided=False)
		SessionFrame(self, "Exam mode", "exam", queue,
			intro=self._takeKeyboardNote()).Show()


# --------------------------------------------------------------------------
# Plugin entry point
# --------------------------------------------------------------------------

class GlobalPlugin(globalPluginHandler.GlobalPlugin):

	scriptCategory = "Accessible Phonetics"

	# The submenu in NVDA's Tools menu: (label, help text, handler name).
	# P is taken in Tools by the Python console, hence P&honetics.
	SUBMENU_LABEL = "Accessible P&honetics"
	SUBMENU_ITEMS = (
		("&Trainer...", "Open the Accessible Phonetics trainer", "_onMenu"),
		("&User guide", "Open the Accessible Phonetics user guide", "_onUserGuide"),
		("&Report a problem", "Open the Accessible Phonetics issues page on GitHub", "_onReport"),
		(None, None, None),   # separator
		("Reset trainer &progress...", "Start the trainer again from Level 1", "_onResetProgress"),
	)

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self._frame = None
		self._menuItem = None    # the submenu's entry in the Tools menu
		self._menuBindings = []  # (handler, item) pairs bound on the tray icon
		try:
			sysTrayIcon = gui.mainFrame.sysTrayIcon
			submenu = wx.Menu()
			for label, helpText, handlerName in self.SUBMENU_ITEMS:
				if label is None:
					submenu.AppendSeparator()
					continue
				item = submenu.Append(wx.ID_ANY, label, helpText)
				handler = getattr(self, handlerName)
				sysTrayIcon.Bind(wx.EVT_MENU, handler, item)
				self._menuBindings.append((handler, item))
			self._menuItem = sysTrayIcon.toolsMenu.AppendSubMenu(submenu,
				self.SUBMENU_LABEL, "Accessible Phonetics trainer, user guide and help")
		except Exception:
			log.error("ipaTrainer: could not add the Tools submenu", exc_info=True)

	def terminate(self, *args, **kwargs):
		try:
			sysTrayIcon = gui.mainFrame.sysTrayIcon
			for handler, item in self._menuBindings:
				sysTrayIcon.Unbind(wx.EVT_MENU, handler=handler, source=item)
			if self._menuItem is not None:
				# Destroys the submenu with its entry, so a plugin reload adds one fresh copy.
				sysTrayIcon.toolsMenu.DestroyItem(self._menuItem)
		except Exception:
			pass
		self._menuBindings = []
		self._menuItem = None
		# A window left open would keep hold of the keyboard after plugins reload.
		if self._frame:
			try:
				self._frame.Destroy()
			except RuntimeError:
				pass
		self._frame = None
		super().terminate(*args, **kwargs)

	def _onMenu(self, event):
		self._openTrainer()

	def _onUserGuide(self, event):
		path = userGuidePath()
		try:
			if not path:
				raise FileNotFoundError("readme.html")
			os.startfile(path)
		except Exception:
			log.error("ipaTrainer: could not open the user guide", exc_info=True)
			ui.message("Could not open the user guide. See the NVDA log.")

	def _onReport(self, event):
		try:
			os.startfile(ISSUES_URL)
		except Exception:
			log.error("ipaTrainer: could not open the issues page", exc_info=True)
			ui.message("Could not open the web page. The address is " + ISSUES_URL)

	def _confirmReset(self):
		"""Ask before wiping progress. No is the default, so Enter is safe."""
		gui.mainFrame.prePopup()
		try:
			dialog = wx.MessageDialog(gui.mainFrame, RESET_QUESTION,
				"Reset trainer progress", wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING)
			try:
				return dialog.ShowModal() == wx.ID_YES
			finally:
				dialog.Destroy()
		finally:
			gui.mainFrame.postPopup()

	def _onResetProgress(self, event):
		try:
			if not self._confirmReset():
				return
		except Exception:
			log.error("ipaTrainer: could not ask about resetting progress", exc_info=True)
			return
		if not resetProgress():
			ui.message("Could not reset trainer progress. See the NVDA log.")
			return
		# An open trainer window must not save its old progress back over the reset.
		if self._frame:
			try:
				self._frame.progress["cleared"] = []
				self._frame.levelList.Set(self._frame._levelChoices())
				self._frame.levelList.SetSelection(0)
			except RuntimeError:
				self._frame = None   # window was closed and destroyed
		ui.message("Trainer progress reset. Level 1 is ready.")

	def _openTrainer(self):
		try:
			if self._frame:
				try:
					self._frame.Raise()
					return
				except RuntimeError:
					self._frame = None   # window was closed and destroyed
			self._frame = TrainerFrame(gui.mainFrame)
			self._frame.Show()
			self._frame.Raise()
		except Exception:
			log.error("ipaTrainer: could not open trainer", exc_info=True)
			ui.message("Could not open the phonetics trainer. See the NVDA log.")

	def script_openTrainer(self, gesture):
		self._openTrainer()
	script_openTrainer.__doc__ = "Open the Accessible Phonetics trainer"

	# P for practice. Not NVDA+Alt+T or L: those are NVDA's own braille commands.
	__gestures = {
		"kb:NVDA+alt+p": "openTrainer",
	}
