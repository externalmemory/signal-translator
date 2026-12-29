"""Tools to test the audio path to and from Signal, and to benchmark models offline."""

import argparse
import platform
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from . import analysis, answer, audio, benchmark, glossary, host, live, startup

CLIPS = {
    "en": ("Samantha", "Good afternoon. This is the interpreter test. The meeting is on "
           "Thursday, the fourteenth of March, at half past three. The total is two thousand, "
           "seven hundred and sixty five dollars. Please tell me if any word was cut off."),
    "ru": ("Milena", "Добрый день. Это проверка переводчика. Встреча состоится в четверг, "
           "четырнадцатого марта, в половине четвёртого. Итого две тысячи семьсот шестьдесят "
           "пять долларов. Скажите, пожалуйста, если какое-то слово пропало."),
}


def report(ok: bool, text: str) -> bool:
    print(f"{'PASS' if ok else 'FAIL'}  {text}")
    return ok


def command_output(*args: str) -> str:
    try:
        return subprocess.run(args, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def doctor(_args) -> bool:
    """Check the machine and the two virtual devices."""
    ok = report(platform.system() == "Darwin", f"macOS {platform.mac_ver()[0] or '(not macOS)'}")
    print(f"INFO  chip: {command_output('sysctl', '-n', 'machdep.cpu.brand_string')}")
    memory = command_output("sysctl", "-n", "hw.memsize")
    print(f"INFO  memory: {int(memory) / 2**30:.0f} GB" if memory.isdigit() else "INFO  memory: unknown")
    for name in (audio.CALL_AUDIO, audio.TRANSLATOR_MIC):
        try:
            rate = audio.device_rate(name)
        except audio.AudioError as error:
            ok = report(False, str(error))
            continue
        ok &= report(rate == audio.RATE, f"{name} runs at {rate} Hz (needs {audio.RATE})")
    return ok


def selftest(_args) -> bool:
    """Outside a call: each device carries audio intact, and neither leaks to the other."""
    tone = analysis.sweep(5, audio.RATE)
    pairs = [(audio.TRANSLATOR_MIC, audio.CALL_AUDIO), (audio.CALL_AUDIO, audio.TRANSLATOR_MIC)]
    ok = True
    for target, other in pairs:
        # The target's recorder must open last. On macOS, if another recorder opens after it,
        # it stops as soon as playback to the same device starts.
        with audio.Recorder(other) as leak, audio.Recorder(target) as heard:
            time.sleep(0.3)
            underruns = audio.play(target, tone)
            time.sleep(0.5)
        for name, recorder in ((target, heard), (other, leak)):
            seconds = len(recorder.audio) / audio.RATE
            if len(recorder.audio) < 0.9 * len(tone):
                ok = report(False, f"{name}: recorder stopped early, after {seconds:.1f} s")
        score, _ = analysis.best_match(tone, heard.audio)
        ok &= report(score > 0.98, f"{target}: intact copy (match {score:.3f}, needs 0.98)")
        complete = len(heard.audio) >= 0.9 * len(tone)
        if complete and analysis.measure(heard.audio, audio.RATE).silent:
            print("      Pure silence usually means your terminal lacks microphone permission.")
        ok &= report(
            underruns + heard.glitches == 0,
            f"{target}: {underruns} playback and {heard.glitches} recording glitches",
        )
        levels = analysis.measure(leak.audio, audio.RATE)
        ok &= report(
            len(leak.audio) > 0 and levels.silent,
            f"{other}: silent meanwhile ({levels.peak_dbfs:.0f} dBFS)",
        )
    return ok


def clips(_args) -> bool:
    """Make the English and Russian test clips with the built-in macOS voices."""
    Path("clips").mkdir(exist_ok=True)
    ok = True
    for language, (voice, text) in CLIPS.items():
        path = f"clips/{language}.wav"
        command = ["say", "-v", voice, "-o", path, "--data-format=LEI16@48000", text]
        try:
            result = subprocess.run(command, capture_output=True, text=True)
        except FileNotFoundError:
            return report(False, "`say` not found: this command only works on macOS")
        good = result.returncode == 0 and len(audio.read_wav(Path(path))) > audio.RATE
        ok &= report(good, f"{path} (voice {voice}) {result.stderr.strip()}")
        if not good:
            print("      Add the voice in System Settings > Accessibility > Spoken Content.")
    return ok


def record(args) -> bool:
    """Record what Signal plays, i.e. the other participants."""
    path = Path("recordings") / f"{datetime.now():%Y%m%d-%H%M%S}.wav"
    print(f"Recording {args.seconds} s of call audio to {path}. Delete it when finished.")
    with audio.Recorder(audio.CALL_AUDIO) as recorder:
        time.sleep(args.seconds)
    audio.write_wav(path, recorder.audio)
    levels = analysis.measure(recorder.audio, audio.RATE)
    ok = report(not levels.silent, f"heard audio: {levels}")
    ok &= report(levels.clipped_samples == 0, "no clipping")
    return ok & report(recorder.glitches == 0, f"{recorder.glitches} recording glitches")


def play(args) -> bool:
    """Play a clip into the call. A participant must judge how it sounds."""
    underruns = audio.play(audio.TRANSLATOR_MIC, audio.read_wav(args.clip))
    return report(underruns == 0, f"{args.clip} played with {underruns} glitches")


def loopcheck(args) -> bool:
    """In a call: play a clip and check that it does not come back."""
    clip = audio.read_wav(args.clip)
    with audio.Recorder(audio.CALL_AUDIO) as recorder:
        audio.play(audio.TRANSLATOR_MIC, clip)
        time.sleep(3)
    echo = analysis.find_echo(clip, recorder.audio, audio.RATE)
    if echo.chunks < 3:
        return report(False, "clip needs at least 3 seconds of speech")
    if not len(recorder.audio):
        return report(False, "nothing was recorded")
    detail = f"{echo.agreeing} of {echo.chunks} chunks agree on one delay"
    if echo.detected:
        return report(False, f"the clip came back after about {echo.delay_ms:.0f} ms ({detail})")
    return report(True, f"no echo of the clip ({detail})")


def main() -> None:
    parser = argparse.ArgumentParser(prog="signal-translator", description=__doc__)
    commands = parser.add_subparsers(required=True, metavar="command")
    for function in (doctor, selftest, clips, record, play, loopcheck):
        sub = commands.add_parser(function.__name__, help=function.__doc__)
        sub.set_defaults(run=function)
        if function is record:
            sub.add_argument("--seconds", type=float, default=30)
        if function in (play, loopcheck):
            sub.add_argument("clip", type=Path)
    benchmark.add_commands(commands)
    live.add_command(commands)
    answer.add_command(commands)
    glossary.add_command(commands)
    startup.add_command(commands)
    host.add_command(commands)
    args = parser.parse_args()
    try:
        ok = args.run(args)
    except (audio.AudioError, audio.sd.PortAudioError, OSError, RuntimeError, ValueError) as error:
        ok = report(False, str(error))
    sys.exit(0 if ok else 1)
