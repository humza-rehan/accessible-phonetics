"""Donation window regressions using the actual source and deterministic doubles.

Run with: python -X utf8 -m unittest discover -s test -p test_donation_regressions.py
No NVDA installation or graphical desktop is needed.
"""

import ast
import ctypes
import json
import os
from pathlib import Path
import tempfile
import types
import unittest


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "addon/globalPlugins/ipaDonation.py"
DAY_MS = 24 * 60 * 60 * 1000
MINUTE_MS = 60 * 1000
EMAIL = "humzarehan56@gmail.com"
PHONE = "+923362866081"


class Timer:
    def __init__(self, world, milliseconds, callback):
        self.due = world.now + milliseconds
        self.callback = callback
        self.stopped = False
        self.fired = False

    def Stop(self):
        self.stopped = True


class Control:
    kind = "control"

    def __init__(self, parent=None, id=None, label="", value="", style=0):
        self.parent = parent
        self.id = id
        self.label = label
        self.value = value
        self.style = style
        self.bindings = {}
        parent.children.append(self)

    def Bind(self, event, handler):
        self.bindings[event] = handler

    def Wrap(self, width):
        self.wrapped = width


class StaticText(Control):
    kind = "text"


class TextCtrl(Control):
    kind = "box"


class Button(Control):
    kind = "button"


class Sizer:
    def __init__(self, *args):
        pass

    def Add(self, *args):
        pass


class Wx:
    StaticText = StaticText
    TextCtrl = TextCtrl
    Button = Button
    BoxSizer = Sizer
    VERTICAL = HORIZONTAL = ALL = LEFT = RIGHT = EXPAND = 1
    TE_READONLY = 64
    ID_CANCEL = 5101
    EVT_BUTTON = "button"
    EVT_CLOSE = "close"

    def __init__(self):
        self.now = 0
        self.timers = []

    def CallLater(self, milliseconds, callback):
        timer = Timer(self, milliseconds, callback)
        self.timers.append(timer)
        return timer

    def advance(self, milliseconds, after_each=None):
        target = self.now + milliseconds
        while True:
            pending = [t for t in self.timers if not t.stopped and not t.fired and t.due <= target]
            if not pending:
                break
            timer = min(pending, key=lambda t: t.due)
            self.now = timer.due
            timer.fired = True
            timer.callback()
            if after_each:
                after_each()
        self.now = target


def load(secure=False, configPath=None):
    """Execute the production module, replacing only its imports."""
    wx = Wx()
    events, errors, copied = [], [], []

    class Dialog:
        fail_to_open = False

        def __init__(self, parent=None, title=""):
            if Dialog.fail_to_open:
                raise RuntimeError("no window")
            self.parent = parent
            self.title = title
            self.dead = False
            self.children = []
            self.bindings = {}
            events.append("created")

        def __bool__(self):
            return not self.dead

        def Bind(self, event, handler):
            self.bindings[event] = handler

        def SetSizerAndFit(self, sizer):
            pass

        def CentreOnScreen(self):
            pass

        def Show(self):
            events.append("shown")

        def Destroy(self):
            if self.dead:
                raise RuntimeError("wrapped C/C++ object has been deleted")
            self.dead = True

    wx.Dialog = Dialog

    class BasePlugin:
        def __init__(self, *args, **kwargs):
            pass

        def terminate(self, *args, **kwargs):
            events.append("base terminate")

    world = types.SimpleNamespace(idle=5 * 1000)
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    tree.body = [n for n in tree.body if not isinstance(n, (ast.Import, ast.ImportFrom))]
    namespace = {
        "ctypes": ctypes,
        "json": json,
        "os": os,
        "time": types.SimpleNamespace(time=lambda: 1_800_000_000 + wx.now / 1000),
        "api": types.SimpleNamespace(copyToClip=lambda text, notify=False: copied.append((text, notify))),
        "globalPluginHandler": types.SimpleNamespace(GlobalPlugin=BasePlugin),
        "globalVars": types.SimpleNamespace(appArgs=types.SimpleNamespace(
            configPath=configPath or tempfile.mkdtemp(), secure=secure)),
        "gui": types.SimpleNamespace(mainFrame=types.SimpleNamespace(
            prePopup=lambda: events.append("prePopup"),
            postPopup=lambda: events.append("postPopup"))),
        "wx": wx,
        "log": types.SimpleNamespace(error=lambda *a, **k: errors.append(a)),
    }
    exec(compile(tree, str(SOURCE), "exec"), namespace)
    namespace["_idleMs"] = lambda: world.idle
    return types.SimpleNamespace(
        ns=namespace, wx=wx, world=world, events=events, errors=errors, copied=copied, Dialog=Dialog)


