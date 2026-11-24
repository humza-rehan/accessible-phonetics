"""Trainer regressions using the actual source and deterministic wx doubles.

Run with: python -X utf8 -m unittest discover -s test -p test_trainer_regressions.py
No NVDA installation, active speech engine or graphical desktop is needed.
"""

import ast
import json
import os
from pathlib import Path
import random
import sys
import tempfile
import types
import unicodedata
import unittest
import unittest.mock


ROOT = Path(__file__).resolve().parents[1]
TRAINER = ROOT / "addon/globalPlugins/ipaTrainer/__init__.py"


class Timer:
    def __init__(self, clock, milliseconds, callback):
        self.milliseconds = milliseconds
        self.due = clock.now + milliseconds
        self.callback = callback
        self.stopped = False
        self.fired = False

    def Stop(self):
        self.stopped = True

    def fire(self, already_queued=False):
        if self.fired or (self.stopped and not already_queued):
            return
        self.fired = True
        self.callback()


class Event:
    def __init__(self, window=None, code=None, active=None):
        self.window = window
        self.code = code
        self.active = active
        self.skipped = False

    def Skip(self):
        self.skipped = True

    def GetEventObject(self):
        return self.window

    def GetKeyCode(self):
        return self.code

    def GetActive(self):
        return self.active


class Control:
    def __init__(self, parent=None, label="", **kwargs):
        self.parent = parent
        self.label = label
        self.value = ""
        self.dead = False
        self.bindings = {}

    def _check(self):
        if self.dead:
            raise AssertionError("A destroyed control was accessed")

    def Bind(self, event, handler):
        self.bindings[event] = handler

    def SetLabel(self, value):
        self._check()
        self.label = value

    def Wrap(self, width):
        self._check()
        self.wrapped = width

    def GetValue(self):
        self._check()
        return self.value

    def ChangeValue(self, value):
        self._check()
        self.value = value

    def SetFocus(self):
        self._check()

    def Fit(self):
        self._check()

    def SetSizerAndFit(self, sizer):
        self._check()


class Frame(Control):
    active = True   # the window the user is in

    def __bool__(self):
        return not self.dead

    def IsBeingDeleted(self):
        self._check()
        return False

    def IsActive(self):
        self._check()
        return self.active

    def Close(self):
        self._check()
        self.onClose(Event(self))
        self.dead = True
        self.entry.dead = True
        self.promptLabel.dead = True


class Sizer:
    def __init__(self, *args):
        pass

    def Add(self, *args):
        pass


class Menu:
    def __init__(self):
        self.items = []

    def Append(self, itemId, label, help):
        item = types.SimpleNamespace(label=label, help=help)
        self.items.append(item)
        return item

    def AppendSeparator(self):
        self.items.append(None)


class WxDouble:
    Frame = Frame
    Panel = StaticText = TextCtrl = Button = Control
    BoxSizer = Sizer
    Menu = Menu
    YES_NO, NO_DEFAULT, ICON_WARNING = 2, 4, 8
    ID_YES, ID_NO = 5103, 5104
    DEFAULT_FRAME_STYLE = RESIZE_BORDER = MAXIMIZE_BOX = 1
    VERTICAL = HORIZONTAL = ALL = LEFT = RIGHT = EXPAND = TE_PROCESS_ENTER = 1
    EVT_TEXT = "text"
    EVT_TEXT_ENTER = "enter"
    EVT_BUTTON = "button"
    EVT_CHAR_HOOK = "key"
    EVT_CLOSE = "close"
    EVT_WINDOW_DESTROY = "destroy"
    EVT_ACTIVATE = "activate"
    EVT_MENU = "menu"
    ID_ANY = -1
    WXK_ESCAPE, WXK_F1, WXK_F2, WXK_RETURN, WXK_NUMPAD_ENTER = 27, 112, 113, 13, 370
    NOT_FOUND = -1

    def __init__(self):
        self.now = 0
        self.timers = []
        self.focus = None
        self.Window = types.SimpleNamespace(FindFocus=lambda: self.focus)
        self.dialogs = []          # (parent, message, title, style) of each question asked
        self.dialogAnswer = self.ID_NO

    def MessageDialog(self, parent, message, title, style):
        wx = self
        wx.dialogs.append((parent, message, title, style))
        return types.SimpleNamespace(ShowModal=lambda: wx.dialogAnswer, Destroy=lambda: None)

    def CallLater(self, milliseconds, callback):
        timer = Timer(self, milliseconds, callback)
        self.timers.append(timer)
        return timer

    def advance(self, milliseconds):
        target = self.now + milliseconds
        while True:
            pending = [timer for timer in self.timers
                       if not timer.stopped and not timer.fired and timer.due <= target]
            if not pending:
                break
            timer = min(pending, key=lambda candidate: candidate.due)
            self.now = timer.due
            timer.fire()
        self.now = target


