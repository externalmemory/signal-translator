"""Starts the translator again if it fails during a call.

The translator runs as a second process, because a crash in a model can end a process at once.
"""

import fcntl
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from pathlib import Path

from . import memory
from .answer import HOME

FOLDER = "SIGNAL_TRANSLATOR_STATE"  # Shared by both processes. Its name marks the second one.
MOST = 5  # Failures within WINDOW seconds, after which it gives up.
WINDOW = 600


def keep(start, wait, clock=time.monotonic) -> int:
    """Calls `start` until it ends well. It returns an exit code, and whether it became ready."""
    failures: deque[float] = deque()
    worked = False
    while True:
        code, ready = start()
        if code == 0:
            return 0
        worked = worked or ready
        if not worked:
            return code  # A mistake in the set-up. Trying again would not help.
        failures.append(clock())
        while clock() - failures[0] > WINDOW:
            failures.popleft()
        if len(failures) > MOST:
            print(f"GIVING UP: it failed {len(failures)} times in {WINDOW // 60} minutes.", flush=True)
            return code
        pause = min(30, 2 ** (len(failures) - 1))
        print(f"RESTARTING in {pause} s: the translator stopped (code {code}).", flush=True)
        if wait(pause):
            return 0


class State:
    """What must survive a restart."""

    def __init__(self, folder: Path):
        self.ready, self.muted, self.server = (folder / n for n in ("ready", "muted", "server"))

    def set_muted(self, on: bool) -> None:
        if on:
            self.muted.touch()
        else:
            self.muted.unlink(missing_ok=True)

    def end_server(self) -> None:
        """A crash leaves the translation server behind, with 19 GB of memory."""
        try:
            number = int(self.server.read_text())
        except (OSError, ValueError):
            return
        self.server.unlink()
        name = subprocess.run(["ps", "-o", "comm=", "-p", str(number)], capture_output=True, text=True)
        if name.stdout.strip().endswith("llama-server"):  # The number may belong to another program by now.
            os.kill(number, signal.SIGTERM)


def only_one(path: Path):
    """Two translators would both translate the same call. The lock ends with this process."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = open(path, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        raise RuntimeError("the translator is already running: stop it from the menu bar first") from None
    return lock


def run() -> bool:
    """Runs this same command in a second process, until it is told to stop."""
    lock = only_one(HOME / "running.lock")
    if not memory.go_ahead():
        lock.close()
        return False
    folder = Path(tempfile.mkdtemp(prefix="signal-translator-"))
    state, stopping = State(folder), threading.Event()
    process: subprocess.Popen | None = None

    def stop(*_) -> None:
        if not stopping.is_set():
            stopping.set()
            if process and process.poll() is None:
                process.send_signal(signal.SIGINT)

    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, stop)

    def start() -> tuple[int, bool]:
        nonlocal process
        state.ready.unlink(missing_ok=True)
        if stopping.is_set():
            return 0, False
        # Its own session, so that Ctrl-C reaches it once, from here.
        process = subprocess.Popen(
            [sys.executable, *sys.argv], env=os.environ | {FOLDER: str(folder)}, start_new_session=True
        )
        if stopping.is_set():
            process.send_signal(signal.SIGINT)
        code = process.wait()
        state.end_server()
        return 0 if stopping.is_set() else code, state.ready.exists()

    try:
        return keep(start, stopping.wait) == 0
    finally:
        shutil.rmtree(folder, ignore_errors=True)
        lock.close()
