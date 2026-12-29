"""Shows what the translator is doing in Signal's video, through OBS's virtual camera.

Each translation appears as popping words. Around it are a parrot, volume lights and a few symbols.
"""

import hashlib
import shutil
import subprocess
import threading
import time
from bisect import bisect_right
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from . import audio, engines, scoring
from .answer import HOME

SOURCE = Path(__file__).with_name("captions.swift")
PARROT = Path(__file__).with_name("avatar.jpg")
OFF = HOME / "captions-off"  # Exists while the owner has turned captions off in the menu.
LINGER = 0.6  # Seconds the last words stay after the voice ends.
ENOUGH = 3.0  # Seconds of words known ahead of the voice. Long sentences are not timed further.

MOST_WORDS, MOST_LETTERS = 3, 15  # In one group on the screen.
LIGHTS = 12  # Volume lights.
QUIETEST, LOUDEST = -48.0, -10.0  # What lights none and all of them, in dBFS.
FADE = 0.04  # Seconds for one light to go out, so that they do not flicker.
AHEAD = 0.04  # A word appears this much before its sound, in seconds.


def groups(words: list[str]) -> list[range]:
    """Words that share the screen: a few at a time, and never across a pause."""
    found, start = [], 0
    for i, word in enumerate(words):
        more = i + 1 < len(words) and i + 1 - start < MOST_WORDS and word[-1] not in ".,?!;:…"
        if more and sum(map(len, words[start : i + 2])) <= MOST_LETTERS:
            continue
        found.append(range(start, i + 1))
        start = i + 1
    return found


def lights(level: float) -> int:
    """How many volume lights a loudness is worth."""
    if level <= 0:
        return 0
    share = (20 * np.log10(level) - QUIETEST) / (LOUDEST - QUIETEST)
    return round(LIGHTS * float(np.clip(share, 0, 1)))


class Timing:
    """Finds when each word of a translation sounds, while its speech is still being made."""

    def __init__(self, text: str, seconds_per_letter: float = 0.07):
        self.words = text.split()
        self.groups = groups(self.words)
        self.plain = [scoring.normalise(word) for word in self.words]
        self.pace = seconds_per_letter
        self.known: dict[int, float] = {}
        self.end: float | None = None  # When the speech ends, once all of it is made.
        self.starts = self._fill()

    def update(self, heard: list[tuple[str, float]], end: float | None = None) -> None:
        """`heard` is each word that the recogniser found so far, and when it starts."""
        self.end = end
        plain = [scoring.normalise(word) for word, _ in heard]
        known = {}
        for a, b, size in SequenceMatcher(None, self.plain, plain, autojunk=False).get_matching_blocks():
            for i in range(size):
                if self.plain[a + i]:
                    known[a + i] = heard[b + i][1]
        self.known = known
        self.starts = self._fill()

    def _fill(self) -> list[float]:
        """Every word's start. Words that were not recognised are placed by their length."""
        letters = np.cumsum([0] + [len(word) + 1 for word in self.words])
        places = sorted(self.known)
        starts = []
        for i in range(len(self.words)):
            j = bisect_right(places, i)
            before = places[j - 1] if j else None
            after = places[j] if j < len(places) else None
            if before is not None and after is not None:
                share = (letters[i] - letters[before]) / (letters[after] - letters[before])
                start = self.known[before] + share * (self.known[after] - self.known[before])
            elif before is not None and self.end is not None:
                share = (letters[i] - letters[before]) / (letters[-1] - letters[before])
                start = self.known[before] + share * (self.end - self.known[before])
            elif before is not None:
                start = self.known[before] + (letters[i] - letters[before]) * self.pace
            elif after is not None:
                start = max(0.0, self.known[after] - (letters[after] - letters[i]) * self.pace)
            else:
                start = 0.25 + letters[i] * self.pace
            starts.append(max(float(start), starts[-1] if starts else 0.0))
        return starts

    def spoken(self, position: float) -> int:
        """How many words have started by this second of the speech."""
        return bisect_right(self.starts, position + AHEAD)

    def screen(self, position: float) -> tuple[int, list[str]]:
        """The words to show, and how many of them to show already."""
        count = self.spoken(position)
        if not count:
            return 0, []
        group = next(g for g in self.groups if count - 1 in g)
        return count - group.start, [self.words[i] for i in group]


