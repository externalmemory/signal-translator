"""Starts the translator at login, with a small app that holds its microphone access."""

import hashlib
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

SOURCE = Path(__file__).with_name("startup.swift")
APP = Path("~/Applications/Signal Translator.app").expanduser()
AGENT = Path("~/Library/LaunchAgents/local.signal-translator.plist").expanduser()
LOG = Path("~/Library/Logs/signal-translator.log").expanduser()
IDENTIFIER = "local.signal-translator"
# Keeps Signal's window up to date while it is covered or the display is off, so that the answering
# helper can find the button. Signal ignores the option if it is already running.
START = (
    "/usr/bin/open -g -b org.whispersystems.signal-desktop --args --disable-backgrounding-occluded-windows; "
    '/usr/bin/open -g "$0"'
)


def build(program: Path) -> bool:
    """Builds the app if anything in it changed. macOS then asks for the microphone again."""
    info = {
        "CFBundleIdentifier": IDENTIFIER, "CFBundleName": "Signal Translator",
        "CFBundleExecutable": "start", "CFBundlePackageType": "APPL", "CFBundleVersion": "1",
        "LSUIElement": True, "TranslatorProgram": str(program), "TranslatorLog": str(LOG),
        "TranslatorSource": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "NSMicrophoneUsageDescription": "To hear the call through BlackHole, and translate it.",
    }
    path = APP / "Contents/Info.plist"
    if path.exists() and plistlib.loads(path.read_bytes()) == info:
        return False
    shutil.rmtree(APP, ignore_errors=True)
    start = APP / "Contents/MacOS/start"
    start.parent.mkdir(parents=True)
    subprocess.run(["swiftc", "-O", str(SOURCE), "-o", str(start)], check=True)
    path.write_bytes(plistlib.dumps(info))
    subprocess.run(["codesign", "--force", "--sign", "-", str(APP)], check=True, capture_output=True)
    return True


def login(args) -> bool:
    """Start the translator at every login, with automatic answering."""
    if args.off:
        AGENT.unlink(missing_ok=True)
        print("It no longer starts at login. A translator that is running keeps running.")
        return True
    if build(Path(sys.prefix) / "bin/signal-translator"):
        # The old build's access no longer works, but would hide the request for the new one.
        subprocess.run(["tccutil", "reset", "Microphone", IDENTIFIER], capture_output=True)
    AGENT.parent.mkdir(parents=True, exist_ok=True)
    AGENT.write_bytes(plistlib.dumps({
        "Label": IDENTIFIER, "RunAtLoad": True, "ProgramArguments": ["/bin/sh", "-c", START, str(APP)],
    }))
    print(f"It starts at every login. To start it now, open {APP}\n"
          "Turn off Signal's own setting to open at login, or it may start without the option it needs.\n"
          f"Its log is {LOG}")
    return True


def add_command(commands) -> None:
    parser = commands.add_parser("login", help=login.__doc__)
    parser.set_defaults(run=login)
    parser.add_argument("--off", action="store_true", help="stop starting it at login")
