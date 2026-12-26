# Phase 3: live translation

**Status: works in simulation, not yet tried in a call.**

    uv run --group benchmark signal-translator live

Needs `brew install llama.cpp`, Hy-MT3 30B-A3B Q4_K_M downloaded by LM Studio, and the speech
models from `benchmark download`. Wait for `Ready`, then answer the call. Ctrl-C stops it.

| Option | Use |
|---|---|
| `--show-text` | Show the conversation on screen. It is never saved |
| `--pause 1.0` | Wait longer before translating, if it cuts people off |
| `--ru-voice`, `--en-voice` | `aiden`, `ryan`, `serena` and others |

## How it protects the conversation

- macOS blocks the program, and the translation server it starts, from every connection outside
  this Mac. It checks this at start-up and refuses to run otherwise.
- The translation server is llama.cpp, not LM Studio. Only this Mac can reach it, and its log is
  off.
- Without `--show-text`, only timings are printed.

## Simulation, 2026-12-26

A second program played clips into Signal's speaker device and recorded Signal's microphone.

- 12 of 12 utterances were translated and spoken in order. In 8 of them the next speaker did not
  wait for the translation.
- Speech began 1.4 to 2.1 s after the speaker stopped. The target is 3 s.
- No recording or playback glitches.
- Not covered: real voices, phone audio, 30 minutes of running, and an echo from a speakerphone.

## Test in a call

Pass: 30 minutes with no crash, growing delay or lost utterance, one speaker per language.

1. Quit other apps that hold large models.
2. Start `live`, wait for `Ready`, and answer the call on the Mac.
3. Everyone wears headphones. There is no echo filter until phase 4, so a loud speakerphone could
   make the translator translate itself.
4. Record the result here: timings, `NOT TRANSLATED` lines, sentences cut off, wrong stress.
