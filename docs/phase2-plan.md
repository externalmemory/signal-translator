# Phase 2 plan: offline benchmark

**Status: agreed 2026-12-26, tools built.** Models, sizes and licences were checked the same
day. Quality figures here are the makers' own claims.

**Goal:** choose one speech-to-text, one translation and one speech model per language.
**Pass:** you judge the translations usable, and speech starts within 3 s of the end of speech.

## What changed since docs/plan.md

- **GigaAM v4** (November 2026) now covers English as well as Russian, so one small model could
  do all speech-to-text. Its makers report 6.7% word errors on Russian call-centre audio,
  against 24.0% for Qwen3-ASR 1.7B.
- **Hy-MT3** (November 2026) is a new translation family with an open licence and support for
  glossaries. Its makers rank the 30B version above much larger general models.
- **Qwen3-TTS has no native Russian preset voice.** Its makers advise using each preset in its
  native language, so its Russian may sound accented.
- **Silero v5 Russian is licensed for non-commercial use only.**

## Candidates

Round 1, about 28 GB in total:

| Stage | Model | Download | Licence |
|---|---|---|---|
| Speech-to-text | GigaAM v4 (MLX) | 0.5 GB | MIT |
| Speech-to-text | Parakeet v3 (MLX) | 2.5 GB | CC BY 4.0, credit required |
| Speech-to-text | Qwen3-ASR 1.7B 8-bit (MLX) | 2.5 GB | Apache 2.0 |
| Translation | Hy-MT3 30B-A3B Q4 (LM Studio) | 19.5 GB | Apache 2.0 |
| Translation | Qwen3.8 27B 4-bit (LM Studio) | Already on this Mac | Apache 2.0 |
| Speech, both | Qwen3-TTS 1.7B CustomVoice 8-bit (MLX) | 3.1 GB | Apache 2.0 |
| Speech, both | macOS Samantha and Milena | Already on this Mac | Baseline only |

Pause detection uses Silero VAD v6 (MIT, under 10 MB).

Round 2, only if round 1 falls short:

| If this fails | Try | Download |
|---|---|---|
| Translation speed or memory | Hy-MT3 7B Q8 | 8.7 GB |
| Translation quality | Reassess TranslateGemma and its licence | 6.7 to 15.2 GB |
| Russian voice | Qwen3-TTS VoiceDesign, to create a Russian voice, and Base, to keep it fixed | About 6 GB |
| Russian voice, still | Silero v5.6, non-commercial only | 0.15 GB |

## Test clips

40 scripted clips, 20 per language, 3 to 20 s each. Reading from a script gives an exact
transcript to score against.

| Clips per language | Content |
|---|---|
| 5 | Everyday conversation |
| 5 | Names, dates, times, amounts, phone numbers |
| 4 | Long sentences, with clauses that change the word order |
| 3 | Hesitations, restarts, fillers |
| 3 | Specialist terms; replace these with terms from your real calls |

- Read by at least one native speaker per language, through a real Signal call, using `record`.
- Add 5 minutes of unscripted conversation per language, to test pause detection.
- All content is invented. Audio and transcripts stay on this Mac, in git-ignored folders.

## Steps

1. **Harness.** Add a `benchmark` command that runs one stage at a time and saves text, timings
   and peak memory. Benchmark packages go in their own dependency group.
2. **Speech-to-text.** Score word errors, and count wrong names and numbers separately. Check
   that each language is recognised as itself.
3. **Translation.** Translate the exact scripts first, then the winner's transcripts, to separate
   translation errors from recognition errors.
4. **Speech.** Synthesise the same 15 sentences per language with each voice.
5. **Judging.** You, or a Russian speaker, score shuffled results without seeing model names.
6. **Whole chain.** Load the winners together, time every clip, then repeat with Wi-Fi off.
7. **Record** the results and choices in `docs/phase2-results.md`. Scores only, no transcripts.

## Commands

Run from the repository folder. Scripts are in `benchmark/clips.json`. Audio goes to
`clips/benchmark/` and output to `results/`; git ignores both.

    uv sync --group benchmark
    uv run --group benchmark signal-translator benchmark download

| Step | Command, after `uv run --group benchmark signal-translator benchmark` |
|---|---|
| Stand-in clips, no call needed | `synth`, then `stt --source synthetic` |
| Record the scripts, in a call | `capture ru`, `capture en` |
| Speech-to-text | `stt` |
| Translate the exact scripts | `translate MODEL`, with a name from `lms ls` |
| Translate transcripts | `translate MODEL --transcripts stt-call-gigaam` |
| Voices | `speak` |
| Blind scoring | `judge translations`, `judge speech` |

Stand-in clips are clean, computer-made speech. They show that the tools work, not how well a
model copes with a real call.

## Pass bars (proposed)

| Measure | Bar |
|---|---|
| Word errors on call audio | 10% or less per language |
| Names and numbers | At least 95% correct after translation |
| Translation | At least 90% rated usable, and none that reverses the meaning |
| Russian voice | At least 90% of sentences without a wrong word stress |
| End of speech to first audio | Under 3 s for 90% of clips, including the 0.7 s pause |
| Memory, all winners loaded | 32 GB or less |

Time budget to aim for: 0.7 s pause, 0.3 s recognition, 1.0 s translation, 0.7 s first audio,
so 2.7 s in total. These are targets, not measurements.

## Risks

- The GigaAM v4 Mac port is a small community project. Pin its version and read its code first.
  ONNX versions of GigaAM v4 are the fallback.
- Qwen3-TTS misreads Russian numbers written as digits: "145 000" was spoken as other numbers.
  Spelled out in words, all 12 trials were right. The pipeline must spell numbers out before
  speaking them.
- Hy-MT3 has not been run here. LM Studio's llama.cpp engine (2.90.0) recognises both the 7B
  and 30B types.
- LM Studio can log prompts, keep API history and serve other devices on the network. Before any
  real call goes through it, limit it to this Mac and turn those off, or run Hy-MT3 with
  llama.cpp directly.
- LM Studio unloads idle models after an hour by default. The live pipeline must prevent that.
- 20 clips per language can rule out a bad model, but cannot separate two close ones.

## Decisions

Made by the owner on 2026-12-26:

1. Use is non-commercial for now, but less restricted licences are preferred. Silero is a last
   resort.
2. Translation starts with Hy-MT3. TranslateGemma is reassessed only if Hy-MT3 falls short.
3. The owner, a native Russian speaker fluent in English, judges the results.
4. LM Studio runs the translation models. It does not run the speech models chosen here, so
   those run in Python.

Open: a native English speaker to read the English clips.

## Sources

[GigaAM v4](https://huggingface.co/ai-sage/GigaAM-v4) ·
[GigaAM v4 MLX](https://huggingface.co/aystream/GigaAM-v4-e2e-rnnt-mlx) ·
[Parakeet v3](https://huggingface.co/mlx-community/parakeet-tdt-0.6b-v3) ·
[Qwen3-ASR](https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-8bit) ·
[Hy-MT3 30B](https://huggingface.co/tencent/Hy-MT3-30B-A3B-GGUF) ·
[Qwen3-TTS](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice) ·
[Silero licence](https://github.com/snakers4/silero-models#licence)
