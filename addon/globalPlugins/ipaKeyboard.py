# -*- coding: utf-8 -*-
# Integrated phonetic keyboard for the Accessible Phonetics add-on.
#
# Replaces the external Keyman keyboard: NVDA+Alt+I toggles phonetic input.
# While on, the letter keys, Shift layer and AltGr layer produce IPA symbols
# (the same Modern keymap the project has always used), the symbol's spoken
# name is announced instantly, and space/enter play the finished word as
# fluent speech. Every unbound key behaves completely normally. While off,
# the keyboard is untouched.
#
# Because WE know which key was pressed the moment it is pressed, speech and
# insertion are synchronous with the keystroke - which dissolves the entire
# class of timing problems that external input engines (Keyman's deep TSF
# integration) caused in Microsoft Word, and removes input-language switching
# from the picture altogether.
#
# Text is inserted with SendInput in Unicode mode - the same mechanism NVDA's
# own braille input uses to type into applications.

import ctypes
import time

import api
import controlTypes
import globalPluginHandler
import inputCore
import keyboardHandler
import speech
import textInfos
import ui
import wx
from logHandler import log
from globalPlugins import ipaPlayback

# How long (ms) to keep NVDA ignoring our injected keys after each injection,
# so the asynchronous keyboard-hook thread finishes consuming them. Only
# injected keys are affected; real physical keypresses are never ignored.
_IGNORE_RELEASE_MS = 50

# Signals other modules (the typing echo) that phonetic input mode is active
# and this module owns all typing speech.
ACTIVE = False

# The running plugin, so other modules (the trainer) can switch the keyboard.
_plugin = None

# Set when Space has just played a word: NVDA must not then say "space" as well.
_spaceWordPlayed = False

# Controls where nothing can be typed and a letter has its own meaning: a menu
# accelerator, the Y of a Yes button, first-letter navigation in a list. Custom or
# unknown controls are left out, because they may well take text.
_NON_TEXT_ROLES = frozenset(getattr(controlTypes.Role, name, None) for name in (
	"MENU", "MENUBAR", "MENUITEM", "POPUPMENU", "CHECKMENUITEM", "RADIOMENUITEM",
	"BUTTON", "TOGGLEBUTTON", "DROPDOWNBUTTON", "MENUBUTTON", "SPLITBUTTON",
	"CHECKBOX", "RADIOBUTTON", "COMBOBOX", "LINK", "LIST", "LISTITEM",
	"TREEVIEW", "TREEVIEWITEM", "TAB", "TABCONTROL", "SLIDER", "ICON", "DESKTOPICON",
	"TOOLBAR",
)) - {None}


def setActive(on, announce=True):
	"""Turn the phonetic keyboard on or off from another module. Returns True
	if the state changed. announce=False switches silently (the trainer's own
	prompts say what to type)."""
	plugin = _plugin
	if plugin is None:
		return False
	return plugin._setActive(on, announce)


def isTypingProtected():
	"""True in password fields, where NVDA never speaks typed characters."""
	try:
		return bool(api.isTypingProtected())
	except Exception:
		return False


def takeSpaceWordPlayed():
	"""Whether the Space just pressed played a word. True only once per Space."""
	global _spaceWordPlayed
	played, _spaceWordPlayed = _spaceWordPlayed, False
	return played


# ---------------------------------------------------------------------------
# The keymap: gesture -> (output text, spoken name).
# The Modern layout plus the General American additions.
# AltGr arrives in NVDA as control+alt, so both AltGr and Ctrl+Alt work.
# ---------------------------------------------------------------------------

