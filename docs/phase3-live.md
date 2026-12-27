# Phase 3: live translation

**Status: accepted by the owner on 2026-12-27**, after a call of about 7 minutes. The planned 30
minute call was not made, so longer running is untested.

    uv run --group benchmark signal-translator live

Needs `brew install llama.cpp`, Hy-MT3 30B-A3B Q4_K_M downloaded by LM Studio, and the speech
models from `benchmark download`. Wait for `Ready`, then answer the call. Ctrl-C stops it.

| Option | Use |
|---|---|
| `--answer` | Answer every call that Signal lets ring, see below |
| `--show-text` | Show the conversation on screen. It is never saved |
| `--pause 1.0` | Wait longer before translating, if it cuts people off |
| `--voice` | `serena` for both languages, unless changed to `aiden`, `ryan` or others |
| `--expression` | Share of the voice's rise and fall to keep: `0.5` (calm) by default, `0.3` is flat, `1` is the original |
| `--speed` | How fast it speaks: `1.25` by default, `1` is the voice's own pace |

## Answering by itself

    uv run --group benchmark signal-translator answer-setup

This builds a small helper app and asks macOS to let it press Signal's buttons (System Settings >
Privacy & Security > Accessibility). Then start `live --answer`.

- It answers only while the translator is ready, and stops with it.
- It answers every call that rings. Signal 8.39.3 rejects calls from people this account has not
  accepted, and ignores rings from groups it has not accepted (read in its code, not tested).
- So accept message requests only from people who may use the translator. Accepting a group lets
  every member ring it.
- It always answers without video, so Signal does not ask for the camera.
- It leaves a group call 10 s after everyone else has gone, or after 60 s if nobody joins.
- Signal's window must be open, but can be behind others.
- It finds the buttons by names in Signal 8.39.3's page, so a Signal update can break it.
- macOS ties the access to one build. If `answer.swift` changes, run `answer-setup` and allow it
  again.

Tested 2026-12-26: a one-to-one voice call and a group call of three, this Mac included, were
answered. There was no camera request, and the Mac left the group call after the others. That build
still had a list of allowed callers. Tested again on 2026-12-27 without the list: two one-to-one
calls were answered. Group calls have not been repeated with this build.
Not tested: a call from a person not accepted in Signal, a closed or minimised window, and a locked screen.

## How it protects the conversation

- macOS blocks the program, and the translation server it starts, from every connection outside
  this Mac. It checks this at start-up and refuses to run otherwise.
- The translation server is llama.cpp, not LM Studio. Only this Mac can reach it, and its log is
  off.
- Without `--show-text`, only timings and sound levels are printed.

## Simulation, 2026-12-26

A second program played clips into Signal's speaker device and recorded Signal's microphone.

- 12 of 12 utterances were translated and spoken in order. In 8 of them the next speaker did not
  wait for the translation.
- Speech began 1.4 to 2.1 s after the speaker stopped. The target is 3 s.
- No recording or playback glitches.
- Not covered: real voices, phone audio, 30 minutes of running, and an echo from a speakerphone.

## Calls, 2026-12-26

| Call | Sentences | Speech began after |
|---|---|---|
| 1 | 3 Russian | 1.1 to 1.3 s |
| 2 | 5 Russian | 1.1 to 1.2 s |
| 3 | 3 English, 3 Russian | 1.1 to 1.9 s |
| 4, calm voice | 1 English, 2 Russian | 1.5 to 2.0 s |
| Several test calls | 41 | median 1.7 s, longest 25.5 s |
| Answered by itself | 27 | median 1.4 s, longest 5.6 s |
| Group of three | 2 English, 6 Russian | 1.1 to 1.7 s |
| Two calls, no caller list | 2 Russian | 1.5 to 1.7 s |
| About 7 minutes | 9 English, 10 Russian | 1.5 to 2.8 s, no growing delay |

The long waits in the test calls came after long speeches: a reply waits until the translation
before it has been spoken.

- In the 7 minute call, two sounds of 2.0 and 7.8 s had no recognised words. The second is long
  enough to be a lost sentence.
- The owner reported that translation works in both directions. No glitches or failed sentences.
- One more call reached the translator as silence, because the caller used the wrong headset. Sound
  levels are now printed every 10 s during a call, to show this.
- The owner chose one voice for both languages. Voices also drift in pitch between sentences. A
  temperature of 0.7 cut that from 10% to 7% for Serena. At 0.5 word errors rose, and at 0.2 the
  voice ran on without stopping, so its length is now limited.
- The owner then found every voice too expressive, and chose Serena at half expression ("calm").
  Asking the model for a flat tone made no reliable difference, so `calm.py` halves the pitch
  movement afterwards with the WORLD vocoder (`pyworld`, MIT licence). It works on short stretches,
  because waiting for the whole sentence would add up to 2.7 s.
  - Over ten sentences: pitch movement 6.2 to 3.1 semitones, drift between sentences 9% to 2%,
    word errors unchanged at 1.9%.
  - The first sound is ready 0.2 s later on average. In a simulated call, replies that did not have
    to wait for an earlier one began 1.6 to 2.2 s after the speaker stopped, with no glitches.
  - Questions keep about half to two thirds of their rise.

## Known limits

- If one person starts within 0.7 s of another, both become one utterance. When they speak
  different languages, part of it can be lost, and only one language is translated.
- The echo filter came in phase 4: see [phase4-group.md](phase4-group.md).

## Test in a call

Pass: 30 minutes with no crash, growing delay or lost utterance, one speaker per language.

1. Quit other apps that hold large models.
2. Start `live`, wait for `Ready`, and answer the call on the Mac.
3. Everyone wears headphones.
4. Record the result here: timings, `NOT TRANSLATED` lines, sentences cut off, wrong stress.
