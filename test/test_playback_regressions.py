"""Playback tests against real plugin code and NVDA's documented cursor API.

No speech engine, application input, or running NVDA configuration is changed.
"""
from collections import defaultdict
from enum import IntEnum
import importlib.util
import json
from pathlib import Path
import re
import sys
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def rp(blocks):
    """eSpeak text in the voice of the British playback dialect."""
    return '<voice xml:lang="en-GB-x-rp">%s </voice>' % blocks


class SpeechMode(IntEnum):
    off = 0
    beeps = 1
    talk = 2
    onDemand = 3


class Action:
    def __init__(self):
        self.listeners = []

    def register(self, listener):
        self.listeners.append(listener)

    def unregister(self, listener):
        self.listeners.remove(listener)


class BasePlugin:
    def __init__(self, *args, **kwargs):
        pass

    def terminate(self, *args, **kwargs):
        pass


class Range:
    """A virtual cursor range; native movement speaks before committing it."""
    def __init__(self, obj, index):
        self.obj = obj
        self.index = index

    @property
    def text(self):
        return self.obj.lines[self.index]

    def expand(self, unit):
        self.obj.units.append(unit)

    def move(self, unit, amount):
        self.obj.moves.append((unit, amount))
        target = max(0, min(len(self.obj.lines) - 1, self.index + amount))
        distance = target - self.index
        self.index = target
        if self.obj.moveSucceedsOnLastLine and distance == 0 and amount > 0:
            return amount
        return distance

    def compareEndPoints(self, other, relation):
        return self.index - other.index

    def updateCaret(self):
        self.obj.index = self.index

    def copy(self):
        return Range(self.obj, self.index)


class Document:
    def __init__(self, lines):
        self.lines = lines
        self.index = 0
        self.units = []
        self.moves = []
        self.passThrough = False
        self.isReady = True
        # Real edit controls: from a last line with no line break, a move by line
        # succeeds, to the very end of the same line.
        self.moveSucceedsOnLastLine = False

    def makeTextInfo(self, position):
        return Range(self, self.index)


class SelectionRange:
    def __init__(self, text, start, end):
        self.content = text
        self.start = start
        self.end = end

    @property
    def text(self):
        return self.content[self.start:self.end]

    @property
    def isCollapsed(self):
        return self.start == self.end

    def compareEndPoints(self, other, relation):
        left, right = relation.split("To")
        difference = getattr(self, left.lower()) - getattr(other, right.lower())
        return (difference > 0) - (difference < 0)

    def setEndPoint(self, other, relation):
        left, right = relation.split("To")
        setattr(self, left.lower(), getattr(other, right.lower()))

    def copy(self):
        return SelectionRange(self.content, self.start, self.end)


