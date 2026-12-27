# signal-translator

A local English–Russian interpreter for Signal calls. A Mac Mini joins the call with its
own Signal account, waits for each pause, and speaks the translation back into the call.
Speech recognition, translation and speech synthesis all run on the Mac itself.

**Status: phase 4 of 5.** Live translation works in real calls, in both directions, and in a small
group call. It can answer calls by itself. An echo filter, a glossary, a mute shortcut, a menu bar
item and automatic restarts are built, and tested only in simulation so far.

- [docs/setup.md](docs/setup.md): set up the Mac and run the phase 1 tests
- [docs/phase3-live.md](docs/phase3-live.md): run the live translator
- [docs/phase4-group.md](docs/phase4-group.md): echo filter, glossary, mute and restarts
- [docs/plan.md](docs/plan.md): design, phases and pass conditions
