"""The menu bar item: shows what the translator is doing, and mutes it."""

import hashlib
import queue
import subprocess
import threading
from pathlib import Path

from .answer import HOME

SOURCE = Path(__file__).with_name("panel.swift")


def build() -> Path:
    """Builds the program if its source changed. Call this before going offline."""
    version = hashlib.sha256(SOURCE.read_bytes()).hexdigest()[:12]
    program = HOME / f"panel-{version}"
    if not program.exists():
        HOME.mkdir(parents=True, exist_ok=True)
        new = program.with_suffix(".new")
        subprocess.run(["swiftc", "-O", str(SOURCE), "-o", str(new)], check=True, capture_output=True)
        for old in HOME.glob("panel-*"):
            if old != new:
                old.unlink()
        new.rename(program)
    return program


class Panel:
    """The translator works without it, so nothing here may stop a call."""

    def __init__(self, program: Path):
        self.choices: queue.Queue[str] = queue.Queue()
        self.shown = ""
        self.process = subprocess.Popen(
            [str(program)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, start_new_session=True,
        )
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self.process.stdout:
            self.choices.put(line.strip())

    def show(self, symbol: str, title: str, *details: str) -> None:
        line = "\t".join([symbol, title, *details])
        if line == self.shown:
            return
        self.shown = line
        try:
            self.process.stdin.write(line + "\n")
            self.process.stdin.flush()
        except OSError:
            pass

    def chosen(self) -> list[str]:
        found = []
        while not self.choices.empty():
            found.append(self.choices.get())
        return found

    def close(self) -> None:
        self.process.terminate()


def open_panel() -> Panel | None:
    try:
        return Panel(build())
    except (OSError, subprocess.SubprocessError) as error:
        print(f"No menu bar item: {type(error).__name__}")
        return None
