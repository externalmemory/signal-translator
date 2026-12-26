# Phase 1 results

Tested 2026-12-26 with Signal Desktop 8.39.3.

**Summary:** phase 1 passes. Every device and call test passed. The call tests ran at commit
1d40cbd; `selftest` passed after the fix described below.

## Machine

`doctor` output:

    PASS  macOS 27.0.1
    INFO  chip: Apple M5 Pro
    INFO  memory: 48 GB
    PASS  BlackHole 16ch runs at 48000 Hz (needs 48000)
    PASS  BlackHole 2ch runs at 48000 Hz (needs 48000)

`uv run pytest`: 23 passed.

## Device test, no call running

`selftest`: PASS on every line. Both devices scored 1.000 (needs 0.98), with no glitches and no
leak to the other device.

It failed at first because of a bug in the test. The recorder for the device under test was
opened before the other one, and on this Mac it then stopped after about 0.34 s, when playback
started. The later one kept working. `selftest` now opens the target's recorder last, and
reports a recorder that stops early. **Phase 3 should avoid the same opening order.**

## Real call

| Test | Result | Detail |
|---|---|---|
| Hearing the call | PASS | Recording sounded clear; 30.0 s, peak -7.2 dBFS, rms -30.3 dBFS, no clipping, no glitches |
| Speaking English | PASS | Caller heard it clearly; 0 playback glitches |
| Speaking Russian | PASS | Caller reported no drops; 0 playback glitches |
| Both at once | PASS | Clip kept playing, with no cut-off, while the caller talked |
| No loop, headphones | PASS | 2 of 13 chunks agree on one delay (7 needed to detect an echo) |
| No loop, speakerphone | PASS | 2 of 13 chunks agree on one delay |

Words cut off or faded: none reported.

The loop checks cover one caller and one device. `loopcheck` does not report how loud the
returned audio was, so a faint or heavily distorted echo could still be missed.
