# Local English–Russian interpreter for Signal calls

**Verdict:** feasible with existing open models (high confidence). The main risks are Signal's audio processing and turn-taking, not the 48 GB of RAM. So the audio path gets proven before any AI is added.

## How it works
- Signal Desktop runs unmodified. Its speaker is set to one virtual audio device (BlackHole 16ch) and its microphone to another (BlackHole 2ch). A single shared device would feed the translator its own voice.
- Pipeline: call audio → pause detection → speech-to-text → translation → speech → Signal's microphone.
- One Python program, with a worker per stage so that listening continues while it speaks.
- Direction is chosen per utterance: Cyrillic transcript goes to English, Latin goes to Russian.
- **Rejected:** a custom client on RingRTC, Signal's call library. It might give separate audio per speaker, but means maintaining an unofficial client.
- **Rejected:** a single speech-to-speech model. I found no open one confirmed for Russian↔English.

## Turn-taking
- It speaks after about 0.7 s of silence (tunable). Transcription runs during speech to save time.
- If someone resumes while it is speaking, it finishes the sentence, queues the new speech, and never drops any silently.
- Long monologues are translated at each pause. If the queue grows, it plays a short "please wait" cue.
- Overlapping speakers arrive as one mixed stream, so crosstalk will translate badly. Call etiquette is the only real fix.
- A participant on a loud speakerphone can echo the translation back. Text matching recent output is discarded.

## Models to benchmark (all have MLX, i.e. Apple GPU, builds)
- Speech-to-text: Parakeet v3 (fast) against Qwen3-ASR 1.7B, with GigaAM as the Russian specialist.
- Translation: TranslateGemma 12B 4-bit against 27B 4-bit. Google's licence must be accepted before download.
- Speech: Qwen3-TTS 1.7B with a fixed voice. Silero v5 is the Russian fallback because it handles word stress; its licence needs checking.
- Target: under 3 s from end of speech to first translated audio. This is my estimate (moderate confidence); no published figure covers this Mac.

## Privacy
- Models are downloaded once, then the translator runs offline with its outbound network access blocked and tested.
- No audio or transcripts are written to disk or logs by default. Test recording is an explicit flag.
- The call itself still crosses Signal's servers, end-to-end encrypted. The Mac is a participant and decrypts it.

## Phases, each with a pass condition
1. **Audio path, no AI:** record a real call, then play Russian and English clips into it. Pass: clear both ways, no loop, no clipped words. Signal's echo and noise processing is the main unknown here.
2. **Offline benchmark:** run the models on recorded clips, including phone-quality audio, names and numbers. Pass: you judge the translations usable and the latency target holds.
3. **Live pipeline:** two-person call, one per language. Pass: 30 minutes with no crash, growing delay or lost utterance.
4. **Group hardening:** three or more speakers, echo filter, name glossary, mute hotkey, status display, restart on failure.
5. **Automatic joining:** allowlisted callers only, using macOS Accessibility scripting. Expect Signal updates to break it.

## What you need to provide
- A phone number for the dedicated account, plus a phone as its primary device. Signal Desktop only links to an existing account.
- The Mac's chip and macOS version (the chip drives latency), and approval of the audio driver and microphone prompts.
- A second Signal account for testing, and a Russian speaker to judge quality if you aren't one.

## First step once approved
- I commit the setup guide, device check and phase 1 loopback test here. You pull them on the Mac and continue in Claude Code there.
