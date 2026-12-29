"""Answers Signal calls with a small helper app, so that only the helper needs Accessibility access."""

import hashlib
import os
import plistlib
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

SOURCE = Path(__file__).with_name("answer.swift")
HOME = Path("~/Library/Application Support/signal-translator").expanduser()
APP = HOME / "Signal Auto-Answer.app"
IDENTIFIER = "local.signal-translator.answer"
SIGNAL_LOG = Path("~/Library/Application Support/Signal/logs/app.log").expanduser()
# What Signal logs as soon as a one-to-one call, or a group call, rings.
RINGS = re.compile(rb"transitionDirectCallStatus \S+ LocalRinging Incoming|saveCallHistory: .*Group, Ringing, Incoming")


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
        self.camera = False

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

    def want_camera(self, on: bool) -> None:
        """Has it turn on Signal's camera in the calls that it answers."""
        if on != self.camera:
            self.camera = on
            if on:
                (self.folder / "camera").touch()
            else:
                (self.folder / "camera").unlink(missing_ok=True)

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


def wake_display() -> None:
    """Turns the display on, and keeps it on long enough to answer. It cannot unlock the Mac."""
    subprocess.Popen(["/usr/bin/caffeinate", "-u", "-t", "30"])


class Bell:
    """Wakes the display when a call rings: while it sleeps, the helper cannot use Signal's button.

    Signal's log is the only sign of a call that does not depend on its window. Nothing from it is kept.
    """

    LATE = 10  # Seconds that Signal may take to write its log.

    def __init__(self, log: Path = SIGNAL_LOG, wake=wake_display, clock=time.monotonic):
        self.log, self.wake, self.clock = log, wake, clock
        self.file, self.part = None, b""
        self.rang, self.answered = -1e9, None
        self.open()
        if self.file:
            self.file.seek(0, os.SEEK_END)

    def open(self) -> None:
        try:
            self.file, self.part = open(self.log, "rb"), b""
        except OSError:
            self.file = None

    def read(self) -> bytes:
        """Complete lines written since the last time."""
        text = b""
        if self.file:
            text = self.part + self.file.read()
        try:
            now = os.stat(self.log)
            if not self.file or now.st_ino != os.fstat(self.file.fileno()).st_ino or now.st_size < self.file.tell():
                if self.file:  # Signal has started a new file.
                    self.file.close()
                self.open()
                if self.file:
                    text += b"\n" + self.file.read()
        except OSError:
            pass  # Between two files.
        end = text.rfind(b"\n") + 1
        self.part = text[end:]
        return text[:end]

    def look(self, answered: bool) -> list[str]:
        """Call this often, and say if the helper has just answered. Returns what to print."""
        now, news = self.clock(), []
        if RINGS.search(self.read()):
            self.rang = now
            try:
                self.wake()
                news.append("A call is ringing: waking the display.")
            except OSError as error:
                news.append(f"WARNING: could not wake the display: {error}")
        if answered:
            self.answered = now
        if self.answered is not None and now - self.answered > self.LATE:
            if self.answered - self.rang > 120:
                news.append("WARNING: Signal's log did not show that this call rang. Calls may not be "
                            "answered while the display is off.")
            self.answered = None
        return news


def start(owner: int) -> Helper:
    """Starts the helper. It answers after `allow`, until process `owner` ends.

    Call this before going offline: a sandboxed program cannot pass arguments to an app it opens.
    """
    if not APP.exists() or build():
        raise ValueError("the answering helper is new or changed: run `signal-translator answer-setup`")
    helper = Helper.launch(str(owner), "{ready}")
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
    helper = Helper.launch("--ask")
    result = helper.first()
    helper.close()
    ready = result.startswith("READY")
    print(f"{'PASS' if ready else 'FAIL'}  {result}")
    if result == "NO PERMISSION":
        print("Turn on Signal Auto-Answer in System Settings > Privacy & Security > Accessibility,\n"
              "then run this again.")
    return ready


def add_command(commands) -> None:
    parser = commands.add_parser("answer-setup", help=answer_setup.__doc__)
    parser.set_defaults(run=answer_setup)