KEYMAP = {
	# --- plain vowels (remapped) ---
	"kb:a": ("æ", "ash"),
	"kb:e": ("e", "e"),
	"kb:i": ("ɪ", "short i"),
	"kb:o": ("ɒ", "short o"),
	"kb:u": ("ʌ", "short u"),
	# --- the two special letters ---
	"kb:y": ("j", "y, the yes sound"),
	"kb:j": ("dʒ", "j, the jam sound"),
	# --- Shift layer: long vowels, diphthongs, schwa ---
	"kb:shift+a": ("ɑː", "long ah"),
	"kb:shift+e": ("iː", "long e"),
	"kb:shift+i": ("aɪ", "eye sound"),
	"kb:shift+o": ("əʊ", "oh sound"),
	"kb:shift+u": ("uː", "long oo"),
	"kb:shift+q": ("ɔː", "long aw"),
	"kb:shift+x": ("ə", "schwa"),
	"kb:shift+g": ("ʊ", "short oo"),
	"kb:shift+r": ("ɜː", "long er"),
	"kb:shift+d": ("eɪ", "ay sound"),
	"kb:shift+b": ("ɔɪ", "oy sound"),
	"kb:shift+c": ("aʊ", "ow sound"),
	"kb:shift+h": ("ɪə", "ear sound"),
	"kb:shift+w": ("eə", "air sound"),
	"kb:shift+t": ("ʊə", "oor sound"),
	# --- Shift fallbacks: never a stray capital in a transcription ---
	"kb:shift+f": ("f", "f"),
	"kb:shift+k": ("k", "k"),
	"kb:shift+l": ("l", "l"),
	"kb:shift+m": ("m", "m"),
	"kb:shift+n": ("n", "n"),
	"kb:shift+p": ("p", "p"),
	"kb:shift+s": ("s", "s"),
	"kb:shift+v": ("v", "v"),
	"kb:shift+z": ("z", "z"),
	"kb:shift+y": ("j", "y, the yes sound"),
	"kb:shift+j": ("dʒ", "j, the jam sound"),
	# --- AltGr layer: special consonants, stress, weak vowels, General American ---
	"kb:control+alt+n": ("ŋ", "eng"),
	"kb:control+alt+t": ("θ", "theta"),
	"kb:control+alt+d": ("ð", "eth"),
	"kb:control+alt+s": ("ʃ", "esh"),
	"kb:control+alt+z": ("ʒ", "ezh"),
	"kb:control+alt+c": ("tʃ", "ch sound"),
	"kb:control+alt+p": ("ˈ", "primary stress"),
	"kb:control+alt+l": ("ˌ", "secondary stress"),
	"kb:control+alt+i": ("i", "happy vowel"),
	"kb:control+alt+u": ("u", "thank you vowel"),
	"kb:control+alt+e": ("ɛ", "epsilon"),
	"kb:control+alt+o": ("oʊ", "oh sound"),
	"kb:control+alt+r": ("ɝ", "stressed schwar"),
	"kb:control+alt+x": ("ɚ", "schwar"),
	"kb:control+alt+f": ("ɾ", "flap"),
	"kb:control+alt+g": ("ʔ", "glottal stop"),
	"kb:control+alt+w": ("ʍ", "voiceless w"),
	"kb:control+alt+m": ("̩", "syllabic"),
}

# Plain consonants that type themselves; bound so the word buffer hears them
# and so their echo comes from the same place as everything else.
for _c in "pbtdkgmnfvszhlrw":
	KEYMAP["kb:" + _c] = (_c, _c)

# The layout reaches its extra symbols with AltGr. But AltGr only sends
# Ctrl+Alt on keyboards that HAVE a dedicated AltGr key (UK / international
# layouts); on a US-style layout the right Alt is just a plain Alt, so NVDA
# reports the very same keypress as "alt+<key>" with no control. Bind both
# forms of every AltGr symbol so the keyboard behaves the same on either
# layout. (While the phonetic keyboard is on, hijacking Alt+letter from menu
# accelerators is exactly what we want - the user is transcribing, not
# navigating ribbons, and can toggle the keyboard off to reach a menu.)
for _ident in list(KEYMAP):
	if _ident.startswith("kb:control+alt+"):
		KEYMAP.setdefault("kb:alt+" + _ident[len("kb:control+alt+"):], KEYMAP[_ident])

# Keys that pass through to the application but mark a word boundary
# (fluent playback of the buffered word) or edit the buffer.
BOUNDARY_KEYS = ("kb:space", "kb:enter", "kb:numpadEnter")
BACKSPACE_KEYS = ("kb:backspace",)

# Every character this module can inject (used by the typing echo to avoid
# double-speaking when NVDA reports injected keys as typed characters).
INJECTED_CHARS = frozenset("".join(out for out, _ in KEYMAP.values()))

# Spoken name for a single character, so Backspace can announce the symbol it
# removes. A physical Backspace deletes one character, so this is per-character:
# every single-character symbol keeps its own name, and the four pieces that
# only ever occur inside a two-character phoneme (the length mark and the bare
# vowels ɑ ɔ ɜ) are named too. Anything not listed is spoken as itself.
CHAR_NAMES = {out: nm for out, nm in KEYMAP.values() if len(out) == 1}
CHAR_NAMES.update({
	"ː": "long",
	"ɑ": "ah",
	"ɔ": "open o",
	"ɜ": "er",
})


