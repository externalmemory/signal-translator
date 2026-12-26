# Mac setup and phase 1 tests

## 1. Audio devices

    brew install blackhole-2ch blackhole-16ch

Reboot. In **Audio MIDI Setup**, set both BlackHole devices to **48,000 Hz** and their
volume to maximum. Leave the Mac's normal speakers as the system default output, so that
notification sounds do not enter the call.

## 2. Tools

    brew install uv
    git clone https://github.com/externalmemory/signal-translator
    cd signal-translator
    uv sync
    uv run signal-translator doctor

## 3. Test the devices, with no call running

    uv run signal-translator selftest

macOS asks to give your terminal microphone access: allow it, then run the test again.
If it was refused earlier, change it in System Settings > Privacy & Security > Microphone.
Every line should say `PASS`. Fix any `FAIL` before involving Signal.

## 4. Signal

1. Register the dedicated account on a phone, then link Signal Desktop on the Mac to it.
2. In Signal Desktop's call settings, choose:
   - Microphone: **BlackHole 2ch**
   - Speaker: **BlackHole 16ch**
3. Allow Signal microphone access when macOS asks.

The two devices must be different. With one device, the translator would hear itself.

## 5. Test in a real call

Make the clips, then call the dedicated account from a second account and answer on the Mac.
The caller should wear headphones, so that their phone does not cause an echo itself.

    uv run signal-translator clips

| Test | On the Mac | Pass |
|---|---|---|
| Hearing the call | `uv run signal-translator record --seconds 30` while the caller talks | `PASS`, and the recording sounds clear |
| Speaking English | `uv run signal-translator play clips/en.wav` | Caller hears every word, including the first and last |
| Speaking Russian | `uv run signal-translator play clips/ru.wav` | Same |
| Both at once | `play` a clip while the caller talks | The clip does not fade or cut out for the caller |
| No loop | `uv run signal-translator loopcheck clips/en.wav` | `PASS` |

Then repeat "No loop" with the caller on speakerphone. A failure there is useful data, not
a blocker: it shows how much the phase 4 echo filter has to do.

Recordings are saved in `recordings/`, which git ignores. Get everyone's agreement before
recording, and delete the files afterwards.

## 6. Write down

Record the results in `docs/phase1-results.md`: the `doctor` output, Signal Desktop's
version, each test's result, and any words that were cut off or faded.
