Accessible Phonetics for NVDA

By Humza Rehan. Built by blind users, for blind users.

Accessible Phonetics lets you type, read and hear the International Phonetic Alphabet (IPA) with NVDA. It covers the 44 sounds of British English, known as Received Pronunciation or RP. It also supports American English.

In this guide, a transcription means a word written in IPA, such as /ʃɪp/ for ship.

Part 1: What it does

* Phonetic keyboard. Your normal keys type IPA symbols. You turn it on and off with one command. It works wherever you can type, including Microsoft Word, and there is nothing else to install.
* Symbol names. NVDA says each IPA symbol by name, such as esh for ʃ and schwa for ə. This is always on, in every program, with every synthesizer.
* Whole words. Press Space after you type a transcription, and you hear it as a real word. Type /ʃɪp/ and you hear "ship".
* Fluent reading. Hear the transcriptions in a document as words, not as lists of symbols.
* Trainer. Learn the keyboard and practise transcription by ear, from your first key to full paragraphs.

Part 2: What you need

* Windows 10 or 11.
* NVDA 2024.4 or newer. Tested on NVDA 2026.3.
* To hear whole words, NVDA must be using eSpeak or IBM TTS (also called Eloquence). This includes fluent reading and the trainer's listening levels. eSpeak comes with NVDA, so this works straight away. IBM TTS sounds more natural, but it needs its own add-on, NVDA-IBMTTS-Driver by David CM.

Typing and symbol names work with any synthesizer.

What is in this folder

* The file whose name ends in .nvda-addon: the add-on. This is the only file you need to install.
* ipa-symbols-list.txt: a list of all the symbols, with their keys.
* LICENSE.txt: the licence, GPL version 2.

Part 3: How to install

First, check your NVDA version. Open the NVDA menu, then Help, then About. If it is older than 2024.4, update it first: NVDA menu, Help, Check for update.

The easiest way to install is the NVDA Add-on Store:

1. Open the NVDA menu with NVDA+N, then go to Tools, then Add-on Store.
2. On the Available add-ons tab, type "phonetics" in the search box.
3. Select Accessible Phonetics, open the Actions menu, and choose Install.
4. Close the Add-on Store, and let NVDA restart.

You can also install it from a file:

1. Download the add-on file from https://github.com/humza-rehan/accessible-phonetics/releases/latest. Its name ends in .nvda-addon. If you already have the file, skip this step.
2. Find the file and press Enter on it.
3. NVDA asks if you want to install it. Choose Yes, then let NVDA restart.

That is all. You do not need to change any settings.

To open this guide again later, open the NVDA menu, then Tools, then Accessible Phonetics, and choose User guide.

Part 4: Try it now

1. Open Notepad.
2. Press NVDA+Alt+I. NVDA says "Phonetic keyboard on".
3. Press AltGr+S, then I, then P. NVDA says "esh", "short i" and "p". AltGr is the Alt key on the right of the space bar.
4. Press Space. You hear the word "ship".
5. Press NVDA+Alt+I again. NVDA says "Phonetic keyboard off", and your keys are back to normal.

To learn the rest, press NVDA+Alt+P to open the trainer, and start with Level 1. It is the fastest way to learn the keyboard.

Part 5: Main commands

The NVDA key is usually Insert or Caps Lock.

* NVDA+Alt+I: turn the phonetic keyboard on or off.
* NVDA+Alt+P: open the trainer (P for practice).
* NVDA+Alt+F: turn fluent reading on or off.
* NVDA+Alt+A: switch playback between British and American English.
* NVDA+Alt+U: free keys that feel stuck (U for unstick). You should rarely need this.

To change these keys, open the NVDA menu, then Preferences, then Input gestures, and look under Accessible Phonetics.

Part 6: The Accessible Phonetics menu

Open the NVDA menu with NVDA+N, then go to Tools, then Accessible Phonetics. In it you find:

* Trainer: opens the trainer, the same as NVDA+Alt+P.
* User guide: opens this guide in your web browser.
* Report a problem: opens the project's issues page on GitHub. See Reporting a problem for other ways.
* Reset trainer progress: starts the trainer again from Level 1. It asks first, and keeps your strictness setting.

Part 7: The phonetic keyboard

Press NVDA+Alt+I to turn it on or off. While it is on:

* NVDA says the name of each symbol as you type it.
* Space or Enter plays the word you just typed.
* Backspace deletes the last symbol and says its name. If text is selected, it deletes the selection and says "selection deleted".

Where your keys stay normal

Even with the keyboard on, keys work as usual in these places:

* Password fields. You type ordinary letters and NVDA says nothing, so your password is never read out.
* Browse mode, such as when you read a web page. H still jumps to the next heading, and Enter still opens a link. Inside an edit field on the page, you type IPA.
* Menus, buttons, lists and tabs. Y still presses a Yes button, and letters still move through a list.

