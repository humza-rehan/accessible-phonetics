"""Keyboard/typing regressions, with isolated NVDA and Windows substitutes.

Run with ``python -m unittest discover -s test -p test_keyboard_regressions.py``.
No Windows key events are sent and no running NVDA session is changed.
"""

import ast
import ctypes
import importlib.util
from pathlib import Path
import re
import sys
import types
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


class FakeFunction:
	def __init__(self, action):
		self.action = action


	def __call__(self, *args):
		return self.action(*args)


class FakeTimer:
	def __init__(self, delay, callback, *args):
		self.callback = callback
		self.args = args
		self.stopped = False


	def Stop(self):
		self.stopped = True


class BasePlugin:
	def __init__(self, *args, **kwargs):
		self.bound = {}

	def terminate(self, *args, **kwargs):
		pass

	def bindGesture(self, identifier, script):
		self.bound[identifier] = script

	def bindGestures(self, gestures):
		self.bound.update(gestures)

	def clearGestureBindings(self):
		self.bound = {}


class KeyboardRegressions(unittest.TestCase):
	def setUp(self):
		self.spoken = []
		self.played = []
		self.logs = []
		self.defaultEcho = []
		self.timers = []
		self.user32 = types.SimpleNamespace(
			GetForegroundWindow=FakeFunction(lambda: 1),
			GetWindowThreadProcessId=FakeFunction(lambda *args: 1),
			GetKeyboardLayout=FakeFunction(lambda thread: 0x0409),
			keybd_event=FakeFunction(lambda *args: None),
			SendInput=FakeFunction(lambda count, events, size: count),
		)
		log = types.SimpleNamespace(**{
			level: self.logMethod(level)
			for level in ("info", "debug", "debugWarning", "error")
		})
		package = types.ModuleType("globalPlugins")
		package.__path__ = []
		self.playback = types.ModuleType("globalPlugins.ipaPlayback")
		self.playback.speakIpaFluent = self.played.append
		package.ipaPlayback = self.playback
		stubs = {
			"globalPlugins": package,
			"globalPlugins.ipaPlayback": self.playback,
			"globalPluginHandler": types.SimpleNamespace(GlobalPlugin=BasePlugin),
			"speech": types.SimpleNamespace(
				speakMessage=self.spoken.append,
				speakSpelling=lambda ch: self.spoken.append("spelled " + repr(ch)),
				clearTypedWordBuffer=lambda: self.spoken.append("buffer cleared"),
			),
			"controlTypes": types.SimpleNamespace(
				Role=types.SimpleNamespace(**{name: name.lower() for name in (
					"MENU", "MENUITEM", "BUTTON", "LIST", "LISTITEM", "COMBOBOX", "LINK",
					"EDITABLETEXT", "PANE", "DOCUMENT", "UNKNOWN", "TABLECELL",
				)}),
				State=types.SimpleNamespace(EDITABLE="editable", READONLY="readonly"),
			),
			"synthDriverHandler": types.SimpleNamespace(),
			"ui": types.SimpleNamespace(message=self.spoken.append),
			"wx": types.SimpleNamespace(CallLater=self.callLater),
			"logHandler": types.SimpleNamespace(log=log),
			"api": types.SimpleNamespace(),
			"inputCore": types.SimpleNamespace(normalizeGestureIdentifier=str.lower),
			"keyboardHandler": types.SimpleNamespace(ignoreInjected=False),
			"textInfos": types.SimpleNamespace(
				POSITION_CARET="caret", POSITION_SELECTION="selection",
				UNIT_CHARACTER="character", UNIT_LINE="line",
			),
		}
		with patch.dict(sys.modules, stubs), patch.object(
			ctypes, "windll", types.SimpleNamespace(user32=self.user32), create=True,
		):
			for name in ("ipaKeyboard", "ipaTypingEcho"):
				spec = importlib.util.spec_from_file_location(
					"globalPlugins." + name,
					ROOT / "addon" / "globalPlugins" / (name + ".py"),
				)
				module = importlib.util.module_from_spec(spec)
				sys.modules[spec.name] = module
				setattr(package, name, module)
				spec.loader.exec_module(module)
		self.keyboard = package.ipaKeyboard
		self.echo = package.ipaTypingEcho

	def logMethod(self, level):
		return lambda *args, **kwargs: self.logs.append((level, args, kwargs))

	def callLater(self, delay, callback, *args):
		timer = FakeTimer(delay, callback, *args)
		self.timers.append(timer)
		return timer

	def typeText(self, plugin, text):
		for ch in text:
			plugin.event_typedCharacter(
				types.SimpleNamespace(),
				lambda ch=ch: self.defaultEcho.append(ch), ch=ch,
			)

	@staticmethod
	def failWithPrivateText(*args):
		raise RuntimeError("PRIVATE document and typed text: ʃɪp")

	def test_unbound_keys_keep_normal_echo_in_integrated_mode(self):
		self.keyboard.ACTIVE = True
		plugin = self.echo.GlobalPlugin()
		# c/q/x have no plain key binding; neither do these unrelated Unicode
		# letters, digits or punctuation. All must retain NVDA's own echo.
		unbound = "cqxCQXé漢ɡɹ1!?"
		self.typeText(plugin, unbound)
		self.assertEqual(self.defaultEcho, list(unbound))
		self.assertEqual(self.spoken, [])
		self.assertEqual(self.logs, [])

	def test_injected_outputs_have_exactly_one_owner_for_speech(self):
		self.keyboard.ACTIVE = True
		keyboard = self.keyboard.GlobalPlugin()
		echo = self.echo.GlobalPlugin()
		inserted = []
		keyboard._insert = inserted.append
		for identifier, (output, name) in self.keyboard.KEYMAP.items():
			with self.subTest(identifier=identifier):
				self.spoken.clear()
				self.defaultEcho.clear()
				keyboard.script_phoneticKey(types.SimpleNamespace(
					normalizedIdentifiers=[identifier],
					send=lambda: self.fail("A mapped key must be inserted by the keyboard"),
				))
				# Both single-output events (Word) and character-at-a-time
				# events must avoid a second echo after keyboard speech.
				echo.event_typedCharacter(None, lambda: self.defaultEcho.append(output), ch=output)
				self.typeText(echo, output)
				self.assertEqual(self.spoken, [name])
				self.assertEqual(self.defaultEcho, [])
				self.assertEqual(inserted[-1], output)
		self.assertEqual(self.logs, [])

	def test_ordinary_typing_and_spoken_names_are_never_logged(self):
		plugin = self.echo.GlobalPlugin()
		self.typeText(plugin, "private document text ʃɪp ")
		plugin._speak("private speech text")
		self.assertEqual(self.logs, [])
		self.assertTrue(self.defaultEcho)

	def test_document_words_and_backspace_contents_are_never_logged(self):
		plugin = self.keyboard.GlobalPlugin()
		plugin._wordBeforeCaret = lambda: "PRIVATE ʃɪp"
		plugin._charBeforeCaret = lambda: "ɳ"
		gesture = types.SimpleNamespace(send=lambda: None)
		plugin.script_wordBoundary(gesture)
		plugin.script_phoneticBackspace(gesture)
		self.assertEqual(self.played, ["PRIVATE ʃɪp"])
		self.assertEqual(self.spoken, ["spelled 'ɳ'"])
		self.assertEqual(self.logs, [])

	def test_send_input_logs_only_counts_and_timing(self):
		# _user32 is a fake; this exercises the real event construction without
		# calling Windows or sending input to the focused application.
		self.assertTrue(self.keyboard._sendUnicode("PRIVATE ʃɪp"))
		self.assertEqual(len(self.logs), 1)
		level, args, kwargs = self.logs[0]
		self.assertEqual(level, "debug")
		self.assertRegex(args[0], r"^IPAKB SendInput events=\d+ sent=\d+ took=\d+\.\dms$")
		self.assertEqual(kwargs, {})

	def test_failed_insertion_does_not_log_output(self):
		plugin = self.keyboard.GlobalPlugin()
		with patch.object(self.keyboard, "_sendUnicode", return_value=False):
			plugin._insert("PRIVATE ʃɪp")
		self.assertEqual(self.logs, [(
			"debugWarning", ("ipaKeyboard: SendInput did not insert all events",), {},
		)])

	def test_exception_logs_exclude_messages_and_tracebacks(self):
		keyboard = self.keyboard.GlobalPlugin()
		with patch.object(self.keyboard, "_sendUnicode", side_effect=self.failWithPrivateText):
			keyboard._insert("PRIVATE ʃɪp")
		keyboard._wordBeforeCaret = lambda: "PRIVATE ʃɪp"
		self.playback.speakIpaFluent = self.failWithPrivateText
		keyboard.script_wordBoundary(types.SimpleNamespace(send=lambda: None))
		echo = self.echo.GlobalPlugin()
		echo._handle = self.failWithPrivateText
		echo.event_typedCharacter(None, lambda: None, ch="PRIVATE ʃɪp")
		self.user32.keybd_event.action = self.failWithPrivateText
		echo.script_releaseModifiers(None)
		self.assertEqual(self.logs, [
			("error", ("ipaKeyboard: insertion failed (RuntimeError)",), {}),
			("debugWarning", ("ipaKeyboard: word playback failed (RuntimeError)",), {}),
			("debugWarning", ("ipaTypingEcho: unexpected error (RuntimeError)",), {}),
			("error", ("ipaTypingEcho: could not release modifiers (RuntimeError)",), {}),
		])

	def test_yes_and_jam_labels_are_distinct_and_ordinary_j_is_unchanged(self):
		for identifier in ("kb:y", "kb:shift+y"):
			self.assertEqual(self.keyboard.KEYMAP[identifier], ("j", "y, the yes sound"))
		for identifier in ("kb:j", "kb:shift+j"):
			self.assertEqual(self.keyboard.KEYMAP[identifier], ("dʒ", "j, the jam sound"))
		self.assertEqual(self.keyboard.CHAR_NAMES["j"], "y, the yes sound")
		plugin = self.echo.GlobalPlugin()
		self.typeText(plugin, "j")
		self.assertEqual(self.defaultEcho, ["j"])
		self.assertEqual(self.spoken, [])
		self.typeText(plugin, "dʒ")
		self.assertEqual(self.spoken, ["j, the jam sound"])

	def test_weak_vowel_keys_type_plain_letters_under_their_own_names(self):
		for key, output, name in (("i", "i", "happy vowel"), ("u", "u", "thank you vowel")):
			with self.subTest(key=key):
				for modifiers in ("control+alt+", "alt+"):
					self.assertEqual(self.keyboard.KEYMAP["kb:" + modifiers + key], (output, name))
				self.assertEqual(self.keyboard.CHAR_NAMES[output], name)
				self.assertIn(output, self.keyboard.INJECTED_CHARS)
		# The neighbouring vowels keep their keys.
		self.assertEqual(self.keyboard.KEYMAP["kb:i"], ("ɪ", "short i"))
		self.assertEqual(self.keyboard.KEYMAP["kb:u"], ("ʌ", "short u"))
		self.assertEqual(self.keyboard.KEYMAP["kb:shift+e"], ("iː", "long e"))
		self.assertEqual(self.keyboard.KEYMAP["kb:shift+u"], ("uː", "long oo"))

	def test_weak_vowel_keys_speak_their_names_and_type_their_letters(self):
		plugin = self.keyboard.GlobalPlugin()
		sent = []
		for identifier, output, name in (("kb:control+alt+i", "i", "happy vowel"),
				("kb:alt+u", "u", "thank you vowel")):
			with self.subTest(identifier=identifier), patch.object(
					self.keyboard, "_sendUnicode", side_effect=sent.append), patch.object(
					self.keyboard, "api", types.SimpleNamespace(
						isTypingProtected=lambda: False,
						getFocusObject=lambda: types.SimpleNamespace(treeInterceptor=None))):
				plugin.script_phoneticKey(types.SimpleNamespace(
					normalizedIdentifiers=[identifier], send=self.fail))
				self.assertEqual(sent[-1], output)
				self.assertEqual(self.spoken[-1], name)

	def test_every_key_the_trainer_teaches_is_on_the_keyboard_under_the_same_name(self):
		data = types.SimpleNamespace()
		exec((ROOT / "addon/globalPlugins/ipaTrainer/data.py").read_text(encoding="utf-8"), data.__dict__)
		typed = dict(self.keyboard.KEYMAP.values())
		for symbol, name, _key, _examples in data.ALL_KEYS + data.GA_KEYS:
			with self.subTest(symbol=symbol):
				self.assertEqual(typed[symbol], name)
		self.assertEqual({entry[0] for entry in data.ALL_KEYS + data.GA_KEYS}, set(typed))

	def test_playback_speaks_symbols_by_the_keyboards_own_names(self):
		tree = ast.parse((ROOT / "addon/globalPlugins/ipaPlayback.py").read_text(encoding="utf-8"))
		names = next(ast.literal_eval(node.value) for node in tree.body
			if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "SYMBOL_NAMES")
		known = dict(self.echo.PHONEME_NAMES)
		known.update(self.keyboard.KEYMAP.values())
		known.update(self.keyboard.CHAR_NAMES)
		for symbol, name in names.items():
			with self.subTest(symbol=symbol):
				self.assertEqual(known[symbol], name)

	def test_normal_typing_never_depends_on_windows_layout_number(self):
		for langid in (0x0409, 0x2000, 0x2409, 0x4009, 0xFFFF, 0x40090409):
			with self.subTest(langid=hex(langid)):
				queries = []
				def layout(thread):
					queries.append(thread)
					return langid
				self.user32.GetKeyboardLayout.action = layout
				self.spoken.clear()
				self.defaultEcho.clear()
				self.played.clear()
				plugin = self.echo.GlobalPlugin()
				text = "jam time tea zoo \r\n\b"
				self.typeText(plugin, text)
				self.assertEqual(self.defaultEcho, list(text))
				self.assertEqual(self.spoken, [])
				self.assertEqual(self.played, [])
				self.assertEqual(queries, [])
				self.assertFalse(hasattr(plugin, "_wordBuffer"))

	def test_every_printable_ascii_character_keeps_normal_feedback_with_mode_off(self):
		plugin = self.echo.GlobalPlugin()
		text = "".join(chr(code) for code in range(32, 127)) + " "
		self.typeText(plugin, text)
		self.assertEqual(self.defaultEcho, list(text))
		self.assertEqual(self.spoken, [])
		self.assertEqual(self.played, [])

	def test_external_ipa_symbol_names_still_work_without_enabling_phonetic_mode(self):
		plugin = self.echo.GlobalPlugin()
		self.typeText(plugin, "ʃtʃdʒoʊiː")
		self.assertEqual(self.spoken, ["esh", "ch sound", "j, the jam sound", "oh sound", "long e"])
		# The first ASCII element of externally supplied pairs keeps its
		# immediate normal echo, just as before. It never starts word playback.
		self.assertEqual(self.defaultEcho, ["t", "d", "o", "i"])
		self.assertEqual(self.played, [])
		self.assertFalse(self.keyboard.ACTIVE)

	def test_builtin_toggle_is_the_only_mode_switch_and_retains_its_own_feedback(self):
		keyboard = self.keyboard.GlobalPlugin()
		echo = self.echo.GlobalPlugin()
		keyboard._insert = lambda text: None
		keyboard.script_togglePhoneticKeyboard(None)
		self.assertTrue(self.keyboard.ACTIVE)
		self.spoken.clear()
		keyboard.script_phoneticKey(types.SimpleNamespace(normalizedIdentifiers=["kb:y"]))
		self.typeText(echo, "j")
		self.assertEqual(self.spoken, ["y, the yes sound"])
		self.assertEqual(self.defaultEcho, [])
		keyboard.script_togglePhoneticKeyboard(None)
		self.assertFalse(self.keyboard.ACTIVE)
		self.spoken.clear()
		self.typeText(echo, "jam ")
		self.assertEqual(self.defaultEcho, list("jam "))
		self.assertEqual(self.spoken, [])
		self.assertEqual(self.played, [])

	# ----- where the phonetic keyboard stands aside -----

	def gesture(self, identifier, log):
		return types.SimpleNamespace(
			normalizedIdentifiers=[identifier], isCharacter=True,
			send=lambda: log.append(("sent", identifier)))

	def test_password_fields_get_plain_keys_and_no_names(self):
		self.keyboard.api.isTypingProtected = lambda: True
		self.keyboard.ACTIVE = True
		keyboard = self.keyboard.GlobalPlugin()
		inserted, log = [], []
		keyboard._insert = inserted.append
		keyboard._wordBeforeCaret = lambda: self.fail("a password must not be read")
		keyboard._charBeforeCaret = lambda: self.fail("a password must not be read")
		for identifier in ("kb:s", "kb:shift+a", "kb:control+alt+s", "kb:space", "kb:backspace"):
			script = {"kb:space": keyboard.script_wordBoundary,
			          "kb:backspace": keyboard.script_phoneticBackspace}.get(
				identifier, keyboard.script_phoneticKey)
			script(self.gesture(identifier, log))
		self.assertEqual([i for _s, i in log],
		                 ["kb:s", "kb:shift+a", "kb:control+alt+s", "kb:space", "kb:backspace"])
		self.assertEqual((inserted, self.spoken, self.played), ([], [], []))
		# The echo hands every typed character to NVDA, which says "star".
		echo = self.echo.GlobalPlugin()
		self.typeText(echo, "sʃɪp")
		self.keyboard.ACTIVE = False
		self.typeText(echo, "ʃtʃ")
		self.assertEqual(self.defaultEcho, list("sʃɪpʃtʃ"))
		self.assertEqual(self.spoken, [])

	def test_controls_that_take_no_text_keep_their_own_keys(self):
		keyboard = self.keyboard.GlobalPlugin()
		inserted = []
		keyboard._insert = inserted.append
		keyboard._wordBeforeCaret = lambda: self.fail("nothing to read here")
		keyboard._charBeforeCaret = lambda: self.fail("nothing to read here")
		for role in ("menuitem", "button", "listitem", "link", "combobox"):
			with self.subTest(role=role):
				self.keyboard.api.getFocusObject = lambda: types.SimpleNamespace(
					treeInterceptor=None, role=role, states=set())
				log = []
				for identifier, script in (("kb:y", keyboard.script_phoneticKey),
						("kb:a", keyboard.script_phoneticKey),
						("kb:control+alt+s", keyboard.script_phoneticKey),
						("kb:enter", keyboard.script_wordBoundary),
						("kb:backspace", keyboard.script_phoneticBackspace)):
					script(self.gesture(identifier, log))
				self.assertEqual([i for _s, i in log],
					["kb:y", "kb:a", "kb:control+alt+s", "kb:enter", "kb:backspace"])
				self.assertEqual((inserted, self.spoken, self.played), ([], [], []))

	def test_no_add_on_key_takes_a_command_from_nvda(self):
		# NVDA's own NVDA+Alt commands in 2026.3, from its globalCommands. A global
		# plugin wins over them without a word, so a new key must stay off this list.
		nvda = {"downarrow", "end", "home", "j", "k", "l", "leftarrow", "m", "r", "rightarrow",
			"s", "t", "tab", "uparrow"}
		source = "".join(path.read_text(encoding="utf-8")
			for path in (ROOT / "addon/globalPlugins").rglob("*.py"))
		ours = {key.lower() for key in re.findall(r'"kb:NVDA\+alt\+(\w+)"', source)}
		self.assertEqual(ours, {"a", "f", "i", "p", "u"})
		self.assertEqual(ours & nvda, set())

	def test_a_read_only_box_keeps_its_own_keys(self):
		# Such as the contact details in the donation window, which can appear mid-word.
		keyboard = self.keyboard.GlobalPlugin()
		inserted = []
		keyboard._insert = inserted.append
		keyboard._wordBeforeCaret = lambda: self.fail("a read-only box is not a transcription")
		keyboard._charBeforeCaret = lambda: self.fail("nothing can be deleted here")
		self.keyboard.api.getFocusObject = lambda: types.SimpleNamespace(
			treeInterceptor=None, role="editabletext", states={"readonly"})
		log = []
		for identifier, script in (("kb:a", keyboard.script_phoneticKey),
				("kb:space", keyboard.script_wordBoundary),
				("kb:backspace", keyboard.script_phoneticBackspace)):
			script(self.gesture(identifier, log))
		self.assertEqual([i for _s, i in log], ["kb:a", "kb:space", "kb:backspace"])
		self.assertEqual((inserted, self.spoken, self.played), ([], [], []))

	def test_the_keyboard_still_types_wherever_text_can_go(self):
		keyboard = self.keyboard.GlobalPlugin()
		for role, states in (("editabletext", set()), ("document", set()), ("pane", set()), ("unknown", set()),
				("tablecell", set()), ("combobox", {"editable"}), ("editabletext", {"editable", "readonly"}),
				("document", {"readonly"})):
			with self.subTest(role=role, states=states):
				self.keyboard.api.getFocusObject = lambda: types.SimpleNamespace(
					treeInterceptor=None, role=role, states=states)
				inserted = []
				keyboard._insert = inserted.append
				log = []
				keyboard.script_phoneticKey(self.gesture("kb:a", log))
				self.assertEqual((log, inserted), ([], ["æ"]))

	def test_backspace_over_a_selection_says_so_instead_of_naming_one_symbol(self):
		keyboard = self.keyboard.GlobalPlugin()
		keyboard._charBeforeCaret = lambda: self.fail("the selection goes, not one symbol")
		info = types.SimpleNamespace(isCollapsed=False)
		self.keyboard.api.getCaretObject = lambda: types.SimpleNamespace(makeTextInfo=lambda position: info)
		log = []
		keyboard.script_phoneticBackspace(self.gesture("kb:backspace", log))
		self.assertEqual(log, [("sent", "kb:backspace")])
		self.assertEqual(self.spoken, ["selection deleted"])
		# No selection: the symbol is named as ever.
		self.spoken.clear()
		info.isCollapsed = True
		keyboard._charBeforeCaret = lambda: "ʃ"
		keyboard.script_phoneticBackspace(self.gesture("kb:backspace", log))
		self.assertEqual(self.spoken, ["esh"])

	def test_backspace_spells_what_has_no_symbol_name(self):
		keyboard = self.keyboard.GlobalPlugin()
		for ch, expected in ((".", "spelled '.'"), ("\t", "spelled '\\t'"), ("a", "spelled 'a'"), ("c", "spelled 'c'"),
				(" ", "space"), ("\n", "new line"), ("ʃ", "esh"), ("p", "p"), ("i", "happy vowel")):
			with self.subTest(ch=ch):
				self.spoken.clear()
				keyboard._charBeforeCaret = lambda: ch
				keyboard.script_phoneticBackspace(self.gesture("kb:backspace", []))
				self.assertEqual(self.spoken, [expected])

	def test_space_after_a_played_word_is_not_also_announced(self):
		keyboard = self.keyboard.GlobalPlugin()
		keyboard._wordBeforeCaret = lambda: "ʃɪp"
		self.playback.speakIpaFluent = lambda word: True
		echo = self.echo.GlobalPlugin()
		self.keyboard.ACTIVE = True
		keyboard.script_wordBoundary(self.gesture("kb:space", []))
		self.typeText(echo, " ")
		self.assertEqual(self.defaultEcho, [])
		self.assertEqual(self.spoken, ["buffer cleared"])
		# Only once: the next Space, with no word before it, is an ordinary space.
		keyboard._wordBeforeCaret = lambda: ""
		keyboard.script_wordBoundary(self.gesture("kb:space", []))
		self.typeText(echo, " ")
		self.assertEqual(self.defaultEcho, [" "])
		# A word that could not be played leaves the normal echo too.
		self.defaultEcho.clear()
		keyboard._wordBeforeCaret = lambda: "ʃɪp"
		self.playback.speakIpaFluent = lambda word: False
		keyboard.script_wordBoundary(self.gesture("kb:space", []))
		self.typeText(echo, " ")
		self.assertEqual(self.defaultEcho, [" "])

	def test_browse_mode_keys_keep_their_browse_mode_meaning(self):
		ran, log = [], []
		def quickNav(gesture):
			ran.append(("heading", gesture.normalizedIdentifiers[0]))
		def activate(gesture):
			ran.append(("activate", gesture.normalizedIdentifiers[0]))
		def trap(gesture):
			ran.append(("trapped", gesture.normalizedIdentifiers[0]))
		scripts = {"kb:h": quickNav, "kb:enter": activate, "kb:space": activate}
		document = types.SimpleNamespace(
			isReady=True, passThrough=False,
			getScript=lambda g: scripts.get(g.normalizedIdentifiers[0]),
			getAlternativeScript=lambda g, script: script or (trap if g.isCharacter else None))
		self.keyboard.api.getFocusObject = lambda: types.SimpleNamespace(treeInterceptor=document)
		self.keyboard.ACTIVE = True
		keyboard = self.keyboard.GlobalPlugin()
		inserted = []
		keyboard._insert = inserted.append
		keyboard._wordBeforeCaret = lambda: self.fail("browse mode is not typing")
		keyboard.script_phoneticKey(self.gesture("kb:h", log))
		keyboard.script_phoneticKey(self.gesture("kb:y", log))
		keyboard.script_wordBoundary(self.gesture("kb:enter", log))
		keyboard.script_wordBoundary(self.gesture("kb:space", log))
		backspace = self.gesture("kb:backspace", log)
		backspace.isCharacter = False
		keyboard.script_phoneticBackspace(backspace)
		self.assertEqual(ran, [("heading", "kb:h"), ("trapped", "kb:y"),
		                       ("activate", "kb:enter"), ("activate", "kb:space")])
		self.assertEqual(log, [("sent", "kb:backspace")])
		self.assertEqual((inserted, self.spoken, self.played), ([], [], []))
		# Focus mode (an edit field on the page): the phonetic keyboard types.
		document.passThrough = True
		keyboard.script_phoneticKey(self.gesture("kb:a", log))
		self.assertEqual((inserted, self.spoken), (["æ"], ["ash"]))

	def test_trainer_can_switch_the_keyboard_silently(self):
		self.assertFalse(self.keyboard.setActive(True))   # no keyboard plugin running
		keyboard = self.keyboard.GlobalPlugin()
		self.assertTrue(self.keyboard.setActive(True, announce=False))
		self.assertTrue(self.keyboard.ACTIVE)
		self.assertEqual(keyboard.bound["kb:control+alt+s"], "phoneticKey")
		self.assertEqual(keyboard.bound["kb:space"], "wordBoundary")
		self.assertFalse(self.keyboard.setActive(True, announce=False))   # already on
		self.assertTrue(self.keyboard.setActive(False, announce=False))
		self.assertFalse(self.keyboard.ACTIVE)
		self.assertEqual(keyboard.bound, {"kb:NVDA+alt+i": "togglePhoneticKeyboard"})
		self.assertEqual(self.spoken, [])
		keyboard.script_togglePhoneticKeyboard(None)   # the hotkey still announces
		self.assertEqual(self.spoken, ["Phonetic keyboard on"])
		keyboard.terminate()
		self.assertFalse(self.keyboard.ACTIVE)
		self.assertFalse(self.keyboard.setActive(True))
		self.assertEqual(keyboard.scriptCategory, "Accessible Phonetics")

	def test_pending_external_symbol_does_not_speak_after_builtin_mode_takes_over(self):
		for resolve in ("timer", "empty event", "mapped event"):
			with self.subTest(resolve=resolve):
				self.keyboard.ACTIVE = False
				self.spoken.clear()
				plugin = self.echo.GlobalPlugin()
				self.typeText(plugin, "ə")
				timer = self.timers[-1]
				self.keyboard.ACTIVE = True
				if resolve == "empty event":
					plugin.event_typedCharacter(None, lambda: None, ch=None)
				elif resolve == "mapped event":
					self.typeText(plugin, "j")
				# Force even an already queued timer callback after cancellation.
				timer.callback(*timer.args)
				self.assertEqual(self.spoken, [])
				self.assertIsNone(plugin._pending)
				self.assertIsNone(plugin._timer)


if __name__ == "__main__":
	unittest.main()
