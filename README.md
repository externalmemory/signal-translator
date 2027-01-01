# signal-translator

A local English–Russian interpreter for Signal calls. A Mac joins the call with its own Signal
account, waits for each pause, and speaks the translation back into the call. Speech recognition,
translation and speech all run on the Mac itself, with internet access blocked for the translator. It
also [translates chat messages](#chat-messages).

It works in one-to-one and small group calls, and speech usually starts 1 to 2 seconds after the
speaker stops. Calls longer than about 8 minutes and groups larger than three are untested.

![What callers see in Signal's video: a parrot with a +1 badge, a row of volume lights with seven of twelve lit green, and the words "see you then!" with the last one in yellow](docs/screenshot.png)

*What callers see in Signal's video while a translation is spoken and one more sentence is waiting.*

## Quick start

Once the Mac is [set up](#setup), run this from the repository folder:

    .venv/bin/signal-translator live --answer

Wait for `Ready` (about 10 seconds), then call the Mac's Signal account. It answers, translates in
both directions, and leaves a group call when everyone else has gone. Ctrl-C stops it.

To run it without a terminal, and at every login, see [step 6](#6-start-at-login).

For the best results, take turns, leave a gap after long sentences, and wear headphones. Tell
people that a computer is translating.

## Usage

| Option of `live` | Use |
|---|---|
| `--no-captions` | Do not show the translation in Signal's video. See [Captions](#captions) |
| `--no-chat` | Do not translate [chat messages](#chat-messages) |
| `--answer` | Answer every call that Signal lets ring. Without it, answer by hand |
| `--show-text` | Show the conversation on screen. It is never saved |
| `--pause 1.0` | Wait longer before translating, if it cuts people off. The default is 0.7 s |
| `--speed 1.25` | How fast it speaks, from 0.8 to 1.6: 1 by default, the voice's own pace |
| `--expression 0.3` | How lively it sounds: 0.5 (calm) by default, 0.3 is flat, 1 is the original |
| `--voice` | `aiden` by default, for both languages. `live --help` lists the others |

- **Mute:** press Control-Option-Command-M in any app. Muted, it neither speaks nor translates.
- **Menu bar item:** shows whether it is listening, translating, speaking or muted. It can also mute
  or stop the translator, and turn captions or chat on or off.
- **Names and terms:** `.venv/bin/signal-translator glossary` opens a list of terms to translate one
  way, such as `Kowalski | Kovalsky = Ковальский`. Edits apply from the next sentence.
- **Unclear speech:** if someone spoke but the words could not be made out, it asks them to repeat, in
  both languages. It errs on the side of not asking, so some misheard sentences are still translated.
  It has come up once in a real call.
- **Failures:** the translator restarts by itself. What is said meanwhile, about 10 seconds, is lost.

### Captions

With [OBS set up](#7-captions), Signal's video shows what the translator is doing: a parrot, and next
to it the words of each translation as they are spoken. Volume lights turn green while anyone speaks,
the translator included. A spinner means that it is translating, "+2" that two more sentences are
waiting, and a crossed-out microphone that it is muted.

The Mac answers without video, then turns Signal's camera on by itself, so callers see video
even in a voice call. If you turn the camera off in Signal, it stays off for that call.

The camera is turned on only while OBS's virtual camera is the only one connected, so that it can
never show the room. Unplug any webcam. If you answer by hand, turn the camera on by hand too.
If captions fail, the log says why and the voice carries on.

Tested in real one-to-one calls, except for the muted symbol. Group calls, where the picture is
smaller, are untested.

### Chat messages

Once it [starts at login](#6-start-at-login), the translator also replies to each new Russian or English
text message with its translation, quoting the original. It does so in every one-to-one chat and group that
its account has accepted. In a group, it answers every message, so tell the members.

It leaves alone emoji, links or numbers by themselves, view-once messages, messages of over 1500 characters,
more than 20 messages a minute in one chat, and messages from before the chat was accepted. It does not follow later edits. During a call, messages wait
until the call ends. Messages that are over 10 minutes old when the translator starts are not translated.
Very short slang is sometimes translated wrongly. The glossary applies.

A program of its own starts Signal and stays connected to it: if you quit that program, Signal quits too.
If you quit Signal and open it again, Signal restarts once after about 10 seconds. A Signal update can break
chat translation, because it uses Signal's internal functions of version 8.39.3. Calls then still work.
Tested with a few real messages, one of them sent during a call, and after restarting the Mac. Groups
and disappearing messages are untested.

### Who can call

`--answer` answers every call that rings. According to its code, Signal does not ring for people or
groups that the account has not accepted. So accept message requests only from people who may use
the translator. Accepting a group lets every member ring it.

Keep Signal's window open; it can be behind others. The display can sleep: Signal's window cannot be used
then, so the translator watches Signal's log for a ringing call and wakes the display to answer it. This
worked in real one-to-one calls, once after the display had been off for 71 minutes. **While the Mac is locked, calls ring but are not answered.** A closed or
minimised window is untested. A Signal update can break answering, because the
helper finds Signal's buttons by their names in version 8.39.3.

### Privacy

- macOS blocks the translator and its translation server from every connection outside this Mac. It
  checks this at start-up, and refuses to run otherwise. Signal itself still connects normally.
- Conversations are never saved. Only timings and sound levels are printed, unless you use
  `--show-text`.
- Chat translation gives a program on this Mac full control of the Signal account. It opens no network port,
  and offers other programs of the same macOS user only two things: new messages, and replies to them. It
  never saves or logs message text or names.
- To notice a ringing call, the translator reads Signal's own log. It keeps nothing from it.
- Captions are never saved. While they are on, any app on this Mac that may use the camera can read
  them from the virtual camera.
- The glossary stays in `~/Library/Application Support/signal-translator/`, outside this repository.

### Known limits

- When two people speak less than 0.7 s apart, both become one sentence, and part of it can be lost.
- A reply waits until the translation before it has been spoken, so it can be late after a long
  speech.
- The Russian voice sometimes stresses the wrong syllable.
- The translator ignores its own voice coming back from a speakerphone. A one or two word answer that
  repeats the translation within about a second can be ignored too.

## Setup

You need a Mac with Apple silicon, [Homebrew](https://brew.sh), Xcode's command line tools
(`xcode-select --install`), [LM Studio](https://lmstudio.ai) and a Signal account for the Mac, with
its own phone number. It was built on an M5 Pro with 48 GB of memory. The translator uses about 23 GB
of memory, and its models take about 28 GB of disk space.

### 1. Audio devices

    brew install blackhole-2ch blackhole-16ch

Reboot. In **Audio MIDI Setup**, set both BlackHole devices to **48,000 Hz** and full volume. Keep
the Mac's normal speakers as the system output, so that other sounds do not enter the call.

### 2. Translator and models

    brew install uv llama.cpp
    git clone https://github.com/externalmemory/signal-translator
    cd signal-translator
    uv sync --group benchmark
    .venv/bin/signal-translator benchmark download
    lms get https://huggingface.co/tencent/Hy-MT3-30B-A3B-GGUF --gguf --select

Choose `Q4_K_M` in the last step. Only the downloaded file is used: LM Studio does not have to run.
If the file is somewhere else, give its path with `live --model-file`.

### 3. Check the devices, with no call running

    .venv/bin/signal-translator doctor
    .venv/bin/signal-translator selftest

Allow microphone access for your terminal when macOS asks, then run `selftest` again. Every line
should say `PASS`.

### 4. Signal

1. Register the account on a phone, then link Signal Desktop on the Mac to it.
2. In Signal Desktop's settings, under **Calls**, choose:
   - Microphone: **BlackHole 2ch**
   - Speakers: **BlackHole 16ch**
3. Allow Signal microphone access when macOS asks.

The two devices must be different. With one device, the translator would hear itself.

### 5. Automatic answering

    .venv/bin/signal-translator answer-setup

This builds a small helper app that presses Signal's buttons. Turn on **Signal Auto-Answer** in
System Settings > Privacy & Security > Accessibility, then run the command again: it should say
`PASS`. If a new version of this repository changes the helper, repeat this step.

### 6. Start at login

    .venv/bin/signal-translator login
    open "$HOME/Applications/Signal Translator.app"

Allow microphone access when macOS asks. Turn off Signal's own setting to open at login: the login
item starts Signal in the way that answering and chat translation need. `login` restarts Signal once. From then on, the translator and Signal start when you log
in, and calls are answered without a terminal. Stop it from the menu bar, and open **Signal
Translator** to start it again. `login --off` turns this off. The log, with timings only, is
`~/Library/Logs/signal-translator.log`, and `signal-translator-signal.log` beside it is about Signal. If you move this folder, repeat this step.

To answer calls at any hour, the Mac must stay unlocked: in System Settings > Lock Screen, set the
password requirement to **Never**. Anyone who can reach the Mac can then use it, so do this only if it
is somewhere private. After a restart, calls ring only once someone has logged in.

### 7. Captions

Optional. Without OBS, the translator works by voice only.

    brew install --cask obs

1. Open OBS and click **Start Virtual Camera**. Allow its camera extension in System Settings >
   General > Login Items & Extensions > Camera Extensions, then click it again.
2. Click **Stop Virtual Camera** and quit OBS. It must stay installed, but closed.
3. Allow Signal in System Settings > Privacy & Security > Camera.
4. In Signal's settings, under **Calls**, choose **OBS Virtual Camera**. Unplug any other camera.

## If something is wrong

- **No translation:** look at the `Call sound` lines. If they say `silent`, or do not appear during a
  call, no sound arrives: check the caller's microphone and Signal's speaker setting.
- **The caller hears nothing:** check that the translator is not muted, and Signal's microphone
  setting.
- **No captions:** look for `WARNING: no captions` in the log. The virtual camera must be stopped in
  OBS. Turning captions off and on in the menu bar tries again.
- **Calls keep ringing:** the log says `WARNING` if the helper cannot see Signal. Run `answer-setup`
  while Signal is open: it says what is missing.
- **It says there is not enough memory:** another program, such as LM Studio, has a large model loaded.
  Unload it, and open the translator again. LM Studio's own figure leaves out the model file, so the model
  takes more than it shows. Without an answer, the message goes away after two minutes and the translator
  does not start.
- **Chat messages are not translated:** look for `WARNING` in both logs, and check that chat is on in the
  menu bar. The chat must be accepted in Signal.
- **Sound problems in a call:** `clips`, `play clips/en.wav`, `record` and `loopcheck clips/en.wav`
  test each direction without translating. Get everyone's agreement before you use `record`, and
  delete `recordings/` afterwards.

## Development

    uv run --group benchmark pytest

The tests need no audio hardware or models. `benchmark` compares models on the scripts in
`benchmark/clips.json`; see `benchmark --help`.

It uses [GigaAM v4](https://huggingface.co/aystream/GigaAM-v4-e2e-rnnt-mlx) for speech recognition,
[Hy-MT3 30B-A3B](https://huggingface.co/tencent/Hy-MT3-30B-A3B-GGUF) for translation,
[Qwen3-TTS](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice) for speech, and Silero VAD
to find pauses. The parrot was generated with Grok.
