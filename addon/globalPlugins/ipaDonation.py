# -*- coding: utf-8 -*-
# Weekly donation window for the Accessible Phonetics add-on.
#
# Soon after the add-on is first installed, and then every week, a small window appears,
# whatever the user is doing. It says the add-on is personally maintained and how to
# reach the maintainer to donate. It holds back only while the machine is idle, when
# nobody would notice it. Nothing is sent anywhere.

import ctypes
import json
import os
import time

import api
import globalPluginHandler
import globalVars
import gui
import wx
from logHandler import log

CONTACT_DETAILS = "Email: humzarehan56@gmail.com, Phone: +923362866081"

STATE_FILE = "accessiblePhoneticsDonation.json"

TITLE = "Support Accessible Phonetics"
MESSAGE = ("Accessible Phonetics is free, and it is personally maintained by me, Humza Rehan. "
	"If it helps you and you would like to donate, you can contact me by email or phone. "
	"It is entirely your choice, and the add-on works the same either way.")

_WEEK_SECONDS = 7 * 24 * 60 * 60
_FIRST_CHECK_MS = 15 * 1000       # after NVDA starts
_RETRY_MS = 15 * 1000             # while the window is waiting for someone to come back
_LONGEST_WAIT_MS = 60 * 60 * 1000 # timers stop while the computer sleeps
_IDLE_MS = 2 * 60 * 1000          # no key pressed for this long: nobody is there


def _statePath():
	return os.path.join(globalVars.appArgs.configPath, STATE_FILE)


def _loadNextDue():
	try:
		with open(_statePath(), "r", encoding="utf-8") as f:
			return float(json.load(f)["nextDue"])
	except Exception:
		return None   # the first run, or a damaged file


def _saveNextDue(when):
	try:
		with open(_statePath(), "w", encoding="utf-8") as f:
			json.dump({"nextDue": when}, f)
		return True
	except Exception:
		log.error("ipaDonation: could not save the reminder date", exc_info=True)
		return False


class _LastInputInfo(ctypes.Structure):
	_fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def _idleMs():
	"""Milliseconds since the last key press or mouse movement, or None if unknown."""
	info = _LastInputInfo(ctypes.sizeof(_LastInputInfo), 0)
	if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
		return None
	# Both counters wrap round after 49 days.
	return (ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF


def _machineIsIdle():
	idle = _idleMs()
	return idle is not None and idle > _IDLE_MS


class _DetailBox(wx.TextCtrl):
	"""A one-line read-only box. Left to itself, wx keeps these out of Tab and of the
	first focus, so only a mouse could reach them."""

	def AcceptsFocusFromKeyboard(self):
		return True


class DonationDialog(wx.Dialog):

	def __init__(self, parent):
		super().__init__(parent, title=TITLE)
		sizer = wx.BoxSizer(wx.VERTICAL)
		text = wx.StaticText(self, label=MESSAGE)
		text.Wrap(480)
		sizer.Add(text, 0, wx.ALL, 12)
		# A read-only box, so the details can be read a character at a time. NVDA reads
		# one line of it out with the message when the window opens. It comes before
		# the buttons, so it has the focus: this window can appear in mid-sentence, and
		# a stray Space or Enter must not close it unheard.
		sizer.Add(wx.StaticText(self, label="Contact details:"), 0, wx.LEFT | wx.RIGHT, 12)
		sizer.Add(_DetailBox(self, value=CONTACT_DETAILS, style=wx.TE_READONLY), 0, wx.EXPAND | wx.ALL, 12)
		row = wx.BoxSizer(wx.HORIZONTAL)
		copyBtn = wx.Button(self, label="Copy phone and email")
		closeBtn = wx.Button(self, wx.ID_CANCEL, label="Close")
		for b in (copyBtn, closeBtn):
			row.Add(b, 0, wx.ALL, 4)
		sizer.Add(row, 0, wx.ALL, 8)
		self.SetSizerAndFit(sizer)
		copyBtn.Bind(wx.EVT_BUTTON, self.onCopy)
		# Escape presses the wx.ID_CANCEL button by itself.
		closeBtn.Bind(wx.EVT_BUTTON, self.onClose)
		self.Bind(wx.EVT_CLOSE, self.onClose)
		self.CentreOnScreen()

	def onCopy(self, event):
		# NVDA's own copy says whether it worked.
		api.copyToClip(CONTACT_DETAILS, notify=True)

	def onClose(self, event):
		self.Destroy()


class GlobalPlugin(globalPluginHandler.GlobalPlugin):

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self._dialog = None
		self._timer = None
		# Nothing should pop up on the Windows sign-in and permission screens.
		if not globalVars.appArgs.secure:
			self._timer = wx.CallLater(_FIRST_CHECK_MS, self._check)

	def terminate(self, *args, **kwargs):
		if self._timer is not None:
			self._timer.Stop()
			self._timer = None
		if self._dialog:
			try:
				self._dialog.Destroy()
			except RuntimeError:
				pass
		self._dialog = None
		super().terminate(*args, **kwargs)

	def _check(self):
		try:
			wait = self._checkNow()
		except Exception:
			log.error("ipaDonation: check failed", exc_info=True)
			wait = _LONGEST_WAIT_MS
		self._timer = wx.CallLater(int(wait) + 1, self._check)

	def _checkNow(self):
		"""Shows the window if it is time. Returns how long to wait until the next check."""
		now = time.time()
		nextDue = _loadNextDue()
		# A date impossibly far ahead (from a clock that was wrong) is reset, or it
		# would never come round.
		if nextDue is not None and nextDue > now + _WEEK_SECONDS:
			nextDue = now + _WEEK_SECONDS
			_saveNextDue(nextDue)
		# No date yet means a first install: the window is due at once.
		if nextDue is not None and now < nextDue:
			return min((nextDue - now) * 1000, _LONGEST_WAIT_MS)
		if self._dialog or _machineIsIdle():
			return _RETRY_MS
		# Saved first: a folder that cannot be written must not mean a window at every
		# start.
		if _saveNextDue(now + _WEEK_SECONDS):
			self._show()
		return _LONGEST_WAIT_MS

	def _show(self):
		gui.mainFrame.prePopup()
		try:
			self._dialog = DonationDialog(gui.mainFrame)
			self._dialog.Show()
		finally:
			gui.mainFrame.postPopup()