def build() -> Path:
    """Builds the drawing program if its source changed. Call this before going offline."""
    version = hashlib.sha256(SOURCE.read_bytes()).hexdigest()[:12]
    program = HOME / f"captions-{version}"
    if not program.exists():
        HOME.mkdir(parents=True, exist_ok=True)
        new = HOME / "captions-new"
        subprocess.run(["swiftc", "-O", str(SOURCE), "-o", str(new)], check=True, capture_output=True)
        for old in HOME.glob("captions-" + "?" * 12):
            old.unlink()
        new.rename(program)
    shutil.copyfile(PARROT, HOME / PARROT.name)  # The program looks for it in its own folder.
    return program


class Captions:
    """Shows the translation that is playing. Nothing here may stop a call."""

    def __init__(self, program: Path, player, look=lambda: ("listening", 0.0, 0)):
        """`look` returns what the translator is doing, the loudness, and how many sentences wait."""
        self.look = look
        self.program, self.player, self.on, self.failed = program, player, not OFF.exists(), ""
        self.closed = threading.Event()
        self._start()
        threading.Thread(target=self._run, daemon=True).start()

    def _start(self) -> None:
        self.process = subprocess.Popen(
            [str(self.program)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, start_new_session=True,
        )
        self.failed = ""
        threading.Thread(target=self._read, args=(self.process,), daemon=True).start()

    @property
    def showing(self) -> bool:
        """Whether Signal's camera should be on."""
        return self.on and not self.failed

    def switch(self) -> None:
        self.on = not self.on
        if self.on:
            OFF.unlink(missing_ok=True)
            if self.failed:  # Turning captions off and on tries again.
                self.process.terminate()
                self._start()
        else:
            OFF.touch()

    def follow(self, utterance, timed, done: bool) -> None:
        """Times the words of the speech made so far."""
        timing = utterance.timing
        if not timing or not self.showing or not utterance.sound:
            return
        try:
            if not done and max(timing.known.values(), default=0) > utterance.played / audio.RATE + ENOUGH:
                return
            from scipy.signal import resample_poly

            sound = np.concatenate(utterance.sound)
            heard = timed(resample_poly(sound, 1, audio.RATE // engines.STT_RATE).astype(np.float32))
            timing.update(heard, len(sound) / audio.RATE if done else None)
        except Exception as error:  # The voice matters more.
            self.failed = f"the words could not be timed ({type(error).__name__})"

    def _read(self, process) -> None:
        for line in process.stdout:
            if line.startswith("FAIL"):
                self.failed = line[4:].strip()
        if not self.closed.is_set() and process is self.process:
            self.failed = self.failed or "the drawing program stopped"

    def _run(self) -> None:
        shown, playing, last, moved = "", None, -1, 0.0
        lit, changed = 0, 0.0
        while not self.closed.is_set():
            time.sleep(0.015)
            now, utterance = time.monotonic(), self.player.current
            words = ["0"]
            mood, level, waiting = self.look() if self.showing else ("listening", 0.0, 0)
            if lights(level) >= lit:
                lit, changed = lights(level), now
            elif now - changed >= FADE:
                lit, changed = lit - 1, now
            if utterance and utterance.timing and self.showing and utterance.round == self.player.round:
                if utterance is not playing or utterance.played != last:
                    playing, last, moved = utterance, utterance.played, now
                if now - moved < LINGER:
                    count, group = utterance.timing.screen(utterance.played / audio.RATE)
                    words = [str(count), *group]
            line = "\t".join([mood, str(lit), str(waiting), *words])
            if line == shown:
                continue
            shown = line
            try:
                self.process.stdin.write(line + "\n")
                self.process.stdin.flush()
            except (OSError, ValueError):
                shown = ""  # Said again if the program is started again.

    def close(self) -> None:
        self.closed.set()
        self.process.terminate()