One thing to watch

While the keyboard is on, Alt or Control+Alt with a letter can type a symbol instead of doing its usual job. For example, Alt+F does not open the File menu, and Control+Alt+N does not restart NVDA. Turn the keyboard off first.

Part 8: The keyboard layout

The keys below work while the phonetic keyboard is on. The symbol is at the end of each line.

Plain keys

P, B, T, D, K, G, M, N, F, V, S, Z, H, L, R and W type the sounds you would expect.

* A: ash, as in cat (æ)
* E: e, as in bed (e)
* I: short i, as in sit (ɪ)
* O: short o, as in hot (ɒ)
* U: short u, as in cup (ʌ)
* Y: the yes sound, as in yes (j)
* J: the jam sound, as in jam (dʒ)

C, Q and X have no sound of their own, so they type the ordinary letters.

Shift keys: long vowels and diphthongs

* Shift+A: long ah, as in father (ɑː)
* Shift+E: long e, as in see (iː)
* Shift+U: long oo, as in moon (uː)
* Shift+Q: long aw, as in thought (ɔː)
* Shift+R: long er, as in bird (ɜː)
* Shift+X: schwa, as in about (ə)
* Shift+G: short oo, as in good (ʊ)
* Shift+D: ay sound, as in day (eɪ)
* Shift+I: eye sound, as in my (aɪ)
* Shift+B: oy sound, as in boy (ɔɪ)
* Shift+O: oh sound, as in go (əʊ)
* Shift+C: ow sound, as in now (aʊ)
* Shift+H: ear sound, as in here (ɪə)
* Shift+W: air sound, as in hair (eə)
* Shift+T: oor sound, as in tour (ʊə)

Shift with any other letter types that letter's normal sound, so a stray capital never types the wrong symbol.

AltGr keys: special consonants and stress marks

AltGr is the Alt key on the right of the space bar. Left Alt and Control+Alt do the same job.

* AltGr+S: esh, as in ship (ʃ)
* AltGr+Z: ezh, as in vision (ʒ)
* AltGr+C: ch sound, as in chair (tʃ)
* AltGr+T: theta, as in thin (θ)
* AltGr+D: eth, as in this (ð)
* AltGr+N: eng, as in ring (ŋ)
* AltGr+I: happy vowel, as in the end of happy (i)
* AltGr+U: thank you vowel, as in thank you (u)
* AltGr+P: primary stress, typed just before the stressed syllable (ˈ)
* AltGr+L: secondary stress, typed just before a lightly stressed syllable (ˌ)

The American keys are listed under American English.

The happy and thank you vowels

The end of happy, lazy and library is not the long e of see. Modern dictionaries write it as a plain i with no length mark: /ˈhæpi/, /ˈleɪzi/, /ˈlaɪbrəri/. Older books use short i: /ˈhæpɪ/. The u in thank you and influence works the same way: /θæŋk ju/, /ˈɪnfluəns/.

These are not extra sounds. They are how books write those vowels when they are unstressed.

When you arrow over a plain i or u, NVDA says the ordinary letter, because they are English letters too.

Part 9: Symbol list

Every symbol the add-on types, grouped by kind of sound, with its key. The first three groups are the 44 sounds of British English. The keys work while the phonetic keyboard is on.

Consonants (24)

* p: P, p, as in pen
* b: B, b, as in bad
* t: T, t, as in tea
* d: D, d, as in dog
* k: K, k, as in cat
* g: G, g, as in get
* m: M, m, as in man
* n: N, n, as in now
* ŋ: AltGr+N, eng, as in ring
* f: F, f, as in fish
* v: V, v, as in van
* θ: AltGr+T, theta, as in thin
* ð: AltGr+D, eth, as in this
* s: S, s, as in see
* z: Z, z, as in zoo
* ʃ: AltGr+S, esh, as in ship
* ʒ: AltGr+Z, ezh, as in vision
* h: H, h, as in hat
* tʃ: AltGr+C, ch sound, as in chair
* dʒ: J, the jam sound, as in jam
* l: L, l, as in leg
* r: R, r, as in red
* j: Y, the yes sound, as in yes
* w: W, w, as in wet

Vowels (12)

* iː: Shift+E, long e, as in see
* ɪ: I, short i, as in sit
* e: E, e, as in bed
* æ: A, ash, as in cat
* ɑː: Shift+A, long ah, as in father
* ɒ: O, short o, as in hot
* ɔː: Shift+Q, long aw, as in thought
* ʊ: Shift+G, short oo, as in good
* uː: Shift+U, long oo, as in moon
* ʌ: U, short u, as in cup
* ɜː: Shift+R, long er, as in bird
* ə: Shift+X, schwa, as in about

Diphthongs (8)