class PlaybackRegressions(unittest.TestCase):
    def setUp(self):
        self.state = NS(speechMode=SpeechMode.talk)
        self.raw = []
        self.normal = []
        self.logs = []
        self.later = []
        self.after = []
        self.nativeCalls = []
        self.follow = []
        self.synth = NS(name="ibm", backquoteVoiceTags=False, speak=self.raw.append)
        self.doc = Document(["ʃɪp", "kæt", "plain English"])
        self.focus = NS(treeInterceptor=self.doc)
        self.caret = self.doc
        self.review = Range(self.doc, 0)
        self.speech = NS(
            SpeechMode=SpeechMode,
            getState=lambda: self.state,
            speakTextInfo=self.normalSpeech,
            speakSelectionChange=lambda *a, **kw: self.normal.append(("selection", a, kw)),
            speakMessage=lambda *a, **kw: self.normal.append(("speakMessage", a, kw)),
            cancelSpeech=lambda: None,
            clearTypedWordBuffer=lambda: self.follow.append("typed word"),
            speechCanceled=Action(),
        )
        self.originalSpeech = self.speech.speakTextInfo
        self.originalMessage = self.speech.speakMessage
        self.modules = {
            "globalPluginHandler": NS(GlobalPlugin=BasePlugin),
            "synthDriverHandler": NS(getSynth=lambda: self.synth, synthDoneSpeaking=Action()),
            "speech": self.speech,
            "controlTypes": NS(OutputReason=NS(CARET="caret", QUERY="query", SAYALL="sayall")),
            "api": NS(
                getFocusObject=lambda: self.focus,
                getCaretObject=lambda: self.caret,
                getReviewPosition=lambda: self.review,
                setReviewPosition=self.setReview,
                isCursorManager=lambda obj: isinstance(obj, Document),
            ),
            "textInfos": NS(POSITION_CARET="caret", UNIT_LINE="line", UNIT_WORD="word",
                            UNIT_PARAGRAPH="paragraph"),
            "ui": NS(message=lambda text: self.normal.append(("message", text))),
            "wx": NS(
                CallLater=lambda delay, fn, *a: self.later.append((fn, a)),
                CallAfter=lambda fn, *a: self.after.append((fn, a)),
            ),
            "config": NS(conf={"reviewCursor": {"followCaret": True}, "speech": defaultdict(dict)}),
            "globalVars": NS(appArgs=NS(configPath=self.configDir())),
            "logHandler": NS(log=NS(**{
                level: lambda *a, **kw: self.logs.append((a, kw))
                for level in ("debugWarning", "error")
            })),
            "synthDrivers": NS(_espeak=NS(speak=self.raw.append)),
            "braille": NS(handler=NS(handleCaretMove=lambda obj: self.follow.append("braille"))),
            "vision": NS(handler=NS(handleCaretMove=lambda obj: self.follow.append("vision"))),
            "review": NS(handleCaretMove=lambda info: self.follow.append("review")),
        }
        modules = patch.dict(sys.modules, self.modules)
        modules.start()
        self.addCleanup(modules.stop)
        self.p = self.load()
        self.plugin = self.p.GlobalPlugin()
        self.plugin._fluent = True
        self.doc.getScript = self.nativeScript
        self.gesture = NS(send=lambda: self.nativeCalls.append("sent"))

    def configDir(self):
        """A throwaway NVDA configuration folder for the settings file."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.config = Path(folder.name)
        return folder.name

    def load(self):
        """Execute the add-on module afresh, as NVDA does at startup."""
        spec = importlib.util.spec_from_file_location(
            "playback_regression_subject", ROOT / "addon/globalPlugins/ipaPlayback.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module._dialect = "rp"
        return module

    def normalSpeech(self, info, *args, **kwargs):
        self.normal.append((info, args, kwargs))
        return "original return"

    def setReview(self, info, **kwargs):
        self.review = info.copy()
        self.follow.append(("review", kwargs))

    def nativeScript(self, gesture):
        def navigate(gesture):
            self.nativeCalls.append("browser movement")
            destination = Range(self.doc, 1)
            # This ordering matches NVDA CursorManager, including committing
            # selection after speaking and preserving native cursor behavior.
            self.speech.speakTextInfo(destination, unit="line", reason="caret")
            self.doc.index = destination.index
        return navigate

    def test_all_bound_browse_navigation_uses_native_destination(self):
        for identifier, method in self.plugin.FLUENT_GESTURES.items():
            with self.subTest(gesture=identifier):
                self.raw.clear()
                self.normal.clear()
                self.nativeCalls.clear()
                self.doc.index = 0
                gesture = NS(send=lambda: self.fail("Must use the browser script"))
                getattr(self.plugin, "script_" + method)(gesture)
                self.assertEqual(self.doc.index, 1)
                self.assertEqual(self.nativeCalls, ["browser movement"])
                self.assertEqual(len(self.raw), 1)
                self.assertIn("k1At", self.raw[0][0])
                self.assertNotIn("S1Ip", self.raw[0][0])
                self.assertEqual(self.normal, [])
                self.assertIs(self.speech.speakTextInfo, self.originalSpeech)
                self.assertEqual(self.later, [])

    def test_plain_and_unsupported_browser_speech_preserve_arguments_and_return(self):
        for text, synth in (("plain English", self.synth), ("ʃɪp", NS(name="oneCore"))):
            with self.subTest(text=text):
                self.doc.lines[0] = text
                self.synth = synth
                info = Range(self.doc, 0)
                result = []
                def native(gesture):
                    result.append(self.speech.speakTextInfo(
                        info, False, {"reportLinks": True}, "word", "caret", extraDetail=True))
                self.doc.getScript = lambda gesture: native
                self.assertTrue(self.plugin._runOriginal(self.gesture, self.focus))
                self.assertEqual(result, ["original return"])
                self.assertEqual(self.normal[-1], (
                    info, (False, {"reportLinks": True}, "word", "caret"), {"extraDetail": True}))
                self.assertEqual(self.raw, [])

    def test_positional_caret_reason_is_replaced_but_query_is_preserved(self):
        info = Range(self.doc, 0)
        results = []
        def native(gesture):
            results.append(self.speech.speakTextInfo(info, True, None, "word", "caret"))
            results.append(self.speech.speakTextInfo(info, unit="word", reason="query"))
        self.doc.getScript = lambda gesture: native
        self.plugin._runOriginal(self.gesture, self.focus)
        self.assertEqual(results, [True, "original return"])
        self.assertEqual(len(self.raw), 1)
        self.assertEqual(len(self.normal), 1)

    def test_browser_hook_restored_when_native_script_raises(self):
        def native(gesture):
            raise RuntimeError("native navigation failure")
        self.doc.getScript = lambda gesture: native
        with self.assertRaises(RuntimeError):
            self.plugin._runOriginal(self.gesture, self.focus)
        self.assertIs(self.speech.speakTextInfo, self.originalSpeech)

    def test_forms_mode_unready_and_missing_script_use_application_navigation(self):
        for mode in ("forms", "unready", "no script"):
            with self.subTest(mode=mode):
                self.doc.passThrough = mode == "forms"
                self.doc.isReady = mode != "unready"
                self.doc.getScript = lambda g: None
                self.nativeCalls.clear()
                self.later.clear()
                self.plugin.script_fluentLine(self.gesture)
                self.assertEqual(self.nativeCalls, ["sent"])
                self.assertEqual(len(self.later), 1)

    def test_say_all_uses_browser_cursor_and_follows_it_to_end(self):
        self.plugin.script_fluentSayAll(self.gesture)
        self.assertIs(self.plugin._sayAllObj, self.doc)
        self.assertIn("S1Ip", self.raw[0][0])
        self.assertEqual(self.nativeCalls, [])
        for index in (1, 2):
            self.plugin._onSynthDone()
            fn, args = self.after.pop(0)
            fn(*args)
            self.assertEqual(self.doc.index, index)
            self.assertEqual(self.review.index, index)
        self.assertEqual(self.raw[-1], ["plain English"])
        self.assertEqual(self.follow.count("braille"), 2)
        self.assertEqual(self.follow.count("vision"), 2)
        self.plugin._sayAllAdvance()
        self.assertFalse(self.plugin._sayAllActive)
        self.assertEqual(self.modules["synthDriverHandler"].synthDoneSpeaking.listeners, [])

    def test_say_all_reads_an_edit_controls_last_line_once(self):
        # Found in Notepad on NVDA 2026.3: the last line was spoken twice.
        self.doc.moveSucceedsOnLastLine = True
        self.plugin.script_fluentSayAll(self.gesture)
        for _ in (1, 2):
            self.plugin._onSynthDone()
            fn, args = self.after.pop(0)
            fn(*args)
        self.assertEqual(self.raw[-1], ["plain English"])
        lines_spoken = len(self.raw)
        self.plugin._onSynthDone()
        fn, args = self.after.pop(0)
        fn(*args)
        self.assertEqual(len(self.raw), lines_spoken)
        self.assertFalse(self.plugin._sayAllActive)
        self.assertEqual(self.modules["synthDriverHandler"].synthDoneSpeaking.listeners, [])

    def test_say_all_preserves_review_follow_setting(self):
        self.modules["config"].conf["reviewCursor"]["followCaret"] = False
        self.plugin.script_fluentSayAll(self.gesture)
        self.plugin._sayAllAdvance()
        self.assertEqual(self.review.index, 0)
        self.assertEqual(self.follow, ["braille", "vision"])

    def test_unsupported_voices_preserve_native_caret_and_review_say_all(self):
        calls = []
        def native(kind):
            def read(gesture):
                calls.append((kind, gesture))
                return kind + " result"
            return read
        commands = NS(script_sayAll=native("caret"), script_review_sayAll=native("review"))
        with patch.dict(sys.modules, {"globalCommands": NS(commands=commands)}):
            for synth in (NS(name="oneCore"), NS(name="sapi5"), None):
                with self.subTest(synth=synth):
                    self.synth = synth
                    calls.clear()
                    self.assertEqual(self.plugin.script_fluentSayAll(self.gesture), "caret result")
                    self.assertEqual(self.plugin.script_fluentReviewSayAll(self.gesture), "review result")
                    self.assertEqual(calls, [("caret", self.gesture), ("review", self.gesture)])
                    self.assertFalse(self.plugin._sayAllActive)
                    self.assertFalse(self.plugin._handlersRegistered)
                    self.assertEqual(self.nativeCalls, [])
                    self.assertEqual(self.raw, [])

    def test_native_say_all_fallback_cancels_stale_custom_reading(self):
        self.plugin.script_fluentSayAll(self.gesture)
        self.plugin._onSynthDone()
        callback, args = self.after.pop()
        calls = []
        self.synth = NS(name="oneCore")
        with patch.dict(sys.modules, {"globalCommands": NS(commands=NS(
                script_sayAll=lambda gesture: calls.append(gesture)))}):
            self.plugin.script_fluentSayAll(self.gesture)
        callback(*args)
        self.assertEqual(calls, [self.gesture])
        self.assertEqual(self.doc.index, 0)
        self.assertFalse(self.plugin._sayAllActive)
        self.assertEqual(self.modules["synthDriverHandler"].synthDoneSpeaking.listeners, [])

    def test_read_unit_uses_virtual_cursor_even_when_focus_has_no_text(self):
        self.plugin._readCaretUnit("word")
        self.assertIn("S1Ip", self.raw[-1][0])
        self.assertEqual(self.doc.units, ["word"])

    def test_say_all_stops_when_document_changes(self):
        self.plugin.script_fluentSayAll(self.gesture)
        self.caret = Document(["different page"])
        self.plugin._sayAllAdvance()
        self.assertFalse(self.plugin._sayAllActive)
        self.assertEqual(self.doc.moves, [])
        self.assertEqual(len(self.raw), 1)

    def test_stale_completion_and_blank_line_callbacks_cannot_move_new_session(self):
        for blank in (False, True):
            with self.subTest(blank=blank):
                self.doc.index = 0
                self.doc.lines[0] = "" if blank else "ʃɪp"
                self.plugin.script_fluentSayAll(self.gesture)
                if blank:
                    old_fn, old_args = self.later.pop()
                else:
                    self.plugin._onSynthDone()
                    old_fn, old_args = self.after.pop()
                self.plugin.script_fluentSayAll(self.gesture)
                old_fn(*old_args)
                self.assertEqual(self.doc.index, 0)
                self.assertTrue(self.plugin._sayAllActive)

    def test_speech_off_beeps_and_on_demand_never_reach_either_synth(self):
        calls = []
        commands = NS(script_sayAll=lambda g: calls.append(("caret", g)),
                      script_review_sayAll=lambda g: calls.append(("review", g)))
        with patch.dict(sys.modules, {"globalCommands": NS(commands=commands)}):
            for mode in (SpeechMode.off, SpeechMode.beeps, SpeechMode.onDemand):
                with self.subTest(mode=mode):
                    self.state.speechMode = mode
                    calls.clear()
                    self.assertFalse(self.p.speakAnnotated("PRIVATE content"))
                    self.assertFalse(self.p._espeakSpeak("PRIVATE content"))
                    self.assertFalse(self.p.speakIpaFluent("ʃɪp"))
                    self.assertFalse(self.p.speakFluentText("ʃɪp"))
                    self.assertFalse(self.plugin._speakLineDirect("PRIVATE content"))
                    # Say all is NVDA's own in these modes (on-demand speaks it).
                    self.plugin.script_fluentSayAll(self.gesture)
                    self.plugin.script_fluentReviewSayAll(self.gesture)
                    self.assertEqual(calls, [("caret", self.gesture), ("review", self.gesture)])
                    self.assertFalse(self.plugin._sayAllActive)
        self.assertEqual(self.nativeCalls, [])
        self.assertEqual(self.raw, [])
        self.assertFalse(self.synth.backquoteVoiceTags)

    def test_say_all_outside_text_uses_nvda_say_all_instead_of_typing_the_key(self):
        calls = []
        commands = NS(script_sayAll=lambda g: calls.append("caret"),
                      script_review_sayAll=lambda g: calls.append("review"))
        def noText(position):
            raise NotImplementedError("no caret here")
        self.caret = NS(makeTextInfo=noText)
        def noReview():
            raise RuntimeError("no review position")
        self.modules["api"].getReviewPosition = noReview
        with patch.dict(sys.modules, {"globalCommands": NS(commands=commands)}):
            self.plugin.script_fluentSayAll(self.gesture)
            self.plugin.script_fluentReviewSayAll(self.gesture)
        self.assertEqual(calls, ["caret", "review"])
        self.assertEqual(self.nativeCalls, [])   # NVDA+key never sent to the app
        self.assertFalse(self.plugin._sayAllActive)
        self.assertEqual(self.raw, [])

    # ----- IBM TTS: settings and language are always handed back -----

    def test_backquote_setting_is_on_only_while_the_driver_speaks(self):
        during = []
        self.synth.speak = lambda seq: during.append((seq, self.synth.backquoteVoiceTags))
        self.assertTrue(self.p.speakAnnotated("`[.S1Ip]"))
        self.assertEqual(during, [(["`[.S1Ip]"], True)])
        self.assertFalse(self.synth.backquoteVoiceTags)
        # A user who switches it on deliberately keeps it.
        self.synth.backquoteVoiceTags = True
        self.assertTrue(self.p.speakAnnotated("`[.S1Ip]"))
        self.assertTrue(self.synth.backquoteVoiceTags)

    def test_backquote_setting_restored_when_the_driver_fails(self):
        def fail(seq):
            raise RuntimeError("PRIVATE driver failure")
        self.synth.speak = fail
        self.assertFalse(self.p.speakAnnotated("`[.S1Ip]"))
        self.assertFalse(self.synth.backquoteVoiceTags)
        self.assertNotIn("PRIVATE", repr(self.logs))

    def test_setting_left_on_by_older_versions_is_switched_off_exactly_once(self):
        settings = self.config / "accessiblePhoneticsPlayback.json"
        settings.write_text(json.dumps({"dialect": "ga"}), encoding="utf-8")
        self.synth.backquoteVoiceTags = True          # left on by 2.0.7 or older
        p = self.load()
        p.GlobalPlugin()                              # NVDA starts the add-on
        self.assertFalse(self.synth.backquoteVoiceTags)
        saved = json.loads(settings.read_text(encoding="utf-8"))
        self.assertEqual(saved, {"dialect": "ga", "backquoteSavedSettingRepaired": True})
        # Turned on deliberately afterwards: never touched again, even after
        # playback or an NVDA restart.
        self.synth.backquoteVoiceTags = True
        self.assertTrue(p.speakAnnotated("`[.S1Ip]"))
        p = self.load()
        p.GlobalPlugin()
        self.assertTrue(p.speakAnnotated("`[.S1Ip]"))
        self.assertTrue(self.synth.backquoteVoiceTags)
        # Changing the dialect keeps the repair record.
        p.setDialect("rp")
        saved = json.loads(settings.read_text(encoding="utf-8"))
        self.assertEqual(saved, {"dialect": "rp", "backquoteSavedSettingRepaired": True})

    def test_the_repair_reaches_nvdas_saved_setting_so_a_reload_cannot_undo_it(self):
        # Found on the owner's NVDA: off in the driver, still on in NVDA's settings,
        # so it came back whenever the driver reloaded, and was never tried again.
        settings = self.config / "accessiblePhoneticsPlayback.json"
        settings.write_text(json.dumps({"dialect": "ga"}), encoding="utf-8")
        saved_setting = self.modules["config"].conf["speech"][self.synth.name]
        saved_setting["backquoteVoiceTags"] = True
        self.synth.backquoteVoiceTags = True
        p = self.load()
        p.GlobalPlugin()
        self.assertFalse(saved_setting["backquoteVoiceTags"])
        self.synth.backquoteVoiceTags = saved_setting["backquoteVoiceTags"]   # a reload
        self.assertFalse(self.synth.backquoteVoiceTags)

    def test_an_install_with_only_the_old_repair_record_is_repaired_once_more(self):
        settings = self.config / "accessiblePhoneticsPlayback.json"
        settings.write_text(json.dumps({"dialect": "ga", "backquoteTagsRepaired": True}), encoding="utf-8")
        saved_setting = self.modules["config"].conf["speech"][self.synth.name]
        saved_setting["backquoteVoiceTags"] = True
        self.synth.backquoteVoiceTags = True
        p = self.load()
        p.GlobalPlugin()
        self.assertFalse(self.synth.backquoteVoiceTags)
        self.assertFalse(saved_setting["backquoteVoiceTags"])
        self.assertEqual(json.loads(settings.read_text(encoding="utf-8")),
            {"dialect": "ga", "backquoteSavedSettingRepaired": True})

    def test_a_repair_that_cannot_reach_the_saved_setting_is_tried_again(self):
        settings = self.config / "accessiblePhoneticsPlayback.json"
        settings.write_text(json.dumps({"dialect": "ga"}), encoding="utf-8")
        self.modules["config"].conf.pop("speech")
        self.synth.backquoteVoiceTags = True
        p = self.load()
        p.GlobalPlugin()
        self.assertEqual(json.loads(settings.read_text(encoding="utf-8")), {"dialect": "ga"})
        self.assertTrue(self.logs)

    def test_repair_waits_until_ibm_tts_is_in_use(self):
        (self.config / "accessiblePhoneticsPlayback.json").unlink()   # a first start
        self.synth = NS(name="espeak")
        p = self.load()
        plugin = p.GlobalPlugin()
        self.assertFalse((self.config / "accessiblePhoneticsPlayback.json").exists())
        ibm = NS(name="ibmeci", backquoteVoiceTags=True, speak=self.raw.append)
        plugin._onSynthChanged(synth=ibm, audioOutputDevice=None, isFallback=False)
        self.assertFalse(ibm.backquoteVoiceTags)

    def test_playback_hands_the_engine_back_in_the_users_own_language(self):
        for voice, closing in (("65536", "`l1.0"), ("65537", "`l1.1"),
                               (str(0x20000), "`l2.0"), (str(0x60100), "`l6.0.1")):
            with self.subTest(voice=voice):
                self.synth.voice = voice
                for dialect, opening in (("rp", "`l1.1"), ("ga", "`l1.0")):
                    self.p._dialect = dialect
                    annotation = self.p.build_annotation("ʃɪp")
                    self.assertTrue(annotation.startswith(opening + " "))
                    self.assertIn(" " + closing + " ", annotation)
                    mixed = self.p.buildMixedUtterance("plain ʃɪp plain")
                    self.assertIn(" " + closing + " ", mixed)
        del self.synth.voice   # unknown voice: American English, as before
        self.p._dialect = "rp"
        self.assertIn(" `l1.0 ", self.p.build_annotation("ʃɪp"))

    def test_document_backquotes_never_reach_the_engine(self):
        for line in ("code `vv0 and ʃɪp", "ʃɪp `l2.0 kæt", "`vh100 ʃɪp`"):
            with self.subTest(line=line):
                utterance = self.p.buildMixedUtterance(line)
                for command in ("`vv0", "`l2.0", "`vh100"):
                    self.assertNotIn(command, utterance)
                self.assertIn("`[.S1Ip]", utterance)

    # ----- telling English words from IPA in mixed lines -----

    def kinds(self, line):
        return [(token, isIpa) for token, _core, _trail, isIpa in self.p._tokenKinds(line)]

    def test_english_words_beside_transcriptions_stay_english(self):
        cases = {
            "the word /ʃɪp/ is here": ["/ʃɪp/"],
            "we /ʃɪp/ then /ʃiːp/": ["/ʃɪp/", "/ʃiːp/"],
            "he said /bed/": ["/bed/"],
            "the ʃɪp": ["ʃɪp"],
            "her ʃɪp": ["ʃɪp"],
            "she sells /ʃiː selz/": ["/ʃiː", "selz/"],
            "tell me /tel miː/": ["/tel", "miː/"],
            "/test/ and /pen/ rhyme with best": ["/test/", "/pen/"],
            "the vowel in /bed/ is e": ["/bed/"],
            "ʃɪp and/or ʃiːp": ["ʃɪp", "ʃiːp"],
            "on 10/21/2026 ʃɪp": ["ʃɪp"],
            "see https://x.com/ ʃɪp": ["ʃɪp"],
            "[ʃɪp] and [ʃiːp]": ["[ʃɪp]", "[ʃiːp]"],
        }
        for line, ipa in cases.items():
            with self.subTest(line=line):
                self.assertEqual([t for t, isIpa in self.kinds(line) if isIpa], ipa)
        utterance = self.p.buildMixedUtterance("the word /ʃɪp/ is here")
        self.assertTrue(utterance.startswith("the word "))
        self.assertTrue(utterance.endswith(" is here"))
        self.assertEqual(self.p.buildEspeakUtterance("we /ʃɪp/ then /ʃiːp/"),
                         "we " + rp("[[S'Ip]]") + " then " + rp("[[S'i:p]]"))

    def test_transcription_lines_stay_one_connected_transcription(self):
        for line in ("ðɪs ɪz ə test.", "/ðɪs ɪz ə test/", "1. ðɪs ɪz ə test.",
                     "bed /bed/ test", "/e/", "/r/", "[ʃɪp]"):
            with self.subTest(line=line):
                words = [(t, k) for t, k in self.kinds(line) if any(c.isalpha() for c in t)]
                self.assertTrue(all(k for _t, k in words), words)
        utterance = self.p.buildMixedUtterance("ðɪs ɪz ə test.")
        self.assertEqual(utterance.count("`l1.1"), 1)   # no dialect flip mid-line

    def test_every_curriculum_transcription_still_reads_entirely_as_ipa(self):
        data = NS()
        exec((ROOT / "addon/globalPlugins/ipaTrainer/data.py").read_text(encoding="utf-8"), data.__dict__)
        lines = [" ".join(v[0] for v in words) for _p, words in data.SENTENCES + data.PARAGRAPHS]
        lines += [ipa for ipa, _a in data.RECOG_SMALL + data.RECOG_PAIRS + data.RECOG_SENTENCES]
        lines += [accept[0] for _p, accept in
                  data.WORDS_SMALL + data.WORDS_PAIRS + data.WORDS_BIG + data.WORDS_WEAK]
        self.assertEqual(len(lines), 90)
        for line in lines:
            with self.subTest(line=line):
                self.assertTrue(all(isIpa for _t, isIpa in self.kinds(line)))

    def test_typed_word_and_trainer_playback_always_treat_input_as_ipa(self):
        self.synth = NS(name="espeak")
        self.assertTrue(self.p.speakIpaFluent("ðə test"))
        self.assertEqual(self.raw[-1], rp("[[D@]] [[t'Est]]"))
        self.assertEqual(self.p.buildEspeakIpa("the"), rp("[[th'E]]"))

    def test_secondary_stress_alone_is_promoted_so_ibm_can_play_it(self):
        self.assertEqual(self.p._sprBracket("ˌʌndəstænd"), "`[.1HndxstAnd]")
        self.assertEqual(self.p._sprBracket("ˌfəʊtəgrɑːf"), "`[.1fotxgraf]")
        self.assertEqual(self.p._sprBracket("ˌʌndəˈstænd"), "`[.2Hndx1stAnd]")
        self.assertEqual(self.p._sprBracket("ˌʃɪp"), "`[.2SIp]")   # one syllable: valid

    # ----- the weak vowels: plain i (happy) and plain u (thank you) -----
    # The forms below were checked on the real IBM TTS engine and NVDA's eSpeak:
    # both say "happy" and "influence" with these same unstressed vowels.

    def test_weak_vowels_are_played_not_dropped(self):
        cases = {
            "ˈhæpi": ("`[.1hAp0i]", "[['hap%i]]"),
            "ˈleɪzi": ("`[.1lez0i]", "[['leIz%i]]"),
            "ˈɪnfluəns": ("`[.1Infl0uxns]", "[['Infl%u:@ns]]"),
            "ˈænjuəl": ("`[.1Any0uxl]", "[['anj%u:@l]]"),
            "ˌsɪtʃuˈeɪʃən": ("`[.2sIC0u1eSxn]", "[[,sItS%u:'eIS@n]]"),
        }
        for dialect in ("rp", "ga"):
            self.p._dialect = dialect
            for ipa, (ibm, espeak) in cases.items():
                with self.subTest(dialect=dialect, ipa=ipa):
                    self.assertEqual(self.p._sprBracket(ipa), ibm)
                    self.assertEqual(self.p._espeakWord(ipa), espeak)
        self.assertEqual(self.p._sprBracket("ˈlaɪbrəri"), "`[.1lYbrR0i]")   # American ər
        self.assertEqual(self.p._espeakWord("ˈlaɪbrəri"), "[['laIbr3%i]]")
        self.p._dialect = "rp"
        self.assertEqual(self.p._sprBracket("ˈlaɪbrəri"), "`[.1lYbrxr0i]")
        self.assertEqual(self.p._espeakWord("ˈlaɪbrəri"), "[['laIbr@r%i]]")

    def test_weak_vowels_never_take_the_default_stress(self):
        for ipa, ibm, espeak in (
                ("hæpi", "`[.h1Ap0i]", "[[h'ap%i]]"),
                ("peni", "`[.p1En0i]", "[[p'En%i]]"),
                ("riækt", "`[.r0i1Akt]", "[[r%i'akt]]"),
                ("ju", "`[.y0u]", "[[j%u:]]"),
                ("ði", "`[.D0i]", "[[D%i]]"),
                ("i", "`[.0i]", "[[%i]]"),
                ("u", "`[.0u]", "[[%u:]]")):
            with self.subTest(ipa=ipa):
                self.assertEqual(self.p._sprBracket(ipa), ibm)
                self.assertEqual(self.p._espeakWord(ipa), espeak)
        # Typed secondary stress alone is still promoted past the no-stress digit.
        self.assertEqual(self.p._sprBracket("ˌhæpi"), "`[.1hAp0i]")

    def test_forms_ibm_tts_would_spell_out_are_never_sent(self):
        # On the real engine `[.1s0it0i] (a stress digit and a no-stress digit in
        # one syllable) and `[.t0ik0i] (no primary stress) are spelled out.
        for dialect, ipa, ibm, espeak in (
                ("rp", "ˈsiti", "`[.1sit0i]", "[['si:t%i]]"),
                ("rp", "ˈsi", "`[.1si]", "[['si:]]"),
                ("rp", "tiki", "`[.t1ik0i]", "[[t'ik%i]]"),
                ("rp", "tikə", "`[.t1ikx]", "[[t'ik@]]"),
                ("rp", "təki", "`[.t1xk0i]", "[[t'@k%i]]"),
                ("ga", "ˈsiti", "`[.1sit0i]", "[['si:t%i]]"),
                ("ga", "tʌˈki", "`[.tH1ki]", "[[tV'ki:]]")):
            with self.subTest(dialect=dialect, ipa=ipa):
                self.p._dialect = dialect
                self.assertEqual(self.p._sprBracket(ipa), ibm)
                if espeak:
                    self.assertEqual(self.p._espeakWord(ipa), espeak)

    def test_american_books_plain_i_and_u_are_long_only_where_stressed(self):
        self.p._dialect = "ga"
        for ipa, ibm, espeak in (
                ("ʃi", "`[.S1i]", "[[S'i:]]"),         # she
                ("zu", "`[.z1u]", "[[z'u:]]"),         # zoo
                ("ju", "`[.y1u]", "[[j'u:]]"),         # you
                ("riˈækt", "`[.r0i1Akt]", "[[r%i'akt]]"),
                ("hæpi", "`[.h1Ap0i]", "[[h'ap%i]]")):
            with self.subTest(ipa=ipa):
                self.assertEqual(self.p._sprBracket(ipa), ibm)
                self.assertEqual(self.p._espeakWord(ipa), espeak)
        # The other American bare letters still need a real IPA symbol beside them.
        self.assertEqual(self.p._sprBracket("ˈhomi"), "`[.1hom0i]")
        self.assertEqual(self.p._espeakWord("ˈdeti"), "[['deIt%i]]")

    def test_long_and_short_vowels_are_unchanged(self):
        for dialect in ("rp", "ga"):
            self.p._dialect = dialect
            for ipa, ibm, espeak in (
                    ("ˈhæpiː", "`[.1hApi]", "[['hapi:]]"),
                    ("ˈhæpɪ", "`[.1hApI]", "[['hapI]]"),
                    ("ʃiːp", "`[.S1ip]", "[[S'i:p]]"),
                    ("ʃɪp", "`[.S1Ip]", "[[S'Ip]]"),
                    ("fuːd", "`[.f1ud]", "[[f'u:d]]"),
                    ("bʊk", "`[.b1Uk]", "[[b'Uk]]")):
                with self.subTest(dialect=dialect, ipa=ipa):
                    self.assertEqual(self.p._sprBracket(ipa), ibm)
                    self.assertEqual(self.p._espeakWord(ipa), espeak)

    def test_plain_i_and_u_do_not_turn_english_words_into_ipa(self):
        cases = {
            "ʃɪp is big": ["ʃɪp"],
            "ʃɪp in it": ["ʃɪp"],
            "ʃɪp up but us": ["ʃɪp"],
            "the word ˈhæpi is here": ["ˈhæpi"],
            "/ʃɪp/ and him": ["/ʃɪp/"],
            "he hid the /ˈmʌni/": ["/ˈmʌni/"],
        }
        for line, ipa in cases.items():
            with self.subTest(line=line):
                self.assertEqual([t for t, isIpa in self.kinds(line) if isIpa], ipa)
        utterance = self.p.buildMixedUtterance("ʃɪp is big")
        self.assertTrue(utterance.endswith(" is big"))

    def test_weak_vowel_transcriptions_read_as_ipa(self):
        for line in ("ˈhæpi", "/peni/", "/ju/", "/i/", "/u/", "[i]", "θæŋk ju",
                     "ðə peni ɪz red", "ˈveri ˈhæpi."):
            with self.subTest(line=line):
                self.assertTrue(all(isIpa for _t, isIpa in self.kinds(line)))
        utterance = self.p.buildMixedUtterance("ðə kæt ɪz ˈhæpi.")
        self.assertIn("`[.1hAp0i].", utterance)
        self.assertEqual(utterance.count("`l1.1"), 1)   # still one connected block
        self.assertEqual(self.p.buildEspeakUtterance("θæŋk ju"), rp("[[T'aNk]] [[j%u:]]"))

    def test_every_sound_the_trainer_teaches_reaches_the_engines_validly(self):
        data = NS()
        exec((ROOT / "addon/globalPlugins/ipaTrainer/data.py").read_text(encoding="utf-8"), data.__dict__)
        words = set()
        for _p, accept in data.WORDS_SMALL + data.WORDS_PAIRS + data.WORDS_BIG + data.WORDS_WEAK:
            for form in accept:
                words.update(form.split())
        for _p, sentence in data.SENTENCES + data.PARAGRAPHS:
            for variants in sentence:
                words.update(variants)
        for ipa, _a in data.RECOG_SMALL + data.RECOG_PAIRS + data.RECOG_SENTENCES:
            words.update(ipa.split())
        words.update(entry[0] for entry in data.ALL_KEYS + data.GA_KEYS
                     if any(ch in self.p._VOWEL_LETTERS for ch in entry[0]))
        vowel = "[%s]" % "".join(sorted(self.p.SPR_VOWELS))
        for dialect in ("rp", "ga"):
            self.p._dialect = dialect
            for word in sorted(words):
                with self.subTest(dialect=dialect, word=word):
                    position = 0
                    while position < len(word):   # no letter is skipped silently
                        if word[position:position + 2] in self.p.IPA_TO_SPR:
                            position += 2
                        else:
                            self.assertTrue(word[position] in self.p.IPA_TO_SPR
                                            or word[position] in self.p.PLAIN_VOWEL_SPR)
                            position += 1
                    for spr in re.findall(r"`\[\.([^\]]*)\]", self.p._sprBracket(word)):
                        # IBM TTS spells out what breaks these two rules.
                        self.assertNotRegex(spr, r"[12][^%s]*0" % vowel[1:-1])
                        if len(re.findall(vowel, spr)) > 1:
                            self.assertRegex(spr, "1")
                        # IBM TTS's British SPR input lengthens stressed E and I
                        # before r + vowel (/ˈmeri/ plays as "Mary").
                        if dialect == "rp":
                            self.assertNotRegex(spr, "[12][^%s]*[EIU]r%s" % (vowel[1:-1], vowel))
                    self.assertIsNotNone(self.p._espeakWord(word))

    # ----- plain a: the vowel of cat, as Oxford's dictionaries write it -----

    def test_plain_a_plays_as_the_vowel_of_cat(self):
        for dialect in ("rp", "ga"):
            self.p._dialect = dialect
            for ipa, ibm, espeak in (
                    ("ˈhapi", "`[.1hAp0i]", "[['hap%i]]"),
                    ("kat", "`[.k1At]", "[[k'at]]"),
                    ("ðat", "`[.D1At]", "[[D'at]]"),
                    ("a", "`[.1A]", "[['a]]")):
                with self.subTest(dialect=dialect, ipa=ipa):
                    self.assertEqual(self.p._sprBracket(ipa), ibm)
                    self.assertEqual(self.p._espeakWord(ipa), espeak)
        # It sounds just like the same word written with ash.
        self.p._dialect = "rp"
        self.assertEqual(self.p._sprBracket("ˈhapi"), self.p._sprBracket("ˈhæpi"))
        self.assertEqual(self.p._espeakWord("ˈhapi"), self.p._espeakWord("ˈhæpi"))

    def test_diphthongs_and_long_a_vowels_keep_their_sound(self):
        for ipa, ibm, espeak in (
                ("maɪ", "`[.m1Y]", "[[m'aI]]"),
                ("naʊ", "`[.n1W]", "[[n'aU]]"),
                ("kɑːt", "`[.k1at]", "[[k'A:t]]"),
                ("kæt", "`[.k1At]", "[[k'at]]")):
            with self.subTest(ipa=ipa):
                self.assertEqual(self.p._sprBracket(ipa), ibm)
                self.assertEqual(self.p._espeakWord(ipa), espeak)

    def test_plain_a_does_not_turn_english_words_into_ipa(self):
        cases = {
            "ʃɪp and a man": ["ʃɪp"],
            "ʃɪp at a bad man": ["ʃɪp"],
            "a ʃɪp": ["ʃɪp"],
            "ðə kat": ["ðə"],
            "a. ʃɪp b. ʃiːp": ["ʃɪp", "ʃiːp"],
        }
        for line, ipa in cases.items():
            with self.subTest(line=line):
                self.assertEqual([t for t, isIpa in self.kinds(line) if isIpa], ipa)
        self.assertTrue(self.p.buildMixedUtterance("ʃɪp and a man").endswith(" and a man"))

    def test_slashes_and_brackets_say_every_plain_vowel_is_ipa(self):
        for line in ("/kat/ ʃɪp", "/a/ ʃɪp", "[a] ʃɪp", "/bit/ ʃɪp", "/sun/ ʃɪp", "[bak] ʃɪp"):
            with self.subTest(line=line):
                self.assertTrue(all(isIpa for _t, isIpa in self.kinds(line)))
        self.assertIn("`[.k1At]", self.p.buildMixedUtterance("/kat/ ʃɪp"))
        # A slash inside a word still does not make a transcription of it.
        for line, ipa in (("ʃɪp and/or ʃiːp", ["ʃɪp", "ʃiːp"]),
                          ("x.com/a/b ʃɪp", ["ʃɪp"])):
            with self.subTest(line=line):
                self.assertEqual([t for t, isIpa in self.kinds(line) if isIpa], ipa)

    # ----- a word with no vowel: IBM TTS spells out any SPR without one -----

    CONSONANT_CHART = "p b t d k g m n ŋ f v θ ð s z ʃ ʒ h tʃ dʒ l r j w"

    def assertEverySprHasAVowel(self, utterance):
        for spr in re.findall(r"`\[\.([^\]]*)\]", utterance):
            self.assertTrue(any(ch in self.p.SPR_VOWELS or ch == "N" for ch in spr), spr)

    def test_a_word_with_no_vowel_never_reaches_ibm_as_an_spr(self):
        for dialect in ("rp", "ga"):
            self.p._dialect = dialect
            for ipa in ("ʃ", "p", "st", "tʃ", "dʒ", "j", "ŋk", "ʃt", "ɾ", "ʔ", "ʍ", "ˈ", "ˌp", "ː", "̩", "pː"):
                with self.subTest(dialect=dialect, ipa=ipa):
                    self.assertIsNone(self.p._sprBracket(ipa))
            for line in (self.CONSONANT_CHART, "ʃɪp s ʃiːp", "/s/ and /ʃ/", "ˈ ˌ", "ɾ ʔ ʍ ̩"):
                with self.subTest(dialect=dialect, line=line):
                    self.assertEverySprHasAVowel(self.p.buildMixedUtterance(line))
                    annotation = self.p.build_annotation(line)
                    self.assertEverySprHasAVowel(annotation)
        # A syllabic consonant is a syllable of its own, and still plays.
        self.p._dialect = "rp"
        self.assertEqual(self.p._sprBracket("n̩"), "`[.xn]")
        self.p._dialect = "ga"
        self.assertEqual(self.p._sprBracket("n̩"), "`[.N]")

    def test_a_word_with_no_vowel_is_spoken_by_its_symbols_names(self):
        for word, names in (
                ("ʃ", "esh"), ("ŋ", "eng"), ("θ", "theta"), ("ð", "eth"), ("ʒ", "ezh"),
                ("tʃ", "ch sound"), ("dʒ", "j, the jam sound"), ("j", "y, the yes sound"),
                ("p", "p"), ("st", "s t"), ("ʃt", "esh t"), ("ɡ", "g"), ("ɹ", "r"),
                ("ɾ", "flap"), ("ʔ", "glottal stop"), ("ʍ", "voiceless w"),
                ("ˈ", "primary stress"), ("ˌ", "secondary stress"), ("ː", "long"), ("̩", "syllabic"),
                ("123", ""), ("", "")):
            with self.subTest(word=word):
                self.assertEqual(self.p._symbolNames(word), names)

    def test_typing_one_consonant_then_space_says_its_name(self):
        self.assertTrue(self.p.speakIpaFluent("ʃ"))
        self.assertIn("`l1.1 esh ", self.raw[-1][0])
        self.assertNotIn("`[", self.raw[-1][0])
        self.assertTrue(self.p.speakIpaFluent("ˈ"))
        self.assertIn("primary stress", self.raw[-1][0])
        self.assertFalse(self.p.speakIpaFluent("123"))   # nothing to say

    def test_a_consonant_chart_reads_as_one_block_of_names(self):
        utterance = self.p.buildMixedUtterance(self.CONSONANT_CHART)
        self.assertEqual(utterance.count("`l1.1"), 1)   # no language-switch pauses
        self.assertNotIn("`[", utterance)
        self.assertIn("p, b, t, d, k, g, m, n, eng, f, v, theta, eth, s, z, esh, ezh, h, ch sound, "
                      "j, the jam sound, l, r, y, the yes sound, w,", utterance)

    def test_a_vowel_chart_reads_as_one_block_with_its_lone_e_as_a_vowel(self):
        utterance = self.p.buildMixedUtterance("iː ɪ e æ ɑː ɒ ɔː ʊ uː ʌ ɜː ə")
        self.assertEqual(utterance.count("`l1.1"), 1)
        # The commas stop IBM TTS linking neighbouring vowels with an r.
        self.assertIn("`[.1a], `[.1@], `[.1c], `[.1U],", utterance)
        self.assertIn("`[.1I], `[.1E], `[.1A],", utterance)
        # English words ending in e or r still stay English beside a transcription.
        self.assertEqual([t for t, isIpa in self.kinds("he her ʃɪp") if isIpa], ["ʃɪp"])

    def test_a_lone_symbol_in_a_sentence_keeps_its_punctuation_and_neighbours(self):
        utterance = self.p.buildMixedUtterance("/ʃ/ is a fricative, /ʃɪp/ has it.")
        self.assertTrue(utterance.startswith("`l1.1 esh `l"))
        self.assertIn(" is a fricative, ", utterance)
        self.assertIn("`[.S1Ip]", utterance)
        self.assertIn("esh, theta", self.p.buildMixedUtterance("/ʃ/, /θ/"))

    def test_abbreviations_with_no_vowel_stay_english(self):
        for line, ipa in (("ʃɪp vs ʃiːp", ["ʃɪp", "ʃiːp"]),
                          ("ʃɪp 5 km", ["ʃɪp"]),
                          ("/st/ ʃɪp", ["/st/", "ʃɪp"])):
            with self.subTest(line=line):
                self.assertEqual([t for t, isIpa in self.kinds(line) if isIpa], ipa)
        self.assertIn(" vs ", self.p.buildMixedUtterance("ʃɪp vs ʃiːp"))
        self.assertIn("s t", self.p.buildMixedUtterance("/st/ ʃɪp"))

    def test_espeak_reads_a_line_by_name_and_plays_a_typed_consonant(self):
        self.synth = NS(name="espeak")
        # In a line: a consonant alone is all but silent on eSpeak.
        for ipa, names in (("ʃ", "esh"), ("p", "p"), ("r", "r"), ("tʃ", "ch sound"),
                           ("ʔ", "glottal stop"), ("ˈ", "primary stress"),
                           ("ː", "long"), ("̩", "syllabic")):
            with self.subTest(ipa=ipa):
                self.assertEqual(self.p.buildEspeakUtterance(ipa + " ʃɪp"), rp(names + " [[S'Ip]]"))
        self.assertEqual(self.p.buildEspeakUtterance("/ʃ/ is a fricative"), rp("esh") + " is a fricative")
        self.assertEqual(self.p.buildEspeakUtterance("n̩ ʃɪp"), rp("[[@n]] [[S'Ip]]"))
        # Typed: the key has just said the name, so Space plays what sound there is.
        for ipa, expected in (("ʃ", "[[S]]"), ("p", "[[p]]"), ("tʃ", "[[tS]]"),
                              ("ʔ", "glottal stop"), ("ˈ", "primary stress"), ("̩", "syllabic")):
            with self.subTest(ipa=ipa):
                self.assertEqual(self.p.buildEspeakIpa(ipa), rp(expected))
        self.assertTrue(self.p.speakIpaFluent("ʔ"))
        self.assertEqual(self.raw[-1], rp("glottal stop"))

    # ----- found by checking against the real engines -----

    def test_centering_diphthongs_are_sent_as_vowel_plus_r(self):
        # IBM TTS's British rules make these its own one-syllable Ix, Ex and Ux,
        # with audio the same length as its own word. Ix itself makes two syllables.
        for dialect in ("rp", "ga"):
            self.p._dialect = dialect
            for ipa, spr in (("hɪə", "`[.h1Ir]"), ("heə", "`[.h1Er]"), ("tʊə", "`[.t1Ur]"),
                             ("bɪəd", "`[.b1Ird]"), ("ɪə", "`[.1Ir]")):
                with self.subTest(dialect=dialect, ipa=ipa):
                    self.assertEqual(self.p._sprBracket(ipa), spr)
        self.p._dialect = "rp"
        self.assertEqual(self.p._sprBracket("ˈsɪəriəs"), "`[.1sIrr0ixs]")
        self.assertEqual(self.p._espeakWord("hɪə"), "[[h'i@]]")
        self.assertEqual(self.p._espeakWord("heə"), "[[h'e@]]")

    def test_a_stressed_short_vowel_before_r_gets_its_true_sound_on_ibm(self):
        # Only a word break stops IBM TTS making "Mary" of /ˈmeri/.
        for ipa, spr in (("ˈveri", "`[.1vE] `00 `[.r0i]"),
                         ("ˈvɛri", "`[.1vE] `00 `[.r0i]"),
                         ("ˈver.i", "`[.1vE] `00 `[.r0i]"),
                         ("ˈmɪrə", "`[.1mI] `00 `[.rx]"),
                         ("əˈmerɪkə", "`[.x1mE] `00 `[.r1Ikx]"),
                         ("ˈerə", "`[.1E] `00 `[.rx]"),
                         ("ˌerəˈneɪ", "`[.2E] `[.rx1ne]"),
                         ("veri", "`[.v1E] `00 `[.r0i]")):
            with self.subTest(ipa=ipa):
                self.assertEqual(self.p._sprBracket(ipa), spr)
        # Unstressed, or with no vowel after the r, it needs nothing.
        self.assertEqual(self.p._sprBracket("dɪˈrekt"), "`[.dI1rEkt]")
        self.assertEqual(self.p._sprBracket("hɪr"), "`[.h1Ir]")
        # American and eSpeak have no such rule.
        self.assertEqual(self.p._espeakWord("ˈveri"), "[['vEr%i]]")
        self.p._dialect = "ga"
        self.assertEqual(self.p._sprBracket("ˈvɛri"), "`[.1vEr0i]")

    def test_stress_marks_with_no_vowel_of_their_own_are_cleaned_up(self):
        # IBM TTS spells out a digit with no vowel after it, or two in one syllable.
        for ipa, spr in (("kæˈ", "`[.k1A]"), ("heəˈ", "`[.h1Er]"), ("æɪˈð", "`[.1AID]"),
                         ("ˈˌʃɪp", "`[.1SIp]"), ("ˌˌeə", "`[.2Er]"), ("ˈrˌɑːnɝ", "`[.1ranR]"),
                         ("ˈfəʊˈtəʊ", "`[.1fo1to]"), ("kæiˈ", "`[.k1A0i]")):
            with self.subTest(ipa=ipa):
                self.assertEqual(self.p._sprBracket(ipa), spr)

    def test_other_ways_of_writing_a_symbol_sound_the_same(self):
        for written, standard in (("ʧɪp", "tʃɪp"), ("ʤæm", "dʒæm"), ("t͡ʃɪp", "tʃɪp"), ("d͜ʒæm", "dʒæm"),
                                  ("fɪɫ", "fɪl"), ("ʃi:p", "ʃiːp"), ("ˈkɑ:t", "ˈkɑːt"), ("su:p", "suːp"),
                                  ("ɪn'fɔːm", "ɪnˈfɔːm"), ("ɪn’fɔːm", "ɪnˈfɔːm"), ("ˈHæpi", "ˈhæpi"),
                                  ("kαːt", "kɑːt"), ("bεd", "bɛd"), ("gυd", "gʊd"), ("ǝbaʊt", "əbaʊt"),
                                  ("ˈɐp", "ˈʌp"), ("ʉːd", "uːd"), ("ŋ̍", "ŋ̩")):
            with self.subTest(written=written):
                self.assertEqual(self.p._sprBracket(written), self.p._sprBracket(standard))
                self.assertEqual(self.p._espeakWord(written), self.p._espeakWord(standard))
        self.assertEqual(self.p._symbolNames("ʧ"), "ch sound")
        self.assertEqual(self.p._symbolNames("ʤ"), "j, the jam sound")
        # An apostrophe with no vowel after it is not a stress mark.
        self.assertEqual(self.p._sprBracket("ʃɪp's"), "`[.S1Ips]")

    def test_a_plain_colon_after_a_vowel_is_a_length_mark(self):
        self.assertIn("`[.S1i]", self.p.buildMixedUtterance("ʃi:"))
        self.assertEqual(self.p._espeakWord("ʃi:"), "[[S'i:]]")
        self.assertIn("`[.S1i]:", self.p.buildMixedUtterance("ʃiː:"))    # a real colon after it
        self.assertIn("`[.S1Ip]:", self.p.buildMixedUtterance("ʃɪp:"))   # after a consonant, punctuation
        self.assertEqual(self.p._splitTrailingPunct("note:"), ("note", ":"))

    def test_oxfords_optional_r_is_only_said_in_american(self):
        self.assertEqual(self.p._sprBracket("ˈfɑːðə(r)"), self.p._sprBracket("ˈfɑːðə"))
        self.assertEqual(self.p._espeakWord("ˈfɑːðə(r)"), self.p._espeakWord("ˈfɑːðə"))
        self.assertEqual(self.p.buildEspeakIpa("/ˈfɑːðə(r)/"), rp("[['fA:D@]]"))
        self.p._dialect = "ga"
        self.assertEqual(self.p._sprBracket("ˈbʌtər"), "`[.1bHtR]")
        self.assertEqual(self.p._sprBracket("ˈbʌtə(r)"), "`[.1bHtR]")
        self.assertEqual(self.p._espeakWord("ˈbʌtə(r)"), "[['bVt3]]")

    def test_oxfords_other_vowels_and_the_remaining_plain_letters_play(self):
        for ipa, ibm, espeak in (("tʌɪm", "`[.t1Ym]", "[[t'aIm]]"),
                                 ("hɛː", "`[.h1Er]", "[[h'e@]]"),
                                 ("bəːd", "`[.b1Rd]", "[[b'3:d]]"),
                                 ("ˈsofa", "`[.1sofA]", "[['soUfa]]"),
                                 ("lɒx", "`[.l1@k]", "[[l'0x]]")):
            with self.subTest(ipa=ipa):
                self.assertEqual(self.p._sprBracket(ipa), ibm)
                self.assertEqual(self.p._espeakWord(ipa), espeak)
        self.assertEqual(self.p._sprBracket("ˈlʌɪbrəri"), "`[.1lYbrxr0i]")
        # Plain o stays English outside slashes, IPA inside them.
        self.assertEqual([t for t, isIpa in self.kinds("ʃɪp so go") if isIpa], ["ʃɪp"])
        self.assertEqual([t for t, isIpa in self.kinds("/go/ ʃɪp") if isIpa], ["/go/", "ʃɪp"])

    def test_words_joined_by_a_separator_stay_separate_words(self):
        for text in ("ʃɪp/ʃiːp", "/ʃɪp/–/ʃiːp/", "ʃɪp—ʃiːp", "ʃɪp,ʃiːp", "ʃɪp;ʃiːp", "ʃɪp→ʃiːp", "ʃɪp|ʃiːp", "ʃɪp=ʃiːp"):
            with self.subTest(text=text):
                self.assertIn("`[.S1Ip] `[.S1ip]", self.p.buildMixedUtterance(text))
                self.assertIn("`[.S1Ip] `[.S1ip]", self.p.build_annotation(text))
                self.assertEqual(self.p.buildEspeakUtterance(text), rp("[[S'Ip]] [[S'i:p]]"))
                self.assertEqual(self.p.buildEspeakIpa(text), rp("[[S'Ip]] [[S'i:p]]"))
        self.assertIn("`[.S1Ip] esh", self.p.buildMixedUtterance("ʃɪp/ʃ"))

    def test_foreign_words_with_letters_ipa_shares_are_not_transcriptions(self):
        for word in ("Encyclopædia", "Cæsar", "θεός", "Guðrún", "Færøerne", "Ægir", "ŋçx"):
            with self.subTest(word=word):
                self.assertFalse(self.p.containsIpa(word))
                self.assertFalse(self.p.containsIpa("the word %s here" % word))
        for word in ("kæt", "θɪn", "ðɪs", "sɪŋ", "θ", "ŋ", "mæn", "ðæt", "/θ/", "ʧ", "ɫ"):
            with self.subTest(word=word):
                self.assertTrue(self.p.containsIpa(word))
        self.assertEqual([t for t, isIpa in self.kinds("Encyclopædia ʃɪp") if isIpa], ["ʃɪp"])

    def test_every_espeak_phoneme_is_one_espeak_has(self):
        # NVDA's eSpeak has no @U: it was playing go as schwa + foot.
        for table in (self.p.IPA_TO_ESPEAK, self.p.ESPEAK_GA_OVERRIDES, self.p.PLAIN_SOUND_ESPEAK):
            self.assertNotIn("@U", table.values())
        self.assertEqual(self.p._espeakWord("gəʊ"), "[[g'oU]]")
        self.assertEqual(self.p.buildEspeakIpa("gəʊ"), rp("[[g'oU]]"))
        self.p._dialect = "ga"
        self.assertEqual(self.p._espeakWord("goʊ"), "[[g'oU]]")
        self.assertEqual(self.p._espeakWord("ˈbʌɾɚ"), "[['bVt#3]]")
        self.assertEqual(self.p._espeakWord("ˈkɪʔn̩"), "[['kI?n-]]")
        self.assertEqual(self.p._espeakWord("bɝd"), "[[b'3:d]]")
        self.p._dialect = "rp"
        self.assertEqual(self.p._espeakWord("ˈbʌtɚ"), "[['bVt3]]")
        self.assertEqual(self.p._espeakWord("ˈraɪɾə"), "[['raIt@]]")

    def test_espeak_speaks_each_dialect_in_its_own_voice(self):
        self.assertEqual(self.p.buildEspeakIpa("ʃɪp kæt"),
                         '<voice xml:lang="en-GB-x-rp">[[S\'Ip]] [[k\'at]] </voice>')
        self.p._dialect = "ga"
        self.assertEqual(self.p.buildEspeakIpa("ʃɪp kæt"),
                         '<voice xml:lang="en-US">[[S\'Ip]] [[k\'at]] </voice>')
        # Plain words stay in the user's own voice; connected IPA shares one tag.
        utterance = self.p.buildEspeakUtterance("the word ʃɪp kæt here.")
        self.assertEqual(utterance, 'the word <voice xml:lang="en-US">[[S\'Ip]] [[k\'at]] </voice> here.')
        self.assertEqual(self.p.buildEspeakIpa("123"), "")
        self.assertEqual(self.p.buildEspeakUtterance("plain words only"), "plain words only")

    def test_espeak_never_gets_a_closing_tag_straight_after_a_phoneme_block(self):
        # eSpeak reads the tag aloud if it follows ]] with no space.
        for text in ("ʃɪp", "ʃɪp.", "ʃɪp kæt,", "a ʃɪp b", self.CONSONANT_CHART):
            with self.subTest(text=text):
                self.assertNotRegex(self.p.buildEspeakUtterance(text), r"\]\]\S?</voice>")
                self.assertNotRegex(self.p.buildEspeakIpa(text), r"\]\]\S?</voice>")

    def test_fluent_reading_keeps_nvdas_field_information(self):
        calls = []

        def fields(info, *args, **kwargs):
            calls.append((args, kwargs))
            yield ["heading level 2", object()]
            yield [object(), info.text]
            return True
        self.speech.getTextInfoSpeech = fields
        info = NS(text="ʃɪp", expand=lambda unit: None)
        self.caret = NS(makeTextInfo=lambda position: info)
        self.plugin._readCaretUnit("line")
        self.assertEqual(calls[-1], ((), {"unit": "line", "reason": "caret"}))
        self.assertTrue(self.raw[-1][0].startswith("heading level 2 `l1.1"))
        self.assertIn("`[.S1Ip]", self.raw[-1][0])

    def test_browse_mode_fluent_reading_keeps_field_information_and_its_arguments(self):
        calls = []

        def fields(info, *args, **kwargs):
            calls.append((args, kwargs))
            yield ["link", info.text]
        self.speech.getTextInfoSpeech = fields
        self.focus = NS(treeInterceptor=self.doc, appModule=None)
        self.doc.lines[1] = "ʃɪp"
        self.plugin.script_fluentLine(self.gesture)
        self.assertEqual(calls[-1], ((), {"unit": "line", "reason": "caret"}))
        self.assertTrue(self.raw[-1][0].startswith("link `l1.1"))

    def test_say_all_keeps_field_information(self):
        self.speech.getTextInfoSpeech = lambda info, *a, **kw: iter([["list item", info.text]])
        self.plugin.script_fluentSayAll(self.gesture)
        self.assertTrue(self.raw[-1][0].startswith("list item `l1.1"))

    def test_broken_field_information_falls_back_to_the_text(self):
        def broken(info, *args, **kwargs):
            raise RuntimeError("PRIVATE ʃɪp")
        self.speech.getTextInfoSpeech = broken
        info = NS(text="ʃɪp", expand=lambda unit: None)
        self.caret = NS(makeTextInfo=lambda position: info)
        self.plugin._readCaretUnit("line")
        self.assertIn("`[.S1Ip]", self.raw[-1][0])
        self.assertNotIn("PRIVATE", str(self.logs))

    def test_reading_by_caret_keeps_braille_and_review_with_it(self):
        self.follow.clear()
        self.caret = NS(makeTextInfo=lambda position: Range(self.doc, 2))
        self.plugin._readCaretUnit("line")
        self.assertEqual(self.follow, ["typed word", "review", "braille", "vision"])
        self.assertEqual(self.logs, [])

    def test_reading_waits_for_the_caret_as_long_as_nvda_would(self):
        position = NS(mark="old")
        read = []
        self.plugin._readCaretUnit = read.append
        info = lambda p: NS(bookmark=position.mark)
        self.caret = NS(makeTextInfo=info)
        self.focus = NS(treeInterceptor=None, appModule=None, getScript=lambda g: None)
        sent = []
        gesture = NS(send=lambda: sent.append(True))
        self.plugin.script_fluentLine(gesture)
        self.assertEqual(sent, [True])
        fn, args = self.later.pop()
        fn(*args)                      # the application has not moved it yet
        self.assertEqual(read, [])
        fn, args = self.later.pop()
        position.mark = "new"
        fn(*args)
        self.assertEqual(read, ["line"])
        self.assertEqual(self.later, [])
        # A caret with nowhere to go is read when the time runs out (10 ms x 10).
        read.clear()
        self.plugin.script_fluentLine(gesture)
        tries = 0
        while self.later:
            fn, args = self.later.pop()
            fn(*args)
            tries += 1
        self.assertEqual(read, ["line"])
        self.assertEqual(tries, 11)
        # Only the latest key is read.
        read.clear()
        self.plugin.script_fluentLine(gesture)
        fn, args = self.later.pop()
        self.plugin.script_fluentLine(gesture)
        fn(*args)
        self.assertEqual((read, len(self.later)), ([], 1))

    def test_every_form_keeps_to_ibms_rules_on_random_input(self):
        import random
        symbols = ["æ", "e", "ɪ", "ɒ", "ʌ", "j", "dʒ", "ɑː", "iː", "aɪ", "əʊ", "uː", "ɔː", "ə", "ʊ", "ɜː", "eɪ", "ɔɪ",
                   "aʊ", "ɪə", "eə", "ʊə", "ŋ", "θ", "ð", "ʃ", "ʒ", "tʃ", "ˈ", "ˌ", "ɛ", "oʊ", "ɝ", "ɚ", "ɾ", "ʔ", "ʍ",
                   "̩", "i", "u", "p", "b", "t", "d", "k", "g", "m", "n", "s", "z", "h", "l", "r", "w", "a", "o", "x"]
        vowels = "".join(self.p.SPR_VOWELS)
        rng = random.Random(1)
        for dialect in ("rp", "ga"):
            self.p._dialect = dialect
            for _ in range(3000):
                word = "".join(rng.choice(symbols) for _ in range(rng.randint(1, 8)))
                bracket = self.p._sprBracket(word)
                if bracket is None:
                    continue
                for spr in re.findall(r"`\[\.([^\]]*)\]", bracket):
                    with self.subTest(dialect=dialect, word=word, spr=spr):
                        self.assertNotRegex(spr, "[012][^%s]*[012]" % vowels)
                        self.assertNotRegex(spr, "[012][^%sN]*$" % vowels)
                        count = len(re.findall("[%s]" % vowels, spr))
                        self.assertTrue(any(ch in vowels or ch == "N" for ch in spr))
                        if count > 1:
                            self.assertIn("1", spr)

    # ----- fluent keys defer to application-specific NVDA scripts -----

    def test_application_specific_navigation_runs_instead_of_fluent_reading(self):
        ran = []
        def script_changeSelection(gesture):
            ran.append(("object", gesture))
        def script_selectionChange(gesture):
            ran.append(("app", gesture))
        cell = NS(treeInterceptor=None, appModule=None,
                  getScript=lambda g: script_changeSelection)
        slide = NS(treeInterceptor=None, getScript=lambda g: None,
                   appModule=NS(getScript=lambda g: script_selectionChange))
        for focus, expected in ((cell, "object"), (slide, "app")):
            with self.subTest(expected=expected):
                ran.clear()
                self.later.clear()
                self.focus = focus
                gesture = NS(send=lambda: self.fail("NVDA's own script must handle the key"))
                self.plugin.script_fluentLine(gesture)
                self.assertEqual(ran, [(expected, gesture)])
                self.assertEqual(self.later, [])
                self.assertIs(self.speech.speakTextInfo, self.originalSpeech)

    def test_excel_style_worksheet_script_reaches_the_focused_cell(self):
        ran = []
        def script_changeSelection(gesture):
            ran.append(gesture)
        script_changeSelection.canPropagate = True
        def script_notPropagating(gesture):
            self.fail("only scripts NVDA lets propagate may come from ancestors")
        worksheet = NS(getScript=lambda g: script_changeSelection)
        window = NS(getScript=lambda g: script_notPropagating)
        cell = NS(treeInterceptor=None, appModule=NS(getScript=lambda g: None),
                  getScript=lambda g: None)
        self.modules["api"].getFocusAncestors = lambda: [window, worksheet]
        self.focus = cell
        gesture = NS(send=lambda: self.fail("Excel's own script must move the selection"))
        self.plugin.script_fluentLine(gesture)
        self.assertEqual(ran, [gesture])
        self.assertEqual(self.later, [])
        # Ancestors without a propagating script leave fluent reading in charge.
        self.modules["api"].getFocusAncestors = lambda: [window]
        self.plugin.script_fluentLine(self.gesture)
        self.assertEqual(self.nativeCalls, ["sent"])
        self.assertEqual(len(self.later), 1)

    def test_focused_text_wins_over_propagating_ancestors_as_in_nvda(self):
        def script_caret_moveByLine(gesture):
            self.fail("generic caret movement must be replaced")
        def script_changeSelection(gesture):
            self.fail("NVDA would use the focused control's own script")
        script_changeSelection.canPropagate = True
        self.modules["api"].getFocusAncestors = lambda: [NS(getScript=lambda g: script_changeSelection)]
        self.focus = NS(treeInterceptor=None, appModule=None,
                        getScript=lambda g: script_caret_moveByLine)
        self.plugin.script_fluentLine(self.gesture)
        self.assertEqual(self.nativeCalls, ["sent"])
        self.assertEqual(len(self.later), 1)

    def test_editable_text_caret_movement_is_still_replaced_by_fluent_reading(self):
        def script_caret_moveByLine(gesture):
            self.fail("generic caret movement must be replaced")
        self.focus = NS(treeInterceptor=None, appModule=NS(getScript=lambda g: None),
                        getScript=lambda g: script_caret_moveByLine)
        self.plugin.script_fluentLine(self.gesture)
        self.assertEqual(self.nativeCalls, ["sent"])
        self.assertEqual(len(self.later), 1)

    # ----- moving by paragraph (Control+Up and Control+Down) -----
    # Reported on the AudioGames forum, 24 November 2026: fluent reading did not
    # work when moving by paragraph, because those keys were never bound.

    def test_paragraph_keys_are_bound_while_fluent_reading_is_on(self):
        for key in ("kb:control+upArrow", "kb:control+downArrow"):
            with self.subTest(key=key):
                self.assertEqual(self.plugin.FLUENT_GESTURES[key], "fluentParagraph")

    def test_editable_paragraph_uses_nvdas_own_script_and_speaks_fluently(self):
        # NVDA's own paragraph script must move the caret: only it knows the
        # user's paragraph style setting.
        info = Range(self.doc, 0)
        ran = []
        def script_caret_nextParagraph(gesture):
            ran.append(gesture)
            self.speech.speakTextInfo(info, unit="paragraph", reason="caret")
        self.focus = NS(treeInterceptor=None, appModule=NS(getScript=lambda g: None),
                        getScript=lambda g: script_caret_nextParagraph)
        gesture = NS(send=lambda: self.fail("NVDA's paragraph script must move the caret"))
        self.plugin.script_fluentParagraph(gesture)
        self.assertEqual(ran, [gesture])
        self.assertEqual(len(self.raw), 1)
        self.assertIn("`[.S1Ip]", self.raw[0][0])
        self.assertEqual(self.normal, [])
        self.assertEqual(self.later, [])
        self.assertIs(self.speech.speakTextInfo, self.originalSpeech)
        self.assertIs(self.speech.speakMessage, self.originalMessage)

    def test_line_break_paragraph_style_messages_become_one_fluent_utterance(self):
        # With paragraph style set to single or multi line break, NVDA speaks
        # the paragraph as a series of messages, one per sentence chunk.
        def script_caret_nextParagraph(gesture):
            self.speech.speakMessage("The word ship is")
            self.speech.speakMessage("ʃɪp.")
        self.focus = NS(treeInterceptor=None, appModule=NS(getScript=lambda g: None),
                        getScript=lambda g: script_caret_nextParagraph)
        self.plugin.script_fluentParagraph(self.gesture)
        self.assertEqual(len(self.raw), 1)
        self.assertIn("ship", self.raw[0][0])
        self.assertIn("`[.S1Ip]", self.raw[0][0])
        self.assertEqual(self.normal, [])
        self.assertIs(self.speech.speakMessage, self.originalMessage)

    def test_browse_mode_paragraph_messages_are_also_fluent(self):
        def script_moveByParagraph_forward(gesture):
            self.speech.speakMessage("kæt")
        self.doc.getScript = lambda g: script_moveByParagraph_forward
        self.plugin.script_fluentParagraph(self.gesture)
        self.assertEqual(len(self.raw), 1)
        self.assertIn("k1At", self.raw[0][0])
        self.assertEqual(self.normal, [])

    def test_plain_or_unsupported_paragraph_messages_are_replayed_exactly(self):
        for text, synth, fluent in (("plain English", self.synth, True),
                                    ("ʃɪp", NS(name="oneCore"), True),
                                    ("ʃɪp", self.synth, False)):
            with self.subTest(text=text, synth=synth.name, fluent=fluent):
                self.normal.clear()
                self.raw.clear()
                self.synth = synth
                self.plugin._fluent = fluent
                def script_moveByParagraph_back(gesture):
                    self.speech.speakMessage(text, priority="next")
                    self.speech.speakMessage("no previous paragraph")
                self.doc.getScript = lambda g: script_moveByParagraph_back
                self.plugin._runOriginal(self.gesture, self.focus, paragraph=True)
                self.assertEqual(self.normal, [
                    ("speakMessage", (text,), {"priority": "next"}),
                    ("speakMessage", ("no previous paragraph",), {})])
                self.assertEqual(self.raw, [])
                self.assertIs(self.speech.speakMessage, self.originalMessage)

    def test_paragraph_messages_are_replayed_when_nvdas_script_fails(self):
        def script_moveByParagraph_forward(gesture):
            self.speech.speakMessage("plain English")
            raise RuntimeError("native paragraph failure")
        self.doc.getScript = lambda g: script_moveByParagraph_forward
        with self.assertRaises(RuntimeError):
            self.plugin.script_fluentParagraph(self.gesture)
        self.assertEqual(self.normal, [("speakMessage", ("plain English",), {})])
        self.assertIs(self.speech.speakMessage, self.originalMessage)
        self.assertIs(self.speech.speakTextInfo, self.originalSpeech)

    def test_other_scripts_on_paragraph_keys_speak_messages_at_once(self):
        # Excel moves to the edge of a data region on Control+Up/Down; its
        # messages must not be held or reordered.
        order = []
        def script_changeSelection(gesture):
            self.speech.speakMessage("ʃɪp")
            order.append(len(self.normal))
        self.focus = NS(treeInterceptor=None, appModule=None,
                        getScript=lambda g: script_changeSelection)
        self.plugin.script_fluentParagraph(self.gesture)
        self.assertEqual(order, [1])
        self.assertEqual(self.raw, [])

    def test_paragraph_without_nvda_script_reads_the_paragraph_after_the_key(self):
        self.focus = NS(treeInterceptor=None, appModule=None, getScript=lambda g: None)
        read = []
        self.plugin._readCaretUnit = read.append
        self.caret = NS(makeTextInfo=lambda position: NS(bookmark="same"))
        self.plugin.script_fluentParagraph(self.gesture)
        self.assertEqual(self.nativeCalls, ["sent"])
        while self.later:
            fn, args = self.later.pop()
            fn(*args)
        self.assertEqual(read, ["paragraph"])

    def test_speech_off_during_reading_stops_before_moving(self):
        self.plugin.script_fluentSayAll(self.gesture)
        self.plugin._onSynthDone()
        self.state.speechMode = SpeechMode.off
        fn, args = self.after.pop()
        fn(*args)
        self.assertEqual(self.doc.index, 0)
        self.assertEqual(self.doc.moves, [])
        self.assertEqual(len(self.raw), 1)
        self.assertFalse(self.plugin._sayAllActive)

    def test_browser_does_not_override_native_speech_mode_handling(self):
        self.state.speechMode = SpeechMode.off
        self.plugin.script_fluentLine(self.gesture)
        self.assertEqual(self.doc.index, 1)
        self.assertEqual(len(self.normal), 1)
        self.assertEqual(self.raw, [])

    def test_normal_speech_mode_allows_both_synth_paths(self):
        self.assertTrue(self.p.speakAnnotated("test", allowCancel=False))
        self.assertTrue(self.p._espeakSpeak("test", allowCancel=False))
        self.assertEqual(self.raw, [["test"], "test"])

    def installSelectionHook(self):
        self.selectionAnnouncements = []
        def original(*args, **kwargs):
            self.selectionAnnouncements.append((args, kwargs))
            return "native selection result"
        self.speech.speakSelectionChange = original
        self.plugin._installSelectionHook()
        return original

    def test_unsupported_voices_preserve_original_selection_announcement_and_arguments(self):
        original = self.installSelectionHook()
        old = SelectionRange("ʃɪp", 0, 0)
        new = SelectionRange("ʃɪp", 0, 3)
        priority = object()
        options = dict(speakSelected=True, speakUnselected=False, generalize=False, priority=priority)
        for synth in (NS(name="oneCore"), NS(name="sapi5"), None):
            with self.subTest(synth=synth):
                self.synth = synth
                self.selectionAnnouncements.clear()
                with patch.object(self.p, "speakFluentText") as playback:
                    result = self.speech.speakSelectionChange(old, new, **options)
                self.assertEqual(result, "native selection result")
                self.assertEqual(self.selectionAnnouncements, [((old, new), options)])
                playback.assert_not_called()
                self.assertEqual(self.raw, [])
        self.plugin._removeSelectionHook()
        self.assertIs(self.speech.speakSelectionChange, original)

    def test_supported_voices_keep_fluent_selected_and_unselected_announcements(self):
        self.installSelectionHook()
        empty = SelectionRange("ʃɪp", 0, 0)
        selected = SelectionRange("ʃɪp", 0, 3)
        for backend in ("ibm", "espeak"):
            with self.subTest(backend=backend):
                if backend == "espeak":
                    self.synth = NS(name="espeak")
                self.raw.clear()
                self.speech.speakSelectionChange(empty, selected)
                self.speech.speakSelectionChange(selected, empty)
                self.assertEqual(self.selectionAnnouncements, [])
                self.assertEqual(len(self.raw), 2)
                self.assertIn("selected", str(self.raw[0]))
                self.assertIn("unselected", str(self.raw[1]))
                marker = "S1Ip" if backend == "ibm" else "S'Ip"
                self.assertIn(marker, str(self.raw[0]))

    def test_failed_or_raising_selection_playback_falls_back_to_nvda(self):
        self.installSelectionHook()
        old = SelectionRange("ʃɪp", 0, 0)
        new = SelectionRange("ʃɪp", 0, 3)
        for failure in (False, RuntimeError("PRIVATE selected text")):
            with self.subTest(failure=type(failure).__name__):
                self.selectionAnnouncements.clear()
                options = {"side_effect": failure} if isinstance(failure, Exception) else {"return_value": False}
                with patch.object(self.p, "speakFluentText", **options):
                    result = self.speech.speakSelectionChange(old, new)
                self.assertEqual(result, "native selection result")
                self.assertEqual(len(self.selectionAnnouncements), 1)
                self.assertNotIn("PRIVATE", repr(self.logs))

    def test_selection_speech_mode_and_non_ipa_ranges_remain_native(self):
        self.installSelectionHook()
        for text, mode, generalize in (
            ("ʃɪp", SpeechMode.off, False),
            ("ʃɪp", SpeechMode.beeps, False),
            ("ʃɪp", SpeechMode.onDemand, False),
            ("ordinary English", SpeechMode.talk, False),
            ("ʃɪp", SpeechMode.talk, True),
            ("ʃ" * (self.p._MAX_FLUENT_SELECTION + 1), SpeechMode.talk, False),
        ):
            with self.subTest(mode=mode, generalize=generalize, length=len(text)):
                self.state.speechMode = mode
                self.selectionAnnouncements.clear()
                old = SelectionRange(text, 0, 0)
                new = SelectionRange(text, 0, len(text))
                result = self.speech.speakSelectionChange(old, new, generalize=generalize)
                self.assertEqual(result, "native selection result")
                self.assertEqual(len(self.selectionAnnouncements), 1)
                self.assertEqual(self.raw, [])

    def test_failure_after_one_selection_delta_does_not_silence_remaining_feedback(self):
        self.installSelectionHook()
        old = SelectionRange("ʃɪp kæt", 0, 3)
        new = SelectionRange("ʃɪp kæt", 4, 7)
        with patch.object(self.p, "speakFluentText", side_effect=[True, False]) as playback:
            result = self.speech.speakSelectionChange(old, new)
        self.assertEqual(playback.call_count, 2)
        self.assertEqual(result, "native selection result")
        self.assertEqual(len(self.selectionAnnouncements), 1)

    def test_input_dependent_failures_do_not_leak_document_text_to_logs(self):
        def fail(*args):
            raise RuntimeError("PRIVATE document text")
        self.synth.speak = fail
        self.modules["synthDrivers"]._espeak.speak = fail
        self.assertFalse(self.p.speakAnnotated("PRIVATE document text"))
        self.assertFalse(self.p._espeakSpeak("PRIVATE document text"))
        self.assertFalse(self.plugin._speakLineDirect("PRIVATE document text"))
        self.doc.lines[1] = "PRIVATE ʃɪp"
        self.plugin.script_fluentLine(self.gesture)
        self.assertTrue(self.logs)
        self.assertNotIn("PRIVATE", repr(self.logs))
        self.assertNotIn("exc_info", repr(self.logs))
        self.assertIn("RuntimeError", repr(self.logs))


if __name__ == "__main__":
    unittest.main()