class DonationRegressions(unittest.TestCase):
    def setUp(self):
        self.addon = load()

    def plugin(self, addon=None):
        return (addon or self.addon).ns["GlobalPlugin"]()

    def set_due(self, addon=None):
        (addon or self.addon).ns["_saveNextDue"](0)

    def nextDue(self):
        with open(self.addon.ns["_statePath"](), encoding="utf-8") as f:
            return json.load(f)["nextDue"]

    def shown(self, addon=None):
        return (addon or self.addon).events.count("shown")

    # ----- how often -----

    def test_it_appears_soon_after_the_first_install(self):
        self.plugin()
        self.addon.wx.advance(self.addon.ns["_FIRST_CHECK_MS"] - 1)
        self.assertEqual(self.shown(), 0)
        self.addon.wx.advance(1)
        self.assertEqual(self.shown(), 1)

    def test_a_first_install_on_an_idle_machine_waits_for_someone(self):
        self.addon.world.idle = 60 * MINUTE_MS
        self.plugin()
        self.addon.wx.advance(20 * MINUTE_MS)
        self.assertEqual(self.shown(), 0)
        self.addon.world.idle = 0
        self.addon.wx.advance(self.addon.ns["_RETRY_MS"] + 1)
        self.assertEqual(self.shown(), 1)

    def test_it_then_appears_every_single_week(self):
        plugin = self.plugin()
        def close_any():
            if plugin._dialog:
                plugin._dialog.onClose(None)
        self.addon.wx.advance(2 * MINUTE_MS, close_any)
        self.assertEqual(self.shown(), 1)
        self.addon.wx.advance(6 * DAY_MS, close_any)
        self.assertEqual(self.shown(), 1)
        self.addon.wx.advance(DAY_MS, close_any)
        self.assertEqual(self.shown(), 2)
        self.addon.wx.advance(7 * DAY_MS, close_any)
        self.assertEqual(self.shown(), 3)
        self.addon.wx.advance(14 * DAY_MS, close_any)
        self.assertEqual(self.shown(), 5)

    def test_a_restart_keeps_the_date(self):
        first = self.plugin()
        self.addon.wx.advance(2 * MINUTE_MS)
        self.assertEqual(self.shown(), 1)
        self.addon.wx.advance(3 * DAY_MS)
        first.terminate()
        self.plugin()
        self.addon.wx.advance(3 * DAY_MS)
        self.assertEqual(self.shown(), 1)
        self.addon.wx.advance(DAY_MS)
        self.assertEqual(self.shown(), 2)

    def test_weeks_away_mean_one_window_not_several(self):
        self.set_due()
        plugin = self.plugin()
        def close_any():
            if plugin._dialog:
                plugin._dialog.onClose(None)
        self.addon.wx.advance(2 * MINUTE_MS, close_any)
        self.assertEqual(self.shown(), 1)
        self.addon.wx.advance(6 * DAY_MS, close_any)
        self.assertEqual(self.shown(), 1)

    def test_a_second_window_never_opens_over_the_first(self):
        self.set_due()
        self.plugin()
        self.addon.wx.advance(7 * DAY_MS + 10 * MINUTE_MS)   # left open past the next date
        self.assertEqual(self.shown(), 1)

    # ----- when it appears -----

    def test_it_appears_straight_away_while_someone_is_typing(self):
        self.set_due()
        self.addon.world.idle = 0
        self.plugin()
        self.addon.wx.advance(self.addon.ns["_FIRST_CHECK_MS"])
        self.assertEqual(self.shown(), 1)

    def test_it_appears_the_moment_the_week_is_up(self):
        self.addon.world.idle = 0
        plugin = self.plugin()
        self.addon.wx.advance(self.addon.ns["_FIRST_CHECK_MS"])
        self.assertEqual(self.shown(), 1)
        plugin._dialog.onClose(None)
        self.addon.wx.advance(7 * DAY_MS - 1000)
        self.assertEqual(self.shown(), 1)
        self.addon.wx.advance(1000 + 2)
        self.assertEqual(self.shown(), 2)

    def test_it_waits_while_the_machine_is_idle(self):
        self.set_due()
        self.addon.world.idle = 3 * 60 * MINUTE_MS
        self.plugin()
        self.addon.wx.advance(20 * MINUTE_MS)
        self.assertEqual(self.shown(), 0)
        self.assertLess(self.nextDue(), 1)   # still owed, not skipped
        self.addon.world.idle = 0            # someone comes back
        self.addon.wx.advance(self.addon.ns["_RETRY_MS"] + 1)
        self.assertEqual(self.shown(), 1)

    def test_idle_means_two_minutes_with_no_input(self):
        limit = self.addon.ns["_IDLE_MS"]
        self.assertEqual(limit, 2 * MINUTE_MS)
        self.addon.world.idle = limit
        self.assertFalse(self.addon.ns["_machineIsIdle"]())
        self.addon.world.idle = limit + 1
        self.assertTrue(self.addon.ns["_machineIsIdle"]())

    def test_it_appears_if_windows_will_not_say_how_long_it_has_been(self):
        self.set_due()
        self.addon.world.idle = None
        self.plugin()
        self.addon.wx.advance(2 * MINUTE_MS)
        self.assertEqual(self.shown(), 1)

    def test_it_is_never_armed_on_the_secure_screen(self):
        addon = load(secure=True)
        self.set_due(addon)
        self.plugin(addon)
        self.assertEqual(addon.wx.timers, [])

    # ----- damaged state -----

    def test_a_damaged_file_counts_as_the_first_run(self):
        for bad in ("not json", "[]", '{"nextDue": "soon"}', ""):
            with self.subTest(bad=bad):
                addon = load()
                with open(addon.ns["_statePath"](), "w", encoding="utf-8") as f:
                    f.write(bad)
                plugin = self.plugin(addon)
                addon.wx.advance(2 * MINUTE_MS)
                self.assertEqual(self.shown(addon), 1)
                # It has mended the file: the next one is a week away, not at every start.
                plugin._dialog.onClose(None)
                addon.wx.advance(6 * DAY_MS)
                self.assertEqual(self.shown(addon), 1)
                addon.wx.advance(DAY_MS)
                self.assertEqual(self.shown(addon), 2)

    def test_a_date_from_a_wrong_clock_cannot_silence_it_forever(self):
        self.addon.ns["_saveNextDue"](4_000_000_000)
        self.plugin()
        self.addon.wx.advance(7 * DAY_MS + 2 * MINUTE_MS)
        self.assertEqual(self.shown(), 1)

    def test_a_folder_that_cannot_be_written_means_no_window(self):
        addon = load(configPath=os.path.join(tempfile.mkdtemp(), "missing"))
        self.plugin(addon)
        addon.wx.advance(30 * DAY_MS)
        self.assertEqual(self.shown(addon), 0)
        self.assertTrue(addon.errors)

    def test_a_window_due_with_a_read_only_folder_is_not_shown_at_every_start(self):
        self.set_due()
        self.addon.ns["_saveNextDue"] = lambda when: False
        self.plugin()
        self.addon.wx.advance(DAY_MS)
        self.assertEqual(self.shown(), 0)

    # ----- the window -----

    def open_window(self):
        self.set_due()
        plugin = self.plugin()
        self.addon.wx.advance(self.addon.ns["_FIRST_CHECK_MS"])
        self.assertEqual(self.shown(), 1)
        return plugin, plugin._dialog

    def test_nvda_places_the_window_in_front_of_the_user(self):
        self.open_window()
        order = [e for e in self.addon.events if e != "created"]
        self.assertEqual(order, ["prePopup", "shown", "postPopup"])

    def test_it_says_who_maintains_it_and_that_it_is_a_choice(self):
        _, dialog = self.open_window()
        message = dialog.children[0].label
        self.assertEqual(dialog.children[0].kind, "text")
        self.assertIn("personally maintained by me, Humza Rehan", message)
        self.assertIn("donate", message)
        self.assertIn("your choice", message)

    def test_one_read_only_box_holds_both_details_with_its_label_just_before_it(self):
        _, dialog = self.open_window()
        self.assertEqual([c.kind for c in dialog.children], ["text", "text", "box", "button", "button"])
        self.assertEqual(dialog.children[1].label, "Contact details:")
        box = dialog.children[2]
        self.assertIn(EMAIL, box.value)
        self.assertIn(PHONE, box.value)
        self.assertTrue(box.style & self.addon.wx.TE_READONLY)

    def test_one_button_copies_exactly_what_the_box_shows(self):
        _, dialog = self.open_window()
        button = dialog.children[3]
        self.assertEqual(button.label, "Copy phone and email")
        button.bindings["button"](None)
        # notify: NVDA itself says the copy worked, or that it did not.
        self.assertEqual(self.addon.copied, [(dialog.children[2].value, True)])

    def test_copying_leaves_the_window_open(self):
        _, dialog = self.open_window()
        dialog.children[3].bindings["button"](None)
        self.assertFalse(dialog.dead)

    def test_nothing_is_copied_until_the_button_is_pressed(self):
        self.open_window()
        self.addon.wx.advance(DAY_MS)
        self.assertEqual(self.addon.copied, [])

    def test_focus_starts_on_the_box_so_a_stray_key_cannot_close_it(self):
        _, dialog = self.open_window()
        first = next(c for c in dialog.children if c.kind != "text")
        self.assertEqual(first.kind, "box")

    def test_tab_and_the_first_focus_can_reach_the_box(self):
        # wx keeps a one-line read-only box out of both unless told otherwise.
        _, dialog = self.open_window()
        self.assertTrue(dialog.children[2].AcceptsFocusFromKeyboard())

    def test_the_buttons_and_escape_means_close(self):
        _, dialog = self.open_window()
        buttons = [c for c in dialog.children if c.kind == "button"]
        self.assertEqual([b.label for b in buttons], ["Copy phone and email", "Close"])
        self.assertEqual(buttons[-1].id, self.addon.wx.ID_CANCEL)
        self.assertNotEqual(buttons[0].id, self.addon.wx.ID_CANCEL)

    def test_close_and_alt_f4_close_it(self):
        for close in (lambda d: d.children[-1].bindings["button"](None),
                      lambda d: d.bindings["close"](None)):
            self.addon = load()
            _, dialog = self.open_window()
            close(dialog)
            self.assertTrue(dialog.dead)

    def test_nothing_is_opened_or_sent(self):
        source = SOURCE.read_text(encoding="utf-8")
        for word in ("startfile", "webbrowser", "urllib", "http", "socket"):
            self.assertNotIn(word, source)

    def test_a_window_that_will_not_open_harms_nothing(self):
        self.set_due()
        self.addon.Dialog.fail_to_open = True
        plugin = self.plugin()
        self.addon.wx.advance(self.addon.ns["_FIRST_CHECK_MS"])
        self.assertEqual(self.addon.events, ["prePopup", "postPopup"])
        self.assertTrue(self.addon.errors)
        live = [t for t in self.addon.wx.timers if not t.fired and not t.stopped]
        self.assertEqual(len(live), 1)   # it carries on checking
        plugin.terminate()

    # ----- leaving -----

    def test_terminate_stops_the_timer_and_closes_the_window(self):
        plugin, dialog = self.open_window()
        plugin.terminate()
        self.assertTrue(dialog.dead)
        self.assertIsNone(plugin._dialog)
        self.assertEqual([t for t in self.addon.wx.timers if not t.fired and not t.stopped], [])
        self.assertIn("base terminate", self.addon.events)

    def test_terminate_copes_with_a_window_that_is_already_gone(self):
        plugin, dialog = self.open_window()
        def gone():
            raise RuntimeError("wrapped C/C++ object has been deleted")
        dialog.Destroy = gone
        plugin.terminate()
        self.assertIn("base terminate", self.addon.events)

    # ----- the real thing -----

    def test_idle_time_survives_the_counters_wrapping_round(self):
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        wanted = [n for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef))
                  and n.name in ("_LastInputInfo", "_idleMs")]
        def run(last_input, tick, succeeds=True):
            def get_last(pointer):
                pointer._obj.dwTime = last_input
                return 1 if succeeds else 0
            fake = types.SimpleNamespace(
                Structure=ctypes.Structure, c_uint=ctypes.c_uint, sizeof=ctypes.sizeof,
                byref=ctypes.byref, windll=types.SimpleNamespace(
                    user32=types.SimpleNamespace(GetLastInputInfo=get_last),
                    kernel32=types.SimpleNamespace(GetTickCount=lambda: tick)))
            namespace = {"ctypes": fake}
            exec(compile(ast.Module(body=wanted, type_ignores=[]), str(SOURCE), "exec"), namespace)
            return namespace["_idleMs"]()
        self.assertEqual(run(1000, 31000), 30000)
        self.assertEqual(run(0xFFFFFF00, 0x100), 0x200)   # the tick count wrapped
        self.assertIsNone(run(1000, 31000, succeeds=False))


if __name__ == "__main__":
    unittest.main()
