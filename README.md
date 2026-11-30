# Accessible Phonetics for NVDA

By Humza Rehan. Built by blind users, for blind users.

Accessible Phonetics is an add-on for the NVDA screen reader. It lets you type, read and hear the International Phonetic Alphabet (IPA). It covers the 44 sounds of British English, known as Received Pronunciation or RP. It also supports American English.

On this page, a transcription means a word written in IPA, such as /ʃɪp/ for ship.

## What it does

- **Phonetic keyboard.** Your normal keys type IPA symbols. You turn it on and off with one command. It works wherever you can type, including Microsoft Word, and there is nothing else to install.
- **Symbol names.** NVDA says each IPA symbol by name, such as esh for ʃ and schwa for ə. This is always on, in every program, with every synthesizer.
- **Whole words.** Press Space after you type a transcription, and you hear it as a real word. Type /ʃɪp/ and you hear "ship".
- **Fluent reading.** Hear the transcriptions in a document as words, not as lists of symbols.
- **Trainer.** Learn the keyboard and practise transcription by ear, from your first key to full paragraphs.

## What you need

- Windows 10 or 11.
- NVDA 2024.4 or newer. Tested on NVDA 2026.3.
- To hear whole words, NVDA must be using eSpeak or IBM TTS (also called Eloquence). eSpeak comes with NVDA, so this works straight away. IBM TTS sounds more natural, but it needs its own add-on, NVDA-IBMTTS-Driver by David CM.

Typing and symbol names work with any synthesizer.

## How to install

The easiest way is the NVDA Add-on Store.

1. Open the NVDA menu with NVDA+N, then go to Tools, then Add-on Store.
2. On the Available add-ons tab, type "phonetics" in the search box.
3. Select Accessible Phonetics, open the Actions menu, and choose Install.
4. Close the Add-on Store, and let NVDA restart.

You can also install it from a file:

1. Download the add-on file from the [newest release](https://github.com/humza-rehan/accessible-phonetics/releases/latest). Its name ends in .nvda-addon.
2. Find the file and press Enter on it.
3. NVDA asks if you want to install it. Choose Yes, then let NVDA restart.

That is all. You do not need to change any settings.

## Try it now

1. Open Notepad.
2. Press NVDA+Alt+I. NVDA says "Phonetic keyboard on".
3. Press AltGr+S, then I, then P. NVDA says "esh", "short i" and "p". AltGr is the Alt key on the right of the space bar.
4. Press Space. You hear the word "ship".
5. Press NVDA+Alt+I again. NVDA says "Phonetic keyboard off", and your keys are back to normal.

To learn the rest, press NVDA+Alt+P to open the trainer, and start with Level 1. It is the fastest way to learn the keyboard.

## Main commands

The NVDA key is usually Insert or Caps Lock.

- NVDA+Alt+I: turn the phonetic keyboard on or off.
- NVDA+Alt+P: open the trainer (P for practice).
- NVDA+Alt+F: turn fluent reading on or off.
- NVDA+Alt+A: switch playback between British and American English.
- NVDA+Alt+U: free keys that feel stuck (U for unstick). You should rarely need this.

The trainer, the user guide and more are also in the NVDA menu: open it with NVDA+N, then go to Tools, then Accessible Phonetics.

## The full guide

Read the [full guide as plain text](https://raw.githubusercontent.com/humza-rehan/accessible-phonetics/main/release-docs/ReadMe%20-%20Install%20and%20User%20Guide.txt). It covers the whole keyboard layout with a list of every symbol and its key, fluent reading, the trainer, American English and solving problems. There is also a [short symbol list](https://raw.githubusercontent.com/humza-rehan/accessible-phonetics/main/release-docs/ipa-symbols-list.txt).

Once the add-on is installed, the same guide is in NVDA. Open the NVDA menu, then Tools, then Accessible Phonetics, and choose User guide.

## Support the project

Accessible Phonetics is free, and it stays free for everyone. Humza builds it alone and unpaid, with the help of Claude, an AI tool. That subscription, about 120 dollars a month, is the project's main cost.

The most requested feature is full IPA, beyond English, and it is what Humza would most like to work on next. It is not a promise: how much of the IPA you can hear depends on what each speech synthesizer can pronounce, and the add-on cannot change that.

If you would like to help, you can [support Humza on Patreon](https://www.patreon.com/humzarehan). Sharing the add-on with a blind student or teacher helps too.

## Reporting a problem

Email Humza Rehan at [humzarehan56@gmail.com](mailto:humzarehan56@gmail.com), or [open an issue](https://github.com/humza-rehan/accessible-phonetics/issues) here. Say which program you were in, whether the phonetic keyboard was on, and which keys you pressed. The full guide explains how to copy the NVDA log, which helps show what went wrong.

## For developers

The add-on's code is in the addon folder, and its tests are in the test folder. The tests need only Python, because they use stand-ins for NVDA.

To run the tests:

```
python -X utf8 -B -m unittest discover -s test -p "test_*_regressions.py"
```

The user guide is `addon/doc/en/readme.html`. After editing it, run this to remake the plain-text guide and symbol list in the release-docs folder:

```
python -X utf8 build-docs.py
```

To build the add-on, run this in Windows. The file appears in the build folder.

```
powershell -ExecutionPolicy Bypass -File build-addon.ps1
```

## Licence

Copyright (C) 2026 Humza Rehan. Accessible Phonetics is free software under the GNU General Public License, version 2. See the [LICENSE](LICENSE) file.
