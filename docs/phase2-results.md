# Phase 2 results

**Accepted by the owner on 2026-12-26: "all models are good enough for now".** Chosen: GigaAM v4,
Hy-MT3 30B-A3B and Qwen3-TTS.

Two parts of the plan were not done. No clips were recorded through a call, so the figures below
are for the macOS voices, which are cleaner than real speech. Translations were not scored one by
one.

## Speech-to-text, synthetic clips

| Model | English word errors | Russian word errors | Names and numbers missed | 90% within | Peak memory |
|---|---|---|---|---|---|
| GigaAM v4 | 1.0% | 3.7% | 0 of 62 | 0.03 s | 1.4 GB |
| Parakeet v3 | 1.4% | 5.8% | 0 of 62 | 0.04 s | 2.8 GB |
| Qwen3-ASR 1.7B | 2.3% | 3.5% | 1 of 62 | 0.34 s | 3.5 GB |

## Translation, exact scripts

| Model | Key words missed | Into Russian, 90% within | Into English, 90% within | Size |
|---|---|---|---|---|
| Hy-MT3 30B-A3B Q4 | 0 of 77 | 0.83 s | 0.45 s | 19.5 GB |
| Qwen3.8 27B 4-bit | 0 of 77 | 2.15 s | 1.57 s | 16.1 GB |

Hy-MT3 also missed none when given GigaAM's transcripts instead of the scripts. The key word
check does not catch every wrong word, so blind judging still decides.

## Voice

Qwen3-TTS: first audio within 0.2 s, about 0.26 s of work per second of speech, 3.7 GB peak.
It misread Russian numbers written as digits; spelled out, all 12 trials were right. 
Blind scoring covered 17 of 120 clips:

| Voice | English good | Russian good | Russian with wrong stress |
|---|---|---|---|
| Qwen aiden | 2 of 2 | 2 of 5 | 3 |
| Qwen ryan | none scored | 1 of 4 | 3 |
| Qwen serena | 3 of 3 | 1 of 1 | 0 |
| macOS (Samantha, Milena) | 1 of 1 | 4 of 4 | 0 |

Wrong stress is well above the 10% bar, but the owner does not consider it a blocker. The
stutter heard at the start of clips is not in the audio files, so it probably came from starting
the player for each one. The live translator keeps its output open.