* eɪ: Shift+D, ay sound, as in day
* aɪ: Shift+I, eye sound, as in my
* ɔɪ: Shift+B, oy sound, as in boy
* aʊ: Shift+C, ow sound, as in now
* əʊ: Shift+O, oh sound, as in go
* ɪə: Shift+H, ear sound, as in here
* eə: Shift+W, air sound, as in hair
* ʊə: Shift+T, oor sound, as in tour

Stress marks and weak vowels (4)

* ˈ: AltGr+P, primary stress, as in about /əˈbaʊt/, typed before the stressed syllable
* ˌ: AltGr+L, secondary stress, as in information /ˌɪnfəˈmeɪʃn/, typed before a lightly stressed syllable
* i: AltGr+I, happy vowel, as in happy /ˈhæpi/
* u: AltGr+U, thank you vowel, as in thank you /θæŋk ju/

American English additions (8)

* ɛ: AltGr+E, epsilon, as in bed
* oʊ: AltGr+O, oh sound, as in go
* ɝ: AltGr+R, stressed schwar, as in bird
* ɚ: AltGr+X, schwar, as in butter
* ɾ: AltGr+F, flap, as in writer
* ʔ: AltGr+G, glottal stop, as in kitten
* ʍ: AltGr+W, voiceless w, as in which
* n̩: AltGr+M, syllabic, as in button /bʌʔn̩/, typed after its consonant

Part 10: Fluent reading

Normally, NVDA reads a transcription one symbol at a time. With fluent reading, you hear it as a word. English words on the same line stay normal.

Press NVDA+Alt+F to turn it on or off. To try it, turn it on and arrow down to the next line:

ðɪs ɪz ə test

Keys while it is on

* Up Arrow and Down Arrow: read the whole line.
* Control+Left Arrow and Control+Right Arrow: read one word.
* Control+Up Arrow and Control+Down Arrow: read the paragraph you land on.
* Page Up, Page Down, Control+Home and Control+End: read the line you land on.
* Say all from the caret: NVDA+Down Arrow, or NVDA+A on the laptop layout.
* Say all from the review cursor: Numpad Plus, or NVDA+Shift+A on the laptop layout.
* Selecting text: says a selected transcription as a word or line, not symbol by symbol.
* Left Arrow and Right Arrow: still move one character at a time, so you can check each symbol.

Headings, links and list items are announced as usual. Programs such as Excel and PowerPoint keep their own way of announcing these keys. With a synthesizer other than eSpeak or IBM TTS, these keys read normally.

How it tells English from IPA

* A word with an IPA symbol in it is played as IPA.
* A word inside /slashes/ or [brackets] is played as IPA.
* Other plain words, such as "the", "then" or "here", stay English.
* A whole line that could all be IPA, like the example above, is played as one transcription.
* A word such as Encyclopædia, or a Greek word with θ in it, is not mistaken for IPA.

A sound with no vowel, such as /ʃ/, is spoken by its symbol name, because the voices cannot say a consonant clearly on its own. A line of single symbols, such as a chart, has a short pause after each one.

Other ways of writing IPA

Books and dictionaries do not all write IPA the same way. These all play correctly, as long as the word has an IPA symbol in it or sits inside slashes or brackets:

