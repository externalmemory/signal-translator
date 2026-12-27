# signal-translator

Read `docs/plan.md` for the design and `docs/setup.md` for the Mac steps.

- All planned phases are done, see `docs/phase4-group.md`. The owner accepted phases 3 and 4
  on 2026-12-27, after calls of 7 to 8 minutes. The planned 30 minute call was not made.
- Decided by the owner: translate after each pause, one voice (Serena, calm, 1.25 times speed) for both languages, join
  calls by hand first and automate last (the owner asked for automatic answering on 2026-12-26). The code runs only on the Mac Mini.
- Signal's speaker is BlackHole 16ch and its microphone is BlackHole 2ch. Never merge them.
- Never commit call audio or transcripts, and never write them to logs. Recording is only
  ever an explicit command.
- `live` must stay unable to reach the internet, and must not print the conversation by default.
- `live --answer` picks up every call that Signal lets ring: Signal rejects people this account has
  not accepted, so the owner dropped the caller list on 2026-12-27. Changing
  `answer.swift` makes the owner grant Accessibility access again, so change it rarely.
- `live` runs as two processes: `keeper.py` restarts the second one. Stop the first (the oldest).
- `glossary.txt` is private and stays out of the repo and the logs, like the conversation.
- `uv run pytest` needs no audio hardware or models. `selftest` needs the Mac, with no call running.
