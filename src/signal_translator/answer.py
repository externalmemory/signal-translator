"""Answers Signal calls with a small helper app, so that only the helper needs Accessibility access."""

import hashlib
import plistlib
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

SOURCE = Path(__file__).with_name("answer.swift")
HOME = Path("~/Library/Application Support/signal-translator").expanduser()
APP = HOME / "Signal Auto-Answer.app"
CALLERS = HOME / "callers.txt"
IDENTIFIER = "local.signal-translator.answer"
CALLERS_HELP = """\
# Calls from these people are answered automatically while the translator runs.
# Group calls are answered if the group, the caller or another name shown is listed.
# One name per line, exactly as Signal on this Mac shows it. Lines with # are ignored.
"""


def callers() -> list[str]:
    if not CALLERS.exists():
        return []
    lines = (line.strip() for line in CALLERS.read_text("utf-8").splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def build() -> bool:
    """Builds the helper if its source changed. True if it did: macOS then asks for access again."""
    version = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    stamp = APP / "Contents/Resources/source.sha256"
    if stamp.exists() and stamp.read_text() == version:
        return False
    shutil.rmtree(APP, ignore_errors=True)
    program = APP / "Contents/MacOS/answer"
    program.parent.mkdir(parents=True)
    stamp.parent.mkdir()
    subprocess.run(["swiftc", "-O", str(SOURCE), "-o", str(program)], check=True)
    with open(APP / "Contents/Info.plist", "wb") as file:
        plistlib.dump({
            "CFBundleIdentifier": IDENTIFIER,
            "CFBundleName": "Signal Auto-Answer", "CFBundleExecutable": "answer",
            "CFBundlePackageType": "APPL", "CFBundleVersion": "1", "LSUIElement": True,
        }, file)
    stamp.write_text(version)
    subprocess.run(["codesign", "--force", "--sign", "-", str(APP)], check=True, capture_output=True)
    return True


class Helper:
    """The running helper. `open` starts it, so macOS checks its access and not the terminal's."""

    def __init__(self, folder: Path):
        self.folder, self.output, self.read = folder, folder / "output", 0

    @classmethod
    def launch(cls, *arguments: str) -> "Helper":
        helper = cls(Path(tempfile.mkdtemp(prefix="signal-answer-")))
        helper.output.touch()
        output = str(helper.output)
        subprocess.run(
            ["open", "-n", "-g", "--stdout", output, "--stderr", output, str(APP), "--args",
             *(argument.replace("{ready}", str(helper.folder / "ready")) for argument in arguments)],
            check=True,
        )
        return helper

    def allow(self) -> None:
        """Lets it answer calls from now on."""
        (self.folder / "ready").touch()

    def lines(self) -> list[str]:
        """Complete lines printed since the last time."""
        text = self.output.read_text("utf-8")[self.read :]
        text = text[: text.rfind("\n") + 1]
        self.read += len(text)
        return text.splitlines()

    def first(self, timeout: float = 15) -> str:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if lines := self.lines():
                return lines[0]
            time.sleep(0.1)
        return "NO ANSWER"

    def close(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)  # Without "ready" it stops answering.


def start(owner: int) -> Helper:
    """Starts the helper. It answers after `allow`, until process `owner` ends.

    Call this before going offline: a sandboxed program cannot pass arguments to an app it opens.
    """
    if not callers():
        raise ValueError(f"no callers listed: run `signal-translator answer-setup`, then edit {CALLERS}")
    if not APP.exists() or build():
        raise ValueError("the answering helper is new or changed: run `signal-translator answer-setup`")
    helper = Helper.launch(str(owner), str(CALLERS), "{ready}")
    first = helper.first()
    if not first.startswith("Answering"):
        helper.close()
        raise ValueError(f"the answering helper said {first!r}: run `signal-translator answer-setup`")
    print(first)
    return helper


def answer_setup(_args) -> bool:
    """Build the call answering helper, and ask macOS to let it press Signal's button."""
    if build():
        # The old build's access no longer works, but would hide the request for the new one.
        subprocess.run(["tccutil", "reset", "Accessibility", IDENTIFIER], capture_output=True)
    if not CALLERS.exists():
        CALLERS.write_text(CALLERS_HELP, "utf-8")
    helper = Helper.launch("--ask")
    result = helper.first()
    helper.close()
    ready = result.startswith("READY")
    print(f"{'PASS' if ready else 'FAIL'}  {result}")
    if result == "NO PERMISSION":
        print("Turn on Signal Auto-Answer in System Settings > Privacy & Security > Accessibility,\n"
              "then run this again.")
    print(f"{len(callers())} callers listed in {CALLERS}")
    return ready


def add_command(commands) -> None:
    parser = commands.add_parser("answer-setup", help=answer_setup.__doc__)
    parser.set_defaults(run=answer_setup)