def load_trainer():
    """Execute production definitions, replacing only external NVDA/wx services."""
    data = types.SimpleNamespace()
    data_path = TRAINER.with_name("data.py")
    exec(compile(data_path.read_text(encoding="utf-8"), str(data_path), "exec"), data.__dict__)
    echo_path = TRAINER.parent.parent / "ipaTypingEcho.py"
    echo_tree = ast.parse(echo_path.read_text(encoding="utf-8"))
    names = ast.literal_eval(next(
        node.value for node in echo_tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "PHONEME_NAMES"
                for target in node.targets)
    ))
    selected = {
        "normalizeIpa", "normalizeIpaWords", "normalizeEnglish", "ipaAsNames",
        "SessionQueue", "_keyItem", "_produce", "_produceSeq", "_recognize",
        "buildLevels", "checkAnswer", "modelAnswerSpeech", "promptSpeech",
        "SessionFrame", "TrainerFrame", "GlobalPlugin",
        "_progressPath", "loadProgress", "saveProgress", "resetProgress", "userGuidePath",
    }
    tree = ast.parse(TRAINER.read_text(encoding="utf-8"))
    nodes = [node for node in tree.body
             if (isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in selected)
             or (isinstance(node, ast.Assign)
                 and any(isinstance(target, ast.Name)
                         and target.id in ("EXPLORE_LOOKUP", "PROMPT_WRAP", "PROGRESS_FILE",
                                           "ISSUES_URL", "RESET_QUESTION")
                         for target in node.targets))]
    spoken, played, errors = [], [], []
    wx = WxDouble()
    def play(ipa):
        played.append(ipa)
        return True
    keyboard = types.SimpleNamespace(ACTIVE=False, switches=[])
    def setActive(on, announce=True):
        keyboard.switches.append((bool(on), announce))
        changed = bool(on) != keyboard.ACTIVE
        keyboard.ACTIVE = bool(on)
        return changed
    keyboard.setActive = setActive
    class BasePlugin:
        def __init__(self, *args, **kwargs):
            pass
        def terminate(self, *args, **kwargs):
            pass
    # menu.items: what the add-on put in NVDA's Tools menu.
    menu = types.SimpleNamespace(items=[], bindings=[], unbound=[], popups=[])
    def appendSubMenu(submenu, label, help):
        item = types.SimpleNamespace(label=label, help=help, submenu=submenu)
        menu.items.append(item)
        return item
    sysTrayIcon = types.SimpleNamespace(
        toolsMenu=types.SimpleNamespace(AppendSubMenu=appendSubMenu, DestroyItem=menu.items.remove),
        Bind=lambda event, handler, item: menu.bindings.append((event, handler, item)),
        Unbind=lambda event, handler=None, source=None: menu.unbound.append((event, handler, source)))
    mainFrame = types.SimpleNamespace(
        sysTrayIcon=sysTrayIcon,
        prePopup=lambda: menu.popups.append("pre"),
        postPopup=lambda: menu.popups.append("post"))
    # Real os.path, but opening a file or web page is only recorded.
    started = []
    fakeOs = types.SimpleNamespace(path=os.path, pardir=os.pardir, startfile=started.append)
    namespace = {
        "__file__": str(TRAINER), "started": started,
        "unicodedata": unicodedata, "random": random.Random(0), "data": data,
        "PHONEME_NAMES": names, "wx": wx, "json": json, "os": fakeOs,
        "globalVars": types.SimpleNamespace(appArgs=types.SimpleNamespace(configPath=tempfile.mkdtemp())),
        "speech": types.SimpleNamespace(speakMessage=spoken.append),
        "ipaPlayback": types.SimpleNamespace(
            speakIpaFluent=play, currentBackend=lambda: "espeak", isSpeechEnabled=lambda: True),
        "ipaKeyboard": keyboard,
        "log": types.SimpleNamespace(error=lambda *args, **kwargs: errors.append((args, kwargs))),
        "globalPluginHandler": types.SimpleNamespace(GlobalPlugin=BasePlugin),
        "gui": types.SimpleNamespace(mainFrame=mainFrame),
        "ui": types.SimpleNamespace(message=spoken.append),
        "menu": menu,
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(TRAINER), "exec"), namespace)
    return types.SimpleNamespace(**namespace), wx, spoken, played, errors


