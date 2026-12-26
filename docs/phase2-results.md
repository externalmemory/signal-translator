# Phase 2 results

**Interim, 2026-12-26.** Nothing here has been judged by a person, and no clip has gone through a
real call yet. Clips were read by the macOS voices, which are cleaner than real speech.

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
It misread Russian numbers written as digits; spelled out, all 12 trials were right. Accent and
word stress are not judged yet.