def _normalize(identifier):
	try:
		return inputCore.normalizeGestureIdentifier(identifier)
	except Exception:
		return identifier.lower()


NORMALIZED_KEYMAP = {_normalize(k): v for k, v in KEYMAP.items()}
NORMALIZED_BOUNDARY = frozenset(_normalize(k) for k in BOUNDARY_KEYS)
NORMALIZED_BACKSPACE = frozenset(_normalize(k) for k in BACKSPACE_KEYS)


# ---------------------------------------------------------------------------
# Unicode key injection (SendInput with KEYEVENTF_UNICODE)
# ---------------------------------------------------------------------------

try:
	from ctypes import wintypes as _wt

	_ULONG_PTR = ctypes.c_size_t

	class _MOUSEINPUT(ctypes.Structure):
		_fields_ = (
			("dx", _wt.LONG), ("dy", _wt.LONG), ("mouseData", _wt.DWORD),
			("dwFlags", _wt.DWORD), ("time", _wt.DWORD), ("dwExtraInfo", _ULONG_PTR),
		)

	class _KEYBDINPUT(ctypes.Structure):
		_fields_ = (
			("wVk", _wt.WORD), ("wScan", _wt.WORD), ("dwFlags", _wt.DWORD),
			("time", _wt.DWORD), ("dwExtraInfo", _ULONG_PTR),
		)

	class _HARDWAREINPUT(ctypes.Structure):
		_fields_ = (("uMsg", _wt.DWORD), ("wParamL", _wt.WORD), ("wParamH", _wt.WORD))

	class _INPUTUNION(ctypes.Union):
		_fields_ = (("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT))

	class _INPUT(ctypes.Structure):
		_fields_ = (("type", _wt.DWORD), ("union", _INPUTUNION))

	_user32 = ctypes.windll.user32
	_HAVE_WIN32 = True
except Exception:
	_HAVE_WIN32 = False

_INPUT_KEYBOARD = 1
_KEYEVENTF_UNICODE = 0x0004
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_EXTENDEDKEY = 0x0001

# A held Ctrl or Alt turns an injected character into a menu / command
# accelerator (WM_SYSCHAR) instead of text (WM_CHAR), so a phoneme reached
# with AltGr is spoken but never typed. We release both (all left/right
# variants) immediately before injecting the character. Shift is deliberately
# left alone: it does not corrupt a Unicode key event, and the working
# Shift-vowels prove it. Releasing Alt does NOT let a lone Alt-tap focus the
# menu bar, because NVDA's own gesture machinery has already injected VK_NONE
# while the modifier was held (see keyboardHandler.canModifiersPerformAction),
# which tells the application "something happened" during this Alt press.
_NEUTRALIZE_MODS = (
	(0x11, False),   # VK_CONTROL
	(0xA2, False),   # VK_LCONTROL
	(0xA3, True),    # VK_RCONTROL (extended)
	(0x12, False),   # VK_MENU (Alt)
	(0xA4, False),   # VK_LMENU
	(0xA5, True),    # VK_RMENU / AltGr (extended)
)


def _sendUnicode(text):
	"""Type text into the focused application as Unicode key events, much as
	NVDA's own braille input does, but first releasing any held Ctrl/Alt so the
	character is inserted as text rather than eaten as a menu accelerator.

	The caller sets keyboardHandler.ignoreInjected around this so NVDA's hook
	passes the injected keys (both the modifier releases and the characters) to
	the application without re-processing them as gestures - which would
	re-enter our own bindings (an injection loop) and, crucially, would let
	NVDA drop the held modifier from its own state so the next AltGr symbol no
	longer matched."""
	if not _HAVE_WIN32:
		return False
	events = []
	# Neutralise held Ctrl/Alt first, in the same atomic batch as the character.
	for vk, ext in _NEUTRALIZE_MODS:
		flags = _KEYEVENTF_KEYUP | (_KEYEVENTF_EXTENDEDKEY if ext else 0)
		inp = _INPUT()
		inp.type = _INPUT_KEYBOARD
		inp.union.ki = _KEYBDINPUT(vk, 0, flags, 0, 0)
		events.append(inp)
	for ch in text:
		for flags in (_KEYEVENTF_UNICODE, _KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP):
			inp = _INPUT()
			inp.type = _INPUT_KEYBOARD
			inp.union.ki = _KEYBDINPUT(0, ord(ch), flags, 0, 0)
			events.append(inp)
	n = len(events)
	arr = (_INPUT * n)(*events)
	t0 = time.perf_counter()
	sent = _user32.SendInput(n, arr, ctypes.sizeof(_INPUT))
	dt = (time.perf_counter() - t0) * 1000.0
	# Never include inserted text in diagnostics: it may contain private input.
	log.debug("IPAKB SendInput events=%d sent=%d took=%.1fms" % (n, sent, dt))
	return sent == n


# ---------------------------------------------------------------------------
# The plugin
# ---------------------------------------------------------------------------

class GlobalPlugin(globalPluginHandler.GlobalPlugin):

	scriptCategory = "Accessible Phonetics"

	def __init__(self, *args, **kwargs):
		global _plugin
		super().__init__(*args, **kwargs)
		self._injectionsInFlight = 0
		_plugin = self

	def terminate(self, *args, **kwargs):
		global ACTIVE, _plugin
		ACTIVE = False
		if _plugin is self:
			_plugin = None
		if self._injectionsInFlight:
			self._injectionsInFlight = 0
			keyboardHandler.ignoreInjected = False
		super().terminate(*args, **kwargs)

	# ----- toggle -----

	def _setActive(self, on, announce=True):
		global ACTIVE
		on = bool(on)
		if on == ACTIVE:
			return False
		ACTIVE = on
		if on:
			for ident in KEYMAP:
				self.bindGesture(ident, "phoneticKey")
			for ident in BOUNDARY_KEYS:
				self.bindGesture(ident, "wordBoundary")
			for ident in BACKSPACE_KEYS:
				self.bindGesture(ident, "phoneticBackspace")
		else:
			self.clearGestureBindings()
			self.bindGestures(self.__gestures)
		if announce:
			ui.message("Phonetic keyboard on" if on else "Phonetic keyboard off")
		return True

	def script_togglePhoneticKeyboard(self, gesture):
		self._setActive(not ACTIVE)
	script_togglePhoneticKeyboard.__doc__ = "Toggle the built-in phonetic keyboard"

	# ----- where the keyboard stands aside -----
	# Typing IPA makes no sense in a password field (whose characters NVDA must
	# never speak), in browse mode (where letters are quick navigation and
	# Enter/Space activate links and buttons), or on a control that takes no text
	# (a menu, a button, a list, a read-only box). There the key is handled exactly
	# as if the phonetic keyboard were off.

	@staticmethod
	def _browseModeOf(obj):
		ti = getattr(obj, "treeInterceptor", None)
		if ti and getattr(ti, "isReady", True) and not getattr(ti, "passThrough", False):
			return ti
		return None

	@staticmethod
	def _takesNoText(obj):
		try:
			states = obj.states
			if controlTypes.State.EDITABLE in states:
				return False
			return (obj.role in _NON_TEXT_ROLES
				or (obj.role == controlTypes.Role.EDITABLETEXT and controlTypes.State.READONLY in states))
		except Exception:
			return False

	def _handledNatively(self, gesture):
		if isTypingProtected():
			gesture.send()
			return True
		try:
			focus = api.getFocusObject()
			ti = self._browseModeOf(focus)
		except Exception:
			focus = ti = None
		if ti is None:
			if self._takesNoText(focus):
				gesture.send()
				return True
			return False
		try:
			script = ti.getScript(gesture)
			# Browse mode's own handling of keys that are not commands (NVDA
			# traps them rather than passing letters to the page).
			alternative = getattr(ti, "getAlternativeScript", None)
			if alternative is not None:
				script = alternative(gesture, script)
		except Exception:
			script = None
		if script:
			script(gesture)
		else:
			gesture.send()
		return True

	# ----- key handling -----

	def _lookup(self, gesture):
		for ident in gesture.normalizedIdentifiers:
			hit = NORMALIZED_KEYMAP.get(ident)
			if hit:
				return hit
		return None

	def script_phoneticKey(self, gesture):
		if self._handledNatively(gesture):
			return
		hit = self._lookup(gesture)
		if hit is None:
			gesture.send()
			return
		output, name = hit
		speech.speakMessage(name)
		self._insert(output)
	script_phoneticKey.__doc__ = "Type a phonetic symbol (phonetic keyboard)"

	def _insert(self, output):
		# Make NVDA's keyboard hook ignore the keys we are about to inject, so
		# they reach the application but never re-enter our own gesture
		# bindings (which caused a runaway injection loop). Only injected keys
		# are ignored - real physical keys are unaffected - so holding the flag
		# briefly is harmless. Released after the async hook has consumed them.
		keyboardHandler.ignoreInjected = True
		self._injectionsInFlight += 1
		try:
			if not _sendUnicode(output):
				log.debugWarning("ipaKeyboard: SendInput did not insert all events")
		except Exception as error:
			# Exception messages/tracebacks from application or speech providers
			# can contain the text being processed. Keep only the error type.
			log.error("ipaKeyboard: insertion failed (%s)" % type(error).__name__)
		wx.CallLater(_IGNORE_RELEASE_MS, self._releaseIgnore)

	def _releaseIgnore(self):
		if self._injectionsInFlight > 0:
			self._injectionsInFlight -= 1
		if self._injectionsInFlight == 0:
			keyboardHandler.ignoreInjected = False

	# ----- reading the live document (not a typed-ahead buffer) -----
	# The character Backspace removes, and the word Space/Enter finishes, are
	# read straight from the focused control at the moment they are needed. This
	# is the only thing that stays correct when the caret moves by any means -
	# arrows, control+arrow, Home/End, page keys, the mouse - because it asks the
	# document "what is actually here", instead of tracking what was typed. It is
	# exactly how NVDA's own editableText backspace announcement works.

	@staticmethod
	def _caretInfo():
		"""A TextInfo collapsed at the system caret (raises if unavailable)."""
		return api.getCaretObject().makeTextInfo(textInfos.POSITION_CARET)

	def _charBeforeCaret(self):
		"""The single character immediately left of the caret - exactly what
		Backspace is about to delete. '' when there is nothing there or the
		control cannot be read."""
		try:
			info = self._caretInfo()
			if info.move(textInfos.UNIT_CHARACTER, -1) < 0:
				info.expand(textInfos.UNIT_CHARACTER)
				return (info.text or "").replace("\r\n", "\n")
		except Exception:
			pass
		return ""

	def _isSelection(self):
		"""Whether text is selected, so that Backspace removes all of it."""
		try:
			return not api.getCaretObject().makeTextInfo(textInfos.POSITION_SELECTION).isCollapsed
		except Exception:
			return False

	def _wordBeforeCaret(self):
		"""The run of non-space characters just left of the caret - the word the
		user has finished typing. '' if nothing/unreadable."""
		try:
			info = self._caretInfo()
			line = info.copy()
			line.expand(textInfos.UNIT_LINE)
			line.setEndPoint(info, "endToEnd")
			text = line.text or ""
		except Exception:
			return ""
		i = len(text)
		while i > 0 and not text[i - 1].isspace():
			i -= 1
		return text[i:]

	def script_wordBoundary(self, gesture):
		# Space and Enter finish a word: read it from the document and play it.
		global _spaceWordPlayed
		_spaceWordPlayed = False
		if self._handledNatively(gesture):
			return
		word = self._wordBeforeCaret()
		gesture.send()
		if word.strip():
			try:
				_spaceWordPlayed = bool(ipaPlayback.speakIpaFluent(word))
			except Exception as error:
				log.debugWarning("ipaKeyboard: word playback failed (%s)" % type(error).__name__)
	script_wordBoundary.__doc__ = "End of word: play the typed transcription (phonetic keyboard)"

	def script_phoneticBackspace(self, gesture):
		# Name whatever Backspace actually removes, read at the instant of
		# deletion - correct even after arrowing anywhere in the text.
		if self._handledNatively(gesture):
			return
		selection = self._isSelection()
		ch = "" if selection else self._charBeforeCaret()
		gesture.send()
		if selection:
			speech.speakMessage("selection deleted")
		elif ch == " ":
			speech.speakMessage("space")
		elif ch in ("\n", "\r"):
			speech.speakMessage("new line")
		elif ch in CHAR_NAMES:
			speech.speakMessage(CHAR_NAMES[ch])
		elif ch:
			# Spelled, because speaking a lone full stop or tab can come out silent.
			speech.speakSpelling(ch)
	script_phoneticBackspace.__doc__ = "Backspace (phonetic keyboard)"

	__gestures = {
		"kb:NVDA+alt+i": "togglePhoneticKeyboard",
	}
