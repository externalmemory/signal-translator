# signal-translator

Read `docs/plan.md` for the design and `docs/setup.md` for the Mac steps.

- Current phase: 3 (live, two people), see `docs/phase3-live.md`. The owner accepted the phase 2
  results. Do not start phase 4 until a 30 minute call passes.
- Decided by the owner: translate after each pause, one voice (Serena, calm) for both languages, join
  calls by hand first and automate last (the owner asked for automatic answering on 2026-12-26). The code runs only on the Mac Mini.
- Signal's speaker is BlackHole 16ch and its microphone is BlackHole 2ch. Never merge them.
- Never commit call audio or transcripts, and never write them to logs. Recording is only
  ever an explicit command.
- `live` must stay unable to reach the internet, and must not print the conversation by default.
- `live --answer` picks up every call that Signal lets ring: Signal rejects people this account has
  not accepted, so the owner dropped the caller list on 2026-12-27. Changing
  `answer.swift` makes the owner grant Accessibility access again, so change it rarely.
- `uv run pytest` needs no audio hardware or models. `selftest` needs the Mac, with no call running.