class TrainerRegressions(unittest.TestCase):
    def setUp(self):
        self.trainer, self.wx, self.spoken, self.played, self.errors = load_trainer()

    def frame(self, items=None, mode="level", **queue_options):
        if items is None:
            items = [self.key("dʒ"), self.key("p")]
        queue = self.trainer.SessionQueue(items, **queue_options) if mode != "explore" else None
        return self.trainer.SessionFrame(None, "Trainer test", mode, queue)

    @staticmethod
    def key(symbol):
        return {"kind": "key", "symbol": symbol, "name": "Test sound",
                "keydesc": "the test key", "examples": "test", "guided": False}

    def test_all_two_character_outputs_coalesce_before_judging(self):
        symbols = {symbol for symbol, *_ in self.trainer.data.ALL_KEYS + self.trainer.data.GA_KEYS
                   if len(symbol) == 2}
        self.assertGreater(len(symbols), 10)
        for symbol in symbols:
            with self.subTest(symbol=symbol):
                frame = self.frame([self.key(symbol)])
                judged = []
                frame.judge = judged.append
                frame.entry.value = symbol[0]
                frame.onText(None)
                superseded_timer = frame._timer
                self.wx.advance(100)
                frame.entry.value = symbol
                frame.onText(None)
                self.assertTrue(superseded_timer.stopped)
                # A callback which wx had already queued must also be harmless.
                superseded_timer.fire(already_queued=True)
                self.wx.advance(149)
                self.assertEqual(judged, [])
                self.wx.advance(1)
                self.assertEqual(judged, [True])
                self.assertEqual(frame.entry.value, "")
                frame.onClose(Event(frame))

    def test_completed_wrong_prefix_receives_feedback(self):
        for symbol in ("dʒ", "tʃ", "iː", "eɪ", "ɪə"):
            with self.subTest(symbol=symbol):
                frame = self.frame([self.key(symbol)], guided=True)
                frame.entry.value = symbol[0]
                frame.onText(None)
                self.wx.advance(150)
                self.assertEqual(frame.entry.value, "")
                self.assertEqual(frame.queue.errors, 1)
                self.assertIn("Not quite.", self.spoken[-1])
                self.assertTrue(any(timer.milliseconds == 900 for timer in frame._timers))
                frame.onClose(Event(frame))

    def test_enter_submits_partial_key_and_cancels_pending_judgment(self):
        frame = self.frame(guided=True)
        frame.entry.value = "d"
        frame.onText(None)
        timer = frame._timer
        frame.onEnter(None)
        self.assertTrue(timer.stopped)
        self.assertEqual(frame.queue.errors, 1)
        self.assertEqual(frame.entry.value, "")
        timer.fire(already_queued=True)
        self.assertEqual(frame.queue.errors, 1)

    def test_enter_accepts_full_key_and_leaves_empty_input_alone(self):
        frame = self.frame()
        frame.entry.value = "dʒ"
        frame.onText(None)
        frame.onEnter(None)
        self.assertEqual(frame.queue.remaining, 1)
        frame.onEnter(None)
        self.assertEqual(frame.queue.remaining, 1)
        self.assertEqual(frame.queue.errors, 0)

    def test_enter_still_checks_non_key_answers(self):
        frame = self.frame([self.trainer._produce("ship", ["ʃɪp"]), self.key("p")])
        frame.entry.value = "/ʃɪp/"
        frame.onEnter(None)
        self.assertEqual(frame.queue.remaining, 1)
        self.assertEqual(frame.entry.value, "")

    def assert_close_cancels_every_callback(self, frame, expected_delay):
        pending = list(frame._timers)
        self.assertTrue(any(timer.milliseconds == expected_delay for timer in pending))
        event = Event(frame)
        frame.onClose(event)
        self.assertTrue(event.skipped)
        self.assertTrue(frame._closed)
        self.assertEqual(frame._timers, [])
        self.assertIsNone(frame._timer)
        self.assertTrue(all(timer.stopped for timer in pending))
        frame.dead = frame.entry.dead = frame.promptLabel.dead = True
        before = (list(self.spoken), list(self.played))
        for timer in pending:
            timer.fire(already_queued=True)
        self.assertEqual((self.spoken, self.played), before)

    def test_initial_prompts_and_explore_introduction_are_canceled(self):
        for mode in ("level", "explore"):
            with self.subTest(mode=mode):
                self.assert_close_cancels_every_callback(self.frame(mode=mode), 400)

    def test_recognition_playback_is_canceled(self):
        frame = self.frame([self.trainer._recognize("ʃɪp", ["ship"])])
        self.wx.advance(400)
        self.assertIn("Listen, then", self.spoken[-1])
        self.assertEqual(self.played, [])
        self.assert_close_cancels_every_callback(frame, 300)

    def test_active_callbacks_still_prompt_play_and_auto_close(self):
        frame = self.frame([self.trainer._recognize("ʃɪp", ["ship"])])
        self.wx.advance(400)
        self.assertIn("Listen, then", self.spoken[-1])
        self.wx.advance(300)
        self.assertEqual(self.played, ["ʃɪp"])
        self.assertEqual(frame._timers, [])
        frame.entry.value = "ship"
        frame.onEnter(None)
        self.wx.advance(1800)
        self.assertTrue(frame._closed)
        self.assertTrue(frame.dead)
        self.assertEqual(frame._timers, [])

    def test_unsupported_voice_explained_after_initial_prompt_and_f2(self):
        self.trainer.ipaPlayback.currentBackend = lambda: None
        frame = self.frame([self.trainer._recognize("ʃɪp", ["ship"])])
        self.wx.advance(700)
        self.assertEqual(len(self.spoken), 2)
        self.assertIn("Listen, then", self.spoken[0])
        explanation = self.spoken[-1]
        self.assertIn("listening exercise requires", explanation)
        self.assertIn("IBM TTS/Eloquence", explanation)
        self.assertIn("NVDA's eSpeak", explanation)
        self.assertIn("press F2", explanation)
        self.assertEqual(self.played, [])
        self.assertEqual(self.errors, [])

        frame.onKey(Event(code=self.wx.WXK_F2))
        self.assertEqual(self.spoken[-1], explanation)
        self.assertEqual(len(self.spoken), 3)
        self.assertEqual(self.played, [])
        self.assertEqual(frame.queue.remaining, 1)

    def test_retry_uses_newly_selected_supported_voice(self):
        self.trainer.ipaPlayback.currentBackend = lambda: None
        frame = self.frame([self.trainer._recognize("ʃɪp", ["ship"])])
        self.wx.advance(700)
        spoken_before_retry = list(self.spoken)
        self.trainer.ipaPlayback.currentBackend = lambda: "espeak"
        frame.hearAgain()
        self.assertEqual(self.played, ["ʃɪp"])
        self.assertEqual(self.spoken, spoken_before_retry)

    def test_supported_recognition_playback_has_no_failure_announcement(self):
        for backend in ("ibm", "espeak"):
            with self.subTest(backend=backend):
                self.trainer.ipaPlayback.currentBackend = lambda: backend
                frame = self.frame([self.trainer._recognize("ʃɪp", ["ship"])])
                before = len(self.spoken)
                self.wx.advance(700)
                self.assertEqual(self.spoken[before:], [self.trainer.promptSpeech(frame.queue.current)])
                before = len(self.spoken)
                frame.hearAgain()
                self.assertEqual(len(self.spoken), before)
                frame.onClose(Event(frame))
        self.assertEqual(self.played, ["ʃɪp"] * 4)

    def test_speech_off_suppresses_playback_and_unsupported_explanation(self):
        for backend in (None, "espeak", "ibm"):
            with self.subTest(backend=backend):
                self.trainer.ipaPlayback.currentBackend = lambda: backend
                self.trainer.ipaPlayback.isSpeechEnabled = lambda: False
                frame = self.frame([self.trainer._recognize("ʃɪp", ["ship"])])
                self.wx.advance(400)
                spoken_after_prompt = list(self.spoken)
                self.wx.advance(300)
                frame.hearAgain()
                self.assertEqual(self.spoken, spoken_after_prompt)
                self.assertEqual(self.played, [])
                frame.onClose(Event(frame))

    def test_supported_playback_failure_explained_without_unsupported_claim(self):
        self.trainer.ipaPlayback.speakIpaFluent = lambda ipa: False
        frame = self.frame([self.trainer._recognize("ʃɪp", ["ship"])])
        self.wx.advance(700)
        self.assertEqual(self.spoken[-1], "Phonetic playback failed. Press F2 to try again.")
        self.assertNotIn("requires", self.spoken[-1])
        self.assertEqual(self.errors, [])

    def test_speech_switched_off_during_failed_playback_stays_silent(self):
        def failed_playback(ipa):
            self.trainer.ipaPlayback.isSpeechEnabled = lambda: False
            return False
        self.trainer.ipaPlayback.speakIpaFluent = failed_playback
        self.frame()._playIpa("ʃɪp")
        self.assertEqual(self.spoken, [])

    def test_next_prompts_are_canceled_for_every_scoring_path(self):
        cases = [
            ("level", {}, True, 700),
            ("level", {"guided": True}, False, 900),
            ("level", {"hardcore": True}, False, 1300),
            ("level", {}, False, 1300),
            ("exam", {}, True, 600),
            ("exam", {}, False, 600),
        ]
        for mode, options, correct, delay in cases:
            with self.subTest(mode=mode, options=options, correct=correct):
                frame = self.frame(mode=mode, **options)
                frame.judge(correct)
                self.assert_close_cancels_every_callback(frame, delay)

    def test_completion_auto_close_and_debounce_are_canceled(self):
        for mode, delay in (("level", 1800), ("exam", 4000)):
            with self.subTest(mode=mode):
                frame = self.frame([self.key("p")], mode=mode)
                frame.judge(True)
                self.assert_close_cancels_every_callback(frame, delay)
        frame = self.frame()
        frame.entry.value = "d"
        frame.onText(None)
        self.assert_close_cancels_every_callback(frame, 150)

    def test_parent_destruction_cleans_up_but_child_event_does_not(self):
        frame = self.frame()
        self.assertIn(self.wx.EVT_WINDOW_DESTROY, frame.bindings)
        frame.onDestroy(Event(frame.entry))
        self.assertFalse(frame._closed)
        pending = list(frame._timers)
        frame.onDestroy(Event(frame))
        self.assertTrue(frame._closed)
        self.assertTrue(all(timer.stopped for timer in pending))
        self.assertEqual(frame._timers, [])

    def test_late_event_handlers_do_not_touch_closed_controls_or_speak(self):
        frame = self.frame()
        frame.onClose(Event(frame))
        frame.dead = frame.entry.dead = frame.promptLabel.dead = True
        remaining = frame.queue.remaining
        for action in (
            lambda: frame._speak("late"), frame.speakPrompt,
            lambda: frame._playIpa("ʃɪp"), frame.hearAgain,
            lambda: frame.onKey(Event(code=self.wx.WXK_F2)),
            lambda: frame.onText(None), lambda: frame.onEnter(None),
            frame.keyEvaluate, frame.exploreEvaluate,
            lambda: frame.judge(True), frame.finishLevel, frame.finishExam,
        ):
            action()
        self.assertEqual(frame.queue.remaining, remaining)
        self.assertEqual(self.spoken, [])
        self.assertEqual(self.played, [])
        self.assertIsNone(frame._schedule(1, self.spoken.append, "late"))

    def test_already_destroyed_native_window_is_guarded(self):
        frame = self.frame()
        frame.dead = frame.entry.dead = frame.promptLabel.dead = True
        self.wx.advance(400)
        frame.keyEvaluate()
        frame._playIpa("ʃɪp")
        self.assertEqual(self.spoken, [])
        self.assertEqual(self.played, [])

    def test_playback_error_keeps_diagnostics_without_input_text(self):
        private_text = "private transcription"
        def broken_playback(ipa):
            raise ValueError(ipa)
        self.trainer.ipaPlayback.speakIpaFluent = broken_playback
        self.frame()._playIpa(private_text)
        self.assertEqual(len(self.errors), 1)
        self.assertIn("ValueError", str(self.errors))
        self.assertNotIn(private_text, str(self.errors))
        self.assertNotIn("exc_info", str(self.errors))
        self.assertEqual(self.spoken, ["Phonetic playback failed. Press F2 to try again."])
        self.assertNotIn(private_text, str(self.spoken))

    def test_correction_names_distinguish_yes_and_jam(self):
        self.assertEqual(self.trainer.ipaAsNames("j"), "y, the yes sound")
        self.assertEqual(self.trainer.ipaAsNames("dʒ"), "j, the jam sound")
        computer = self.trainer._produce("computer", ["kəmˈpjuːtə"])
        language = self.trainer._produce("language", ["ˈlæŋgwɪdʒ"])
        self.assertIn("y, the yes sound", self.trainer.modelAnswerSpeech(computer))
        self.assertIn("j, the jam sound", self.trainer.modelAnswerSpeech(language))

    def test_all_curriculum_models_remain_accepted(self):
        key_count = model_count = 0
        for level_id, _, _, make_items in self.trainer.buildLevels():
            for item in make_items():
                if item["kind"] == "key":
                    key_count += 1
                    continue
                if item["kind"] == "produceSeq":
                    model = " ".join(variants[0] for variants in item["words"])
                else:
                    model = item["accept"][0]
                with self.subTest(level=level_id, prompt=item):
                    self.assertTrue(self.trainer.checkAnswer(item, model))
                    model_count += 1
        self.assertEqual((key_count, model_count), (96, 90))

    # ----- the weak vowels: plain i (happy) and plain u (thank you) -----

    def producer(self, level_id, prompt):
        for lid, _, _, make_items in self.trainer.buildLevels():
            if lid == level_id:
                return next(item for item in make_items() if item.get("prompt") == prompt)
        self.fail("no such level: " + level_id)

    def test_weak_vowels_are_taught_on_their_own_keys(self):
        for level_id in ("guided", "drill"):
            levels = {lid: make for lid, _, _, make in self.trainer.buildLevels()}
            taught = {item["symbol"]: item for item in levels[level_id]() if item["kind"] == "key"}
            for symbol, name, key in (("i", "happy vowel", "Alt Gr and I"),
                                      ("u", "thank you vowel", "Alt Gr and U")):
                with self.subTest(level=level_id, symbol=symbol):
                    self.assertEqual(taught[symbol]["name"], name)
                    self.assertIn(key, taught[symbol]["keydesc"])
        tour = self.trainer.promptSpeech(taught["i"] | {"guided": True})
        self.assertIn("As in: happy, lazy, library", tour)
        self.assertIn("no length mark", tour)

    def test_explore_mode_tells_the_weak_vowels_from_the_long_ones(self):
        lookup = self.trainer.EXPLORE_LOOKUP
        self.assertEqual(lookup["i"][0], "happy vowel")
        self.assertEqual(lookup["iː"][0], "long e")
        self.assertEqual(lookup["u"][0], "thank you vowel")
        self.assertEqual(lookup["uː"][0], "long oo")

    def test_weak_and_long_keys_are_different_answers(self):
        cases = (("i", "i", True), ("i", "iː", False), ("iː", "i", False), ("iː", "iː", True),
                 ("u", "u", True), ("u", "uː", False), ("uː", "u", False), ("uː", "uː", True))
        for symbol, typed, correct in cases:
            with self.subTest(symbol=symbol, typed=typed):
                frame = self.frame([self.key(symbol)])
                judged = []
                frame.judge = judged.append
                frame.entry.value = typed
                frame.onText(None)
                self.wx.advance(150)
                self.assertEqual(judged, [correct])
                frame.onClose(Event(frame))

    def test_corrections_name_the_weak_vowels(self):
        self.assertEqual(self.trainer.ipaAsNames("ˈhæpi"), "primary stress, h, ash, p, happy vowel")
        self.assertEqual(self.trainer.ipaAsNames("ju"), "y, the yes sound, thank you vowel")
        self.assertEqual(self.trainer.ipaAsNames("iː"), "long e")
        self.assertEqual(self.trainer.ipaAsNames("uː"), "long oo")
        self.assertIn("happy vowel", self.trainer.modelAnswerSpeech(self.producer("tricky", "happy")))

    def test_happy_takes_plain_i_or_the_older_short_i_but_not_long_e(self):
        check = self.trainer.checkAnswer
        for prompt, right, wrong in (
                ("happy", ("ˈhæpi", "/ˈhæpi/", "ˈhæpɪ"), ("ˈhæpiː", "hæpi")),
                ("lazy", ("ˈleɪzi", "ˈleɪzɪ"), ("ˈleɪziː", "leɪzi")),
                ("library", ("ˈlaɪbrəri", "ˈlaɪbrərɪ", "ˈlaɪbri"), ("ˈlaɪbrəriː", "laɪbrəri")),
                ("thank you", ("θæŋk ju", "ˈθæŋk ju", "θæŋk jʊ"), ("θæŋk juː",)),
                ("influence", ("ˈɪnfluəns", "ˈɪnflʊəns"), ("ˈɪnfluːəns", "ɪnfluəns"))):
            item = self.producer("tricky", prompt)
            self.assertEqual(self.trainer.modelAnswerSpeech(item).count("long"), 0)
            for answer in right:
                with self.subTest(prompt=prompt, answer=answer):
                    self.assertTrue(check(item, answer))
            for answer in wrong:
                with self.subTest(prompt=prompt, answer=answer):
                    self.assertFalse(check(item, answer))

    def test_weak_vowels_appear_in_sentences_listening_and_the_exam_pool(self):
        check = self.trainer.checkAnswer
        levels = {lid: make for lid, _, _, make in self.trainer.buildLevels()}
        sentence = next(item for item in levels["sentences"]()
                        if item["prompt"] == "the lazy cat is happy")
        self.assertTrue(check(sentence, "ðə ˈleɪzi kæt ɪz ˈhæpi"))
        self.assertTrue(check(sentence, "ðə ˈleɪzɪ kæt ɪz ˈhæpɪ"))
        self.assertFalse(check(sentence, "ðə ˈleɪziː kæt ɪz ˈhæpiː"))
        heard = {item["ipa"]: item for item in levels["recogWords"]()}
        self.assertTrue(check(heard["ˈhæpi"], "Happy"))
        self.assertTrue(check(heard["θæŋk ju"], "thank you"))
        self.assertIn("ðə ˈleɪzi kæt ɪz ˈhæpi",
                      [item["ipa"] for item in levels["recogSent"]()])
        exam = self.trainer.TrainerFrame.onExam.__code__
        self.assertIn("WORDS_WEAK", exam.co_names)

    # ----- the trainer switches the phonetic keyboard -----

    def test_keyboard_follows_each_question_and_is_given_back(self):
        keyboard = self.trainer.ipaKeyboard
        items = [self.key("p"), self.trainer._recognize("ʃɪp", ["ship"]),
                 self.trainer._produce("ship", ["ʃɪp"])]
        frame = self.frame(items, mode="exam")
        frame.onActivate(Event(frame, active=True))        # window opens
        self.assertTrue(keyboard.ACTIVE)                   # key question: IPA
        self.wx.advance(400)
        frame.judge(True)
        self.wx.advance(600)                               # listening question
        self.assertFalse(keyboard.ACTIVE)
        frame.judge(True)
        self.wx.advance(600)                               # transcription question
        self.assertTrue(keyboard.ACTIVE)
        frame.onActivate(Event(frame, active=False))       # Alt+Tab away
        self.assertFalse(keyboard.ACTIVE)                  # the user's own state
        frame.active = False
        frame.speakPrompt()                                # F1 while in background
        self.assertFalse(keyboard.ACTIVE)
        frame.active = True
        frame.onActivate(Event(frame, active=True))        # back again
        self.assertTrue(keyboard.ACTIVE)
        frame.Close()
        self.assertFalse(keyboard.ACTIVE)
        self.assertTrue(all(announce is False for _on, announce in keyboard.switches))
        self.assertFalse(any("honetic keyboard" in text for text in self.spoken))

    def test_a_user_who_had_the_keyboard_on_gets_it_back_on(self):
        keyboard = self.trainer.ipaKeyboard
        keyboard.ACTIVE = True
        frame = self.frame([self.trainer._recognize("ʃɪp", ["ship"])])
        frame.onActivate(Event(frame, active=True))
        self.assertFalse(keyboard.ACTIVE)                  # English answer
        frame.Close()
        self.assertTrue(keyboard.ACTIVE)

    def test_explore_mode_types_ipa_until_closed(self):
        keyboard = self.trainer.ipaKeyboard
        frame = self.frame(mode="explore")
        frame.onActivate(Event(frame, active=True))
        self.assertTrue(keyboard.ACTIVE)
        frame.onDestroy(Event(frame))
        self.assertFalse(keyboard.ACTIVE)

    def test_keyboard_note_is_said_once_before_the_first_question(self):
        menu = self.trainer.TrainerFrame.__new__(self.trainer.TrainerFrame)
        menu._keyboardNoteDue = True
        note = menu._takeKeyboardNote()
        self.assertEqual(note, "The trainer switches the phonetic keyboard on and off for you. ")
        self.assertEqual(menu._takeKeyboardNote(), "")
        queue = self.trainer.SessionQueue([self.key("p"), self.key("b")])
        frame = self.trainer.SessionFrame(None, "Trainer test", "level", queue, intro=note)
        self.wx.advance(400)
        self.assertEqual(self.spoken, [note + "Press: Test sound"])
        frame.speakPrompt()
        self.assertEqual(self.spoken[-1], "Press: Test sound")

    def submenu_handler(self, label):
        """The handler bound to the submenu item with this label."""
        for event, handler, item in self.trainer.menu.bindings:
            if item.label == label:
                self.assertEqual(event, self.wx.EVT_MENU)
                return handler
        raise AssertionError("No submenu item " + label)

    def test_tools_menu_has_one_accessible_phonetics_submenu(self):
        menu = self.trainer.menu
        self.trainer.GlobalPlugin()
        self.assertEqual([item.label for item in menu.items], ["Accessible P&honetics"])
        submenu = menu.items[0].submenu
        self.assertEqual([item and item.label for item in submenu.items],
            ["&Trainer...", "&User guide", "&Report a problem", None,
             "Reset trainer &progress..."])
        # Every item (not the separator) is bound, each to its own item.
        self.assertEqual([item for _e, _h, item in menu.bindings],
            [item for item in submenu.items if item is not None])

    def test_trainer_opens_with_nvda_alt_p_and_from_the_submenu(self):
        plugin_class = self.trainer.GlobalPlugin
        self.assertEqual(plugin_class._GlobalPlugin__gestures, {"kb:NVDA+alt+p": "openTrainer"})
        self.assertEqual(plugin_class.scriptCategory, "Accessible Phonetics")
        plugin = plugin_class()
        opened = []
        plugin._openTrainer = lambda: opened.append(True)
        self.submenu_handler("&Trainer...")(None)
        plugin.script_openTrainer(None)
        self.assertEqual(opened, [True, True])
        plugin.terminate()
        self.assertEqual(self.trainer.menu.items, [])

    def test_closing_nvda_or_reloading_plugins_lets_go_of_the_trainer(self):
        menu = self.trainer.menu
        plugin = self.trainer.GlobalPlugin()
        bound = [(event, handler, item) for event, handler, item in menu.bindings]
        destroyed = []
        plugin._frame = types.SimpleNamespace(Destroy=lambda: destroyed.append(True))
        plugin.terminate()
        self.assertEqual(destroyed, [True])
        self.assertIsNone(plugin._frame)
        self.assertEqual(menu.unbound, bound)
        self.assertEqual(menu.items, [])
        # A reload adds exactly one fresh submenu, not a second copy.
        self.trainer.GlobalPlugin()
        self.assertEqual(len(menu.items), 1)

    def test_user_guide_opens_the_installed_help_file(self):
        plugin = self.trainer.GlobalPlugin()
        guide = ROOT / "addon/doc/en/readme.html"
        addon = types.SimpleNamespace(getDocFilePath=lambda: str(guide))
        fake = types.SimpleNamespace(getCodeAddon=lambda: addon)
        with unittest.mock.patch.dict(sys.modules, {"addonHandler": fake}):
            self.submenu_handler("&User guide")(None)
        self.assertEqual(self.trainer.started, [str(guide)])
        self.assertEqual(self.errors, [])

    def test_user_guide_is_found_even_if_nvda_cannot_say_where_it_is(self):
        plugin = self.trainer.GlobalPlugin()
        addon = types.SimpleNamespace(getDocFilePath=lambda: None)
        fake = types.SimpleNamespace(getCodeAddon=lambda: addon)
        with unittest.mock.patch.dict(sys.modules, {"addonHandler": fake}):
            self.submenu_handler("&User guide")(None)
        self.assertEqual([os.path.normcase(p) for p in self.trainer.started],
            [os.path.normcase(str(ROOT / "addon/doc/en/readme.html"))])

    def test_report_a_problem_opens_the_issues_page(self):
        plugin = self.trainer.GlobalPlugin()
        self.submenu_handler("&Report a problem")(None)
        self.assertEqual(self.trainer.started,
            ["https://github.com/humza-rehan/accessible-phonetics/issues"])

    def test_reset_progress_asks_first_and_no_changes_nothing(self):
        self.trainer.saveProgress({"hardcore": True, "cleared": ["l1", "l2"]})
        plugin = self.trainer.GlobalPlugin()
        self.wx.dialogAnswer = self.wx.ID_NO
        self.submenu_handler("Reset trainer &progress...")(None)
        parent, message, title, style = self.wx.dialogs[0]
        self.assertEqual(title, "Reset trainer progress")
        self.assertTrue(message.startswith("Start the trainer again from Level 1?"))
        self.assertTrue(style & self.wx.NO_DEFAULT, "Enter must not wipe progress")
        self.assertEqual(self.trainer.menu.popups, ["pre", "post"])
        self.assertEqual(self.trainer.loadProgress(), {"hardcore": True, "cleared": ["l1", "l2"]})
        self.assertEqual(self.spoken, [])

    def test_reset_progress_locks_levels_and_keeps_strictness(self):
        self.trainer.saveProgress({"hardcore": True, "cleared": ["l1", "l2"]})
        plugin = self.trainer.GlobalPlugin()
        self.wx.dialogAnswer = self.wx.ID_YES
        self.submenu_handler("Reset trainer &progress...")(None)
        self.assertEqual(self.trainer.loadProgress(), {"hardcore": True, "cleared": []})
        self.assertEqual(self.spoken, ["Trainer progress reset. Level 1 is ready."])

    def test_reset_progress_updates_an_open_trainer_window(self):
        plugin = self.trainer.GlobalPlugin()
        frame = self.menu()
        frame.progress["cleared"] = [frame.levels[0][0]]
        frame.selection[0] = 1
        frame.dead = False
        plugin._frame = frame
        self.wx.dialogAnswer = self.wx.ID_YES
        self.submenu_handler("Reset trainer &progress...")(None)
        self.assertEqual(frame.progress["cleared"], [])
        self.assertEqual(frame.selection[0], 0)
        # The window's next save (say, changing strictness) keeps the reset.
        frame.strictBox = types.SimpleNamespace(GetSelection=lambda: 1)
        frame.onStrict(None)
        self.assertEqual(self.trainer.loadProgress()["cleared"], [])

    def test_prompts_wrap_so_low_vision_users_see_all_of_them(self):
        frame = self.frame()
        self.wx.advance(400)
        self.assertEqual(frame.promptLabel.wrapped, 480)

    def test_explore_mode_does_not_say_the_name_the_keyboard_just_said(self):
        keyboard = self.trainer.ipaKeyboard
        frame = self.frame(mode="explore")
        keyboard.ACTIVE = True
        frame.entry.value = "ʃ"
        frame.exploreEvaluate()
        self.assertEqual(self.spoken[-1], "Alt Gr and S. As in: ship, nation, wish.")
        keyboard.ACTIVE = False
        frame.entry.value = "ʃ"
        frame.exploreEvaluate()
        self.assertEqual(self.spoken[-1], "esh. Alt Gr and S. As in: ship, nation, wish.")

    def menu(self):
        menu = self.trainer.TrainerFrame.__new__(self.trainer.TrainerFrame)
        menu.levels = self.trainer.buildLevels()
        menu.progress = {"hardcore": False, "cleared": []}
        menu._keyboardNoteDue = False
        selection = [0]
        menu.levelList = types.SimpleNamespace(
            GetSelection=lambda: selection[0],
            SetSelection=lambda index: selection.__setitem__(0, index),
            Set=lambda choices: selection.__setitem__(0, self.wx.NOT_FOUND))
        menu.selection = selection
        return menu

    def test_clearing_a_level_leaves_the_next_one_selected(self):
        menu = self.menu()
        made = {}

        class Session:
            def __init__(self, parent, title, mode, queue, onCleared=None, intro=""):
                made["cleared"] = onCleared

            def Show(self):
                pass
        globals_ = self.trainer.TrainerFrame.onStart.__globals__
        original, globals_["SessionFrame"] = globals_["SessionFrame"], Session
        self.addCleanup(globals_.__setitem__, "SessionFrame", original)
        menu.onStart(None)
        made["cleared"]()
        self.assertEqual(menu.progress["cleared"], ["guided"])
        self.assertEqual(menu.selection[0], 1)

    def test_enter_on_the_level_list_starts_the_level(self):
        menu = self.menu()
        started = []
        menu.onStart = started.append
        menu.Close = lambda: started.append("closed")
        self.wx.focus = menu.levelList
        for code in (self.wx.WXK_RETURN, self.wx.WXK_NUMPAD_ENTER):
            event = Event(code=code)
            menu.onKey(event)
            self.assertIs(started[-1], event)
            self.assertFalse(event.skipped)
        # Elsewhere Enter is left alone: it presses the button that has the focus.
        self.wx.focus = object()
        started.clear()
        event = Event(code=self.wx.WXK_RETURN)
        menu.onKey(event)
        self.assertEqual(started, [])
        self.assertTrue(event.skipped)
        menu.onKey(Event(code=self.wx.WXK_ESCAPE))
        self.assertEqual(started, ["closed"])

    def test_a_damaged_progress_file_does_not_stop_the_trainer_opening(self):
        path = self.trainer.TrainerFrame.onStart.__globals__["_progressPath"]()
        default = {"hardcore": False, "cleared": []}
        for text in ("[1, 2]", "not json", "7", '{"cleared": 3}'):
            with self.subTest(text=text):
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
                self.assertEqual(self.trainer.loadProgress(), default)
        with open(path, "w", encoding="utf-8") as f:
            f.write('{"hardcore": true, "cleared": ["guided"]}')
        self.assertEqual(self.trainer.loadProgress(), {"hardcore": True, "cleared": ["guided"]})

    def test_weak_forms_of_he_she_we_and_to_are_accepted(self):
        check = self.trainer.checkAnswer
        levels = {lid: make for lid, _, _, make in self.trainer.buildLevels()}
        sentences = {item["prompt"]: item for item in levels["sentences"]() + levels["paragraphs"]()}
        self.assertTrue(check(sentences["she can see the sheep"], "ʃi kən siː ðə ʃiːp"))
        self.assertTrue(check(sentences["she can see the sheep"], "ʃiː kən siː ðə ʃiːp"))
        para = "ðə sʌn ɪz hɒt ðə bɔɪ kən swɪm hi swɪmz ɪn ðə siː"
        self.assertTrue(check(sentences["the sun is hot. the boy can swim. he swims in the sea"], para))

    def test_mastery_repetition_and_unlocking_remain_intact(self):
        original = ["a", "b", "c"]
        queue = self.trainer.SessionQueue(original)
        self.assertEqual(queue.markWrong(), "requeue")
        self.assertEqual((queue.remaining, queue.queue.count("a"), queue.errors), (5, 3, 1))
        queue = self.trainer.SessionQueue(original, hardcore=True)
        queue.markCorrect()
        self.assertEqual(queue.markWrong(), "reset")
        self.assertEqual(sorted(queue.queue), original)
        queue = self.trainer.SessionQueue(original, guided=True)
        self.assertEqual(queue.markWrong(), "retry")
        self.assertEqual(queue.queue, original)
        menu = self.trainer.TrainerFrame.__new__(self.trainer.TrainerFrame)
        menu.levels = self.trainer.buildLevels()
        menu.progress = {"cleared": []}
        self.assertTrue(menu._isUnlocked(0))
        self.assertFalse(menu._isUnlocked(1))
        menu.progress["cleared"] = ["guided"]
        self.assertTrue(menu._isUnlocked(1))
        self.assertFalse(menu._isUnlocked(2))
        self.assertEqual(menu._firstUncleared(), 1)


if __name__ == "__main__":
    unittest.main()
