"""Starts the translator at login, with a small app that holds its microphone access."""

import hashlib
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SOURCE = Path(__file__).with_name("startup.swift")
PICTURE = Path(__file__).with_name("avatar.jpg")  # macOS rounds the corners.
APP = Path("~/Applications/Signal Translator.app").expanduser()
AGENT = Path("~/Library/LaunchAgents/local.signal-translator.plist").expanduser()
LOG = Path("~/Library/Logs/signal-translator.log").expanduser()
IDENTIFIER = "local.signal-translator"
# Starts Signal, and holds the channel for chat messages. See `host.py`.
SIGNAL_AGENT = AGENT.with_name("local.signal-translator.signal.plist")
SIGNAL_LOG = LOG.with_name("signal-translator-signal.log")
# The app opens Signal if it is closed, and then Signal has no channel. So at login, `host.py` goes first.
START = (
    "i=0; while [ $i -lt 30 ] && ! /usr/bin/pgrep -x Signal >/dev/null; do /bin/sleep 1; i=$((i+1)); done; "
    '/bin/sleep 2; exec /usr/bin/open -g "$0"'
)


def draw_icon(icon: Path) -> None:
    with tempfile.TemporaryDirectory(suffix=".iconset") as folder:
        for points in (16, 32, 128, 256, 512):
            for size, name in ((points, ""), (2 * points, "@2x")):
                subprocess.run(
                    ["sips", "-s", "format", "png", "-z", str(size), str(size), str(PICTURE),
                     "--out", f"{folder}/icon_{points}x{points}{name}.png"],
                    check=True, capture_output=True,
                )
        subprocess.run(["iconutil", "-c", "icns", folder, "-o", str(icon)], check=True, capture_output=True)


def build(program: Path) -> bool:
    """Builds the app if anything in it changed. macOS then asks for the microphone again."""
    info = {
        "CFBundleIdentifier": IDENTIFIER, "CFBundleName": "Signal Translator",
        "CFBundleExecutable": "start", "CFBundlePackageType": "APPL", "CFBundleVersion": "1",
        "LSUIElement": True, "TranslatorProgram": str(program), "TranslatorLog": str(LOG),
        "TranslatorSource": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "CFBundleIconFile": "icon", "TranslatorPicture": hashlib.sha256(PICTURE.read_bytes()).hexdigest(),
        "NSMicrophoneUsageDescription": "To hear the call through BlackHole, and translate it.",
    }
    path = APP / "Contents/Info.plist"
    if path.exists() and plistlib.loads(path.read_bytes()) == info:
        return False
    shutil.rmtree(APP, ignore_errors=True)
    start = APP / "Contents/MacOS/start"
    start.parent.mkdir(parents=True)
    subprocess.run(["swiftc", "-O", str(SOURCE), "-o", str(start)], check=True)
    icon = APP / "Contents/Resources/icon.icns"
    icon.parent.mkdir()
    draw_icon(icon)
    path.write_bytes(plistlib.dumps(info))
    subprocess.run(["codesign", "--force", "--sign", "-", str(APP)], check=True, capture_output=True)
    return True


def login(args) -> bool:
    """Start the translator at every login, with automatic answering."""
    if args.off:
        AGENT.unlink(missing_ok=True)
        SIGNAL_AGENT.unlink(missing_ok=True)
        print("It no longer starts at login, and nor does Signal. What is running keeps running.")
        return True
    program = Path(sys.prefix) / "bin/signal-translator"
    if build(program):
        # The old build's access no longer works, but would hide the request for the new one.
        subprocess.run(["tccutil", "reset", "Microphone", IDENTIFIER], capture_output=True)
    AGENT.parent.mkdir(parents=True, exist_ok=True)
    AGENT.write_bytes(plistlib.dumps({
        "Label": IDENTIFIER, "RunAtLoad": True, "ProgramArguments": ["/bin/sh", "-c", START, str(APP)],
    }))
    SIGNAL_AGENT.write_bytes(plistlib.dumps({
        "Label": SIGNAL_AGENT.stem, "RunAtLoad": True, "ProgramArguments": [str(program), "signal"],
        "KeepAlive": {"SuccessfulExit": False}, "ThrottleInterval": 30, "ProcessType": "Interactive",
        "EnvironmentVariables": {"PYTHONUNBUFFERED": "1"},
        "StandardOutPath": str(SIGNAL_LOG), "StandardErrorPath": str(SIGNAL_LOG),
    }))
    # Does nothing if it is loaded already. Otherwise it restarts Signal, once no call is running.
    subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(SIGNAL_AGENT)], capture_output=True)
    print(f"It starts at every login. To start it now, open {APP}\n"
          "Turn off Signal's own setting to open at login, or it starts twice.\n"
          f"Its log is {LOG}, and {SIGNAL_LOG} for Signal")
    return True


def add_command(commands) -> None:
    parser = commands.add_parser("login", help=login.__doc__)
    parser.set_defaults(run=login)
    parser.add_argument("--off", action="store_true", help="stop starting it at login")
