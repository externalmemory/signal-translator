# signal-translator

A local English–Russian interpreter for Signal calls. A Mac Mini joins the call with its
own Signal account, waits for each pause, and speaks the translation back into the call.
Speech recognition, translation and speech synthesis all run on the Mac itself.

**Status: phase 3 of 5.** Live translation works in short real calls, in both
directions, and in a small group call. It can answer calls from listed people by itself. Still to
do for this phase: a 30 minute call.

- [docs/setup.md](docs/setup.md): set up the Mac and run the phase 1 tests
- [docs/phase3-live.md](docs/phase3-live.md): run the live translator
- [docs/plan.md](docs/plan.md): design, phases and pass conditions
