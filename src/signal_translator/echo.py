"""Finds the translator's own speech in what comes back from the call, for example from a speakerphone.

An echo has the same words as a recent translation, and each word comes back shortly after it was
played. The timing matters: a person may repeat a translation to confirm it, but only after it.
"""

from dataclasses import dataclass
from difflib import SequenceMatcher

from . import scoring

LONGEST_DELAY = 1.2  # Seconds from playing a word to hearing it come back.
SHARE = 0.6  # An echo is distorted, so not every word is recognised again.


@dataclass
class Speech:
    text: str
    start: float  # When the first word sounds, on the same clock for everything.
    seconds: float

    def words(self) -> list[tuple[str, str]]:
        """Each word as it was written, and as it is compared."""
        return [(word, plain) for word in self.text.split() if (plain := scoring.normalise(word))]


def remove(heard: Speech, played: Speech) -> str | None:
    """What people said besides the echo, "" if it was all echo, or None if there was no echo."""
    words, reference = heard.words(), played.words()
    if not words or not reference:
        return None
    # Words are placed in time as if spoken evenly, which is less exact in a long sentence.
    slack = 0.15 * played.seconds
    earliest, latest = -0.3 - slack, LONGEST_DELAY + slack
    match = SequenceMatcher(None, [w[1] for w in words], [w[1] for w in reference], autojunk=False)
    found = []
    for i, j, size in match.get_matching_blocks():
        delay = (heard.start + heard.seconds * i / len(words)) - (
            played.start + played.seconds * j / len(reference)
        )
        if size and earliest <= delay <= latest:
            found.append((i, i + size))
    # A common word further away belongs to what a person said next, not to the echo.
    while len(found) > 1 and found[-1][0] - found[-2][1] > found[-1][1] - found[-1][0]:
        found.pop()
    while len(found) > 1 and found[1][0] - found[0][1] > found[0][1] - found[0][0]:
        found.pop(0)
    if not found:
        return None
    count = sum(end - start for start, end in found)
    # One or two words in common are a coincidence, unless one side has no others.
    if count < 3 and count < min(len(words), len(reference)):
        return None
    first, last = found[0][0], found[-1][1]
    if count < SHARE * (last - first):
        return None
    parts = [_without_runs(part, reference) for part in (words[:first], words[last:])]
    # A word or two at the edge is more likely a distorted part of the echo.
    return " ".join(word for part in parts if len(part) >= 3 for word, _ in part)


def _without_runs(words: list[tuple[str, str]], reference: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Once there is an echo: where voices overlap, pieces of it can be recognised out of order."""
    run = SequenceMatcher(
        None, [w[1] for w in words], [w[1] for w in reference], autojunk=False
    ).find_longest_match()
    return words[: run.a] + words[run.a + run.size :] if run.size >= 3 else words
