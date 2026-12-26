# signal-translator

Read `docs/plan.md` for the design and `docs/setup.md` for the Mac steps.

- Current phase: 2 (offline benchmark), see `docs/phase2-plan.md`. Phase 1 passed, see
  `docs/phase1-results.md`. Do not start phase 3 until the phase 2 results pass.
- Decided by the owner: translate after each pause, one fixed voice per language, join calls
  by hand first and automate last. The code runs only on the Mac Mini.
- Signal's speaker is BlackHole 16ch and its microphone is BlackHole 2ch. Never merge them.
- Never commit call audio or transcripts, and never write them to logs. Recording is only
  ever an explicit command.
- `uv run pytest` needs no audio hardware or models. `selftest` needs the Mac, with no call running.
