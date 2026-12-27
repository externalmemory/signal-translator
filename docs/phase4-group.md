# Phase 4: group hardening

**Status: accepted by the owner on 2026-12-27**, after a group call of about 8 minutes.

## What was added

- **Echo filter** (`echo.py`). A loud speakerphone can send a translation back into the call. What
  the recogniser hears is compared with what it makes of recent translations, word by word and in
  time. Matching speech is ignored, and anything else said with it is still translated. A person who
  repeats a translation after it has finished is not mistaken for an echo.
- **Glossary** (`signal-translator glossary`). Opens
  `~/Library/Application Support/signal-translator/glossary.txt`: one `English = Russian` per line,
  other spellings after `|`. Edits apply from the next sentence. The list stays out of this repo.
- **Mute.** Control-Option-Command-M in any app, or the menu bar item. Muted, the translator neither
  speaks nor translates, and forgets what was waiting. Mute survives a restart.
- **Menu bar item.** Listening, Translating, Speaking or Muted, with the last delay and sound level.
  It never shows what was said. "Stop translator" ends the program.
- **Restart** (`keeper.py`). `live` runs the translator in a second process and starts it again if it
  crashes, hangs for 60 s on a sentence, or loses the audio device or the translation server. It
  gives up after more than 5 failures in 10 minutes. A failed first start is not repeated.

## Simulation, 2026-12-27

- Echo: 0.5 s late, telephone bandwidth, distorted, about a third as loud. Every echo
  was noticed in 14 sentences. Two faults were found, fixed and tried again: words of the next
  speaker were removed with the echo, and a piece of the echo was translated along with them.
- Glossary: all 7 terms tried were followed, with little or no added delay. A term can be left in
  its basic form where Russian grammar needs another ("из Северные ворота").
- Restart: it recovered from a killed translation server and a killed translator, and left no
  process behind.

## Known limits

- An answer of one or two words is taken for an echo if it repeats the translation within about a
  second of its start.
- When people speak over an echo, the recogniser itself can lose words.
- What people say while the translator restarts is lost. Loading takes about 10 s.

## Group call, 2026-12-27

Three in the call, this Mac included, with one person on a speakerphone.

- The translator never translated itself. The filter ignored two echoes.
- 52 sentences: speech began after a median of 1.5 s, 90% within 3.9 s, longest 10.6 s. The longest
  waits came after long speeches.
- One sound of 2.2 s had no recognised words. Mute worked. No glitches.
- The owner heard some feedback, manageable, possibly from Signal itself. Its cause is not known.
- The owner asked for speech 1.25 times faster, now the default (`--speed`). The pitch stays the
  same. Over 12 sentences word errors stayed at 0.8%, and speech was made fast enough to play
  without gaps.

Not tested: more than two other people, and long calls.
