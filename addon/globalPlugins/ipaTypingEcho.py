# -*- coding: utf-8 -*-
# Fallback symbol feedback for the Accessible Phonetics built-in keyboard.
# Part of the Accessible Phonetics project.
#
# When an IPA phoneme is typed, this speaks its clean spoken NAME as one phrase
# (e.g. Shift+A -> "long ah"), instead of NVDA's per-character echo which mangles
# the two-character phonemes.
#
# ipaKeyboard.ACTIVE is the only input-mode signal. The built-in keyboard
# owns its symbol names and word playback while on. This fallback suppresses
# duplicate echo for its injected characters and passes unbound keys through.
# While off, ordinary ASCII typing always uses NVDA's normal feedback. IPA
# symbols from other input methods can still receive their spoken names;
# Windows keyboard-language identifiers never activate phonetic behavior.

import globalPluginHandler
import speech
import ui
import wx
import ctypes
from logHandler import log
from globalPlugins import ipaKeyboard

# Clean spoken names, tuned for typing feedback.
PHONEME_NAMES = {
	# --- two-character phonemes ---
	"tʃ": "ch sound",
	"dʒ": "j, the jam sound",
	"iː": "long e",
	"ɑː": "long ah",
	"ɔː": "long aw",
	"uː": "long oo",
	"ɜː": "long er",
	"eɪ": "ay sound",
	"aɪ": "eye sound",
	"ɔɪ": "oy sound",
	"aʊ": "ow sound",
	"əʊ": "oh sound",
	"ɪə": "ear sound",
	"eə": "air sound",
	"ʊə": "oor sound",
	# --- single-character phonemes ---
	"ŋ": "eng",
	"θ": "theta",
	"ð": "eth",
	"ʃ": "esh",
	"ʒ": "ezh",
	"ɪ": "short i",
	"æ": "ash",
	"ɒ": "short o",
	"ɔ": "open o",
	"ʊ": "short oo",
	"ʌ": "short u",
	"ɜ": "er",
	"ə": "schwa",
	"ɑ": "ah",
	"ˈ": "primary stress",
	"ˌ": "secondary stress",
	"ː": "long",
	"ɡ": "g",
	"ɹ": "r",
	# General American symbols
	"ɛ": "epsilon",
	"oʊ": "oh sound",
	"ɝ": "stressed schwar",
	"ɚ": "schwar",
	"ɾ": "flap",
	"ʔ": "glottal stop",
	"ʍ": "voiceless w",
	"̩": "syllabic",
}

# Characters that can be the FIRST character of a two-character phoneme.
# ("o" can begin the American oʊ.)
FIRST_ELEMENTS = frozenset("tduieao" "ɑɔɜəɪʊ")

# Wait briefly for another input method to deliver the second IPA character.
# The built-in keyboard supplies its own feedback without this delay.
BURST_MS = 50

# Rescue key support: switching input languages can, rarely, wedge the OS
# keyboard state with a phantom held-down modifier (the release half of the
# switching hotkey gets lost in the NVDA/Keyman hook collision). Injecting a
# key-up for every modifier clears the phantom; injecting a key-up for a key
# that is not actually down is harmless.
KEYEVENTF_KEYUP = 0x0002
MODIFIER_VKS = (
	0x10, 0xA0, 0xA1,   # Shift, left Shift, right Shift
	0x11, 0xA2, 0xA3,   # Ctrl, left Ctrl, right Ctrl
	0x12, 0xA4, 0xA5,   # Alt, left Alt, right Alt
	0x5B, 0x5C,         # left Windows, right Windows
)

_user32 = ctypes.windll.user32


