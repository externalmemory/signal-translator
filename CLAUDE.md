# signal-translator

A local English–Russian interpreter for Signal calls. The owner called it code complete on
2026-12-27. `README.md` covers set-up and use. The plan and test results of each phase were removed
after commit db13335, and are in the git history. Captions were added on 2026-12-29, and
worked in a real one-to-one call that day, as did the parrot screen and
its side-by-side layout. The request to repeat came up once in a
real call: 2.9 s of speech, 69% sure of the words, just under the limit of 70%. Chat translation was added the same
day: a message sent during a call was answered after it, and calls and chat both worked after a restart of the
Mac. At that login the app had opened Signal without the channel first, and `host.py` restarted it.
The login item now lets `host.py` go first.

## Rules

- Signal's speaker is BlackHole 16ch and its microphone is BlackHole 2ch. Never merge them.
- Never commit call audio or transcripts, and never write them to logs. Recording is only
  ever an explicit command.
- `glossary.txt` is private: it stays out of the repo and the logs, like the conversation.
- `live` must stay unable to reach the internet, and must not print the conversation by default.
- Signal's camera may be turned on only while OBS's virtual camera is the only camera, so that a
  call never shows the room.
- Changing `answer.swift` makes the owner grant Accessibility access again, so change it rarely.

## Decided by the owner

- Translate after each pause. One voice for both languages: Aiden, calm, at his own pace (1.25 was too fast).
- Answer every call that Signal lets ring, without a list of callers: Signal rejects people this
  account has not accepted, and displayed names are easy to copy.
- Prefer models with open licences. That ruled out TranslateGemma, and Silero for the Russian voice.
- Captions are popping words, a few at a time, in time with the voice. The video shows no other text
  except the number of waiting sentences: use graphics for states.
- Ask people to repeat, by voice in both languages, only after real speech that was almost legible.
- Translate messages in every accepted chat, groups included, from the first message. No signal-cli.
- The code runs only on the Mac Mini.

## Good to know

- `live` runs as two processes: `keeper.py` restarts the second one. Stop the first (the oldest).
- Open the recorder after the player. On this Mac, a recorder opened before another audio stream
  stopped when playback started.
- The Russian voice misreads numbers written as digits, so `for_speech` spells them out.
- Voice temperature 0.7: higher drifts in pitch between sentences, 0.5 garbles words, and at 0.2 it
  ran on without stopping. Asking the model for a flat tone made no reliable difference.
- Signal opens its page to the answering helper only after 2 s without another request. Asking on
  every look, as it first did, put that off forever and left it blind after a restart.
- Calls are not answered while the Mac is locked, even with Signal started with
  `--disable-backgrounding-occluded-windows`. With that option they are with the window covered.
- With the display asleep and no lock, a call rang for 22 s on 2026-12-29 and was not answered. One earlier
  call with the display off was, for unknown reasons. So `answer.Bell` watches Signal's `app.log` for a
  ringing call and wakes the display with `caffeinate -u`. The log lines it looks for are from Signal 8.39.3.
  It worked in two real calls that day: answered 0.4 s after the ring with the display off for 28 s, and
  0.7 s after it with the display off for 71 minutes. Group calls are untested with the display off.
- `live --answer` must start the helper before going offline: a sandboxed program cannot pass
  arguments to an app it opens.
- The copy that runs at login is in `~/Library/Application Support/signal-translator/app`. To update
  it: stop the translator, `git pull` and `uv sync --group benchmark` there, then open Signal Translator.
- `captions.py` times words by running GigaAM on the speech made so far, and `captions.swift` draws them
  and feeds OBS's virtual camera directly. `pyvirtualcam` does this too, but its licence is GPL.
- Signal cuts the camera picture to 4:3 (seen as 1440x1080 in its log), and phones cut it further. Keep
  everything in `captions.swift` inside the area described there. OBS's camera is always 1920x1080.
- `host.py` (command `signal`) starts Signal with `--remote-debugging-pipe` and holds that channel. It calls
  Signal's own functions, found in the page's "Electron Isolated Context". The channel controls the whole
  account: never open a port for it, and keep what its socket offers to `look` and `reply`. Signal quits when
  the channel closes, so it is a program of its own, with its own login item.
- `host.py` is not cut off from the internet like `live`, because Signal is its child. `chat.py` runs inside
  `live`, and is. Neither may log message text or chat names.
- `getAccepted()` is true for an empty chat, so `host.js` passes `ignoreEmptyConvo`. Without it, a stranger's
  first message would get a reply.
- `memory.py` checks for room before loading. macOS counts a llama.cpp model file in use as free cache, and it is
  wired only while the model works, so the check adds the sizes of those files. Too little memory once showed up only as
  a PortAudio error, because macOS could not lock the sound buffers.
- Signal is started with its own responsibility (`responsibility_spawnattrs_setdisclaim`), so that macOS
  checks Signal's microphone and camera access, not Python's.
- The limits for asking to repeat (`SORRY_...` in `live.py`) were set on synthetic voices and noise. The log
  gives the figures of each unclear sentence, without its words, to tune them on real calls.
- `uv run --group benchmark pytest` needs no audio hardware or models. `selftest` needs the Mac, with
  no call running.