* Oxford spellings: plain a for the vowel of cat (/ˈhapi/), ʌɪ for the eye sound, ɛː for the air sound, əː for the vowel of bird, and (r) for an r you only say before a vowel (/ˈfɑːðə(r)/).
* Dots between syllables, as Cambridge writes them (/ˈhæp.i/).
* Joined symbols, such as ʧ and ʤ, and tie bars.
* A plain colon for length (/ʃi:p/), and an apostrophe for stress (/ɪn'fɔːm/).
* Words joined by a slash or a dash (/ʃɪp/-/ʃiːp/), which play as separate words.
* Narrower symbols, which play as the nearest sound: ɫ as l, ɐ as short u.

Part 11: The trainer

Press NVDA+Alt+P, or open the NVDA menu, then Tools, then Accessible Phonetics, then Trainer.

Choose a level with the arrow keys and press Enter. Each level unlocks when you clear the one before it. Your progress is saved automatically.

You never need to turn the phonetic keyboard on or off in the trainer. It turns on for questions you answer in IPA, and off for listening questions you answer in English. When you leave the trainer, the keyboard goes back to how you had it.

The levels

1. Guided tour of every key: each key is explained, and then you press it.
2. Key drill: press the key you are asked for, until you know them all.
3. Small words: type the transcription of short words.
4. Word recognition: listen to a transcription and type the English word.
5. Tricky words and stress: pairs such as ship and sheep, stress marks in longer words, and the happy and thank you vowels.
6. Minimal pair recognition: listen and tell similar words apart, such as ship and sheep.
7. Sentences: type whole sentences, with their weak forms.
8. Sentence recognition: listen to a sentence and type it in English.
9. Paragraphs: type whole paragraphs.

Words with more than one syllable need their stress mark.

For the happy vowel, the trainer's answer is the modern /ˈhæpi/. It also accepts the older /ˈhæpɪ/. The long /ˈhæpiː/ counts as wrong.

Strictness

* Standard: a mistake brings that question back, with extra repeats.
* Hardcore: one mistake starts the level again.

The guided tour never counts mistakes against you.

Explore mode and Exam mode

Both are buttons in the trainer window.

* Explore mode: press any key to hear its symbol, its key and example words. There is no score.
* Exam mode: 20 mixed questions, timed and scored, with no hints.

Keys inside a session

* F1: repeat the question.
* F2: hear the audio again.
* Enter: submit your answer.
* Escape: close the session.

In the guided tour and the key drill, you do not need Enter. Your key is checked after a short pause.

Part 12: American English

Press NVDA+Alt+A to switch playback between British and American English. NVDA says "Playback dialect" and the one you chose. Your choice is remembered.

This only changes how transcriptions are played. Your everyday NVDA voice stays the same. With eSpeak, playback works whichever eSpeak voice you use, even one that is not English.

American keys

These keys type the symbols American courses use:

* AltGr+E: epsilon, as in bed (ɛ)
* AltGr+O: oh sound, as in go (oʊ)
* AltGr+R: stressed schwar, as in bird (ɝ)
* AltGr+X: schwar, as in butter (ɚ)
* AltGr+F: flap, as in writer (ɾ)
* AltGr+G: glottal stop, as in kitten (ʔ)
* AltGr+W: voiceless w, as in which (ʍ)
* AltGr+M: syllabic mark, typed after its consonant, as in button (bʌʔn̩)

How American books write vowels

In American mode, the add-on also understands these:

* A plain i or u is the vowel of see or zoo when it carries the stress (/ʃi/), and the weak vowel when it does not (/ˈhæpi/).
* A plain e or o is the vowel of day or go, inside a word that has at least one IPA symbol.

Part 13: Solving problems

* My letters still type normally. Press NVDA+Alt+I and listen for "Phonetic keyboard on". If you press it twice, it turns off again.
* NVDA says the add-on is not compatible. Your NVDA is older than 2024.4. Update NVDA.
* Words do not play, or NVDA says playback needs another synthesizer. Playback needs eSpeak or IBM TTS. Press NVDA+Control+S to change your synthesizer.
* Most keys stop working, as if Alt or Control is held down. Press NVDA+Alt+U. NVDA says "Stuck modifier keys released". If that does not help, press Control+Alt+Delete, then Escape. You should not need to restart the computer.
* I typed one consonant and pressed Space, and no word played. One consonant is not a word. IBM TTS says its name again, and eSpeak plays its sound very quietly.
* A word such as very, mirror or America has a small break in it. This happens with IBM TTS in British mode, and it is on purpose. Without it, IBM TTS changes the vowel, so that /ˈmeri/ sounds like Mary.
* The IBM TTS setting "Enable backquote voice tags" was switched off. Older versions of this add-on left it on by mistake, so the add-on switches it off once. If you use voice tags on purpose, turn it back on in NVDA's speech settings. The add-on will not touch it again.
* I want to start the trainer again from Level 1. Open the NVDA menu, then Tools, then Accessible Phonetics, and choose Reset trainer progress.

Part 14: Reporting a problem

If something goes wrong, the NVDA log helps show why. The add-on writes errors to the log, but never what you type or read.

1. Press NVDA+F1 to open the log. You can also open it from the NVDA menu, then Tools, then View log.
2. Press Control+A to select it all, then Control+C to copy it.
3. Paste it into an email or a text file.
4. Send it to Humza Rehan at humzarehan56@gmail.com with a short note. Say which program you were in, whether the phonetic keyboard was on, and which keys you pressed.

If you have a GitHub account, you can instead open an issue on the project page (https://github.com/humza-rehan/accessible-phonetics/issues) and paste the log there.

Part 15: What's new

Version 3.1.1

* Fluent reading now works when you move by paragraph with Control+Up Arrow and Control+Down Arrow, whatever your paragraph style setting in NVDA.

Version 3.1

* A new Accessible Phonetics menu, under Tools in the NVDA menu, with the trainer, this guide, a link for reporting problems, and a way to reset trainer progress.
* This guide now has a full symbol list, with the key for each symbol.
* This guide now explains how to install from the Add-on Store.

Version 3.0

* First release in the NVDA Add-on Store.

Part 16: Credits and licence

Accessible Phonetics is by Humza Rehan, 2026. Thanks to NV Access and the NVDA project, which this add-on is built on.

It is free software under the GNU General Public License, version 2. The source code is at https://github.com/humza-rehan/accessible-phonetics.