class GlobalPlugin(globalPluginHandler.GlobalPlugin):

	scriptCategory = "Accessible Phonetics"

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self._pending = None          # a first-element char awaiting a completer
		self._pendingEchoed = False   # was that char already echoed by NVDA?
		self._timer = None

	def terminate(self, *args, **kwargs):
		self._discardPending()
		super().terminate(*args, **kwargs)

	def script_releaseModifiers(self, gesture):
		try:
			for vk in MODIFIER_VKS:
				_user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
			ui.message("Stuck modifier keys released.")
		except Exception as error:
			log.error("ipaTypingEcho: could not release modifiers (%s)" % type(error).__name__)
	script_releaseModifiers.__doc__ = (
		"Release stuck modifier keys (rescue key if the keyboard wedges after "
		"switching input languages)")

	# U for unstick. Not NVDA+Alt+K: since 2026.2 that is NVDA's own braille
	# automatic scroll.
	__gestures = {
		"kb:NVDA+alt+u": "releaseModifiers",
	}

	def _cancelTimer(self):
		if self._timer is not None:
			try:
				self._timer.Stop()
			except Exception:
				pass
			self._timer = None

	def _discardPending(self):
		self._cancelTimer()
		self._pending = None
		self._pendingEchoed = False

	def _speak(self, text):
		# Queue the name WITHOUT cancelling current speech, so successive phonemes
		# play in order instead of cutting one another off. (A stress mark typed
		# just before the next key must still be heard.)
		speech.speakMessage(text)

	def _resolvePending(self):
		"""The held first-element did not combine into a two-character phoneme."""
		self._cancelTimer()
		ch, echoed = self._pending, self._pendingEchoed
		self._pending = None
		self._pendingEchoed = False
		if ch is None or echoed or getattr(ipaKeyboard, "ACTIVE", False):
			return
		# It was held silently, so voice it now.
		name = PHONEME_NAMES.get(ch)
		if name:
			self._speak(name)          # non-ASCII phoneme used alone (e.g. schwa)
		elif ord(ch) < 128:
			self._speak(ch)            # plain letter used alone (t, d, e ...)

	def _onTimer(self):
		self._timer = None
		self._resolvePending()

	def event_typedCharacter(self, obj, nextHandler, ch=None):
		try:
			if not ch:
				self._resolvePending()
				nextHandler()
				return
			if len(ch) > 1:
				# Some input paths (Microsoft Word's most prominently) deliver
				# a keystroke's whole output as ONE multi-character event, so
				# a two-character phoneme like ɑː arrives glued together. Feed
				# it through character by character - the pending mechanism
				# then coalesces pairs exactly as if they had arrived
				# separately. The original handler is passed on at most once,
				# to whichever character first wants it.
				passedOn = []
				def once():
					if not passedOn:
						passedOn.append(True)
						nextHandler()
				for c in ch:
					self._handle(once, c)
				return
			self._handle(nextHandler, ch)
		except Exception as error:
			# Provider exception messages can contain typed/document text.
			log.debugWarning("ipaTypingEcho: unexpected error (%s)" % type(error).__name__)
			try:
				nextHandler()
			except Exception:
				pass

	def _handle(self, nextHandler, ch):
		# Password fields: NVDA's own echo, which never names the characters.
		if ipaKeyboard.isTypingProtected():
			self._discardPending()
			nextHandler()
			return

		# While the built-in phonetic keyboard is active, IT owns all typing
		# speech and word playback. Suppress this module entirely for the
		# characters it injects (prevents double echo when NVDA reports
		# injected keys as typed characters); everything else - digits,
		# punctuation, control keys from real unbound keys - echoes normally.
		if getattr(ipaKeyboard, "ACTIVE", False):
			self._discardPending()
			if ch in ipaKeyboard.INJECTED_CHARS:
				return
			if ch == " " and ipaKeyboard.takeSpaceWordPlayed():
				# The word was just played: NVDA need not say "space" after it, or
				# say a word of its own later from an unbound letter in it.
				speech.clearTypedWordBuffer()
				return
			nextHandler()
			return

		code = ord(ch)

		# Word completion and Backspace belong to ipaKeyboard while on.
		# With it off, these keys only finish pending symbol-name feedback.
		if code in (0x20, 0x0D, 0x0A, 0x08):
			self._resolvePending()
			nextHandler()
			return

		# 1) Complete a pending two-character phoneme.
		if self._pending is not None:
			name = PHONEME_NAMES.get(self._pending + ch)
			if name is not None:
				self._cancelTimer()
				self._pending = None
				self._pendingEchoed = False
				self._speak(name)      # second char suppressed
				return
			self._resolvePending()

		# A character that may START a two-character phoneme -> hold briefly.
		if ch in FIRST_ELEMENTS:
			isAscii = ord(ch) < 128
			self._pending = ch
			if isAscii:
				# Ordinary typing: echo the plain letter immediately, untouched.
				self._pendingEchoed = True
				nextHandler()
			else:
				# Hold only non-ASCII IPA elements silently.
				self._pendingEchoed = False
			self._cancelTimer()
			self._timer = wx.CallLater(BURST_MS, self._onTimer)
			return

		# A standalone non-ASCII phoneme -> name it now.
		if ord(ch) >= 128:
			name = PHONEME_NAMES.get(ch)
			if name is not None:
				self._speak(name)
				return

		# Anything else, including plain j: normal echo.
		nextHandler()
