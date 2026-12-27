import numpy as np
import pytest

pytest.importorskip("pyworld", reason="needs `uv sync --group benchmark`")

from signal_translator import calm
from signal_translator.calm import RATE


def voice(*syllables):
    """Buzzing syllables that glide between two pitches, with silence between them."""
    parts = []
    for low, high in syllables:
        phase = 2 * np.pi * np.cumsum(np.linspace(low, high, int(0.5 * RATE))) / RATE
        buzz = sum(np.sin(n * phase) / n for n in range(1, 12)) * 0.1
        parts += [buzz * np.hanning(len(buzz)) ** 0.2, np.zeros(int(0.1 * RATE))]
    return np.concatenate(parts).astype(np.float32)


def pitch(sound):
    import pyworld

    found = pyworld.harvest(sound.astype(np.float64), RATE, f0_floor=70, f0_ceil=500)[0]
    return found[found > 0]


def spoken(sound, keep=0.5, size=9600, speed=1.0):
    pieces = [(sound[at : at + size], RATE) for at in range(0, len(sound), size)]
    return [made for made, _ in calm.calm(lambda *_: iter(pieces), keep, speed)("", "en", "serena")]


def test_expression_is_halved_and_the_length_is_kept():
    sound = voice(*[(200, 290)] * 6)
    pieces = spoken(sound)
    assert len(pieces) > 2  # It must not wait for the whole sentence.
    made = np.concatenate(pieces)
    assert len(made) == len(sound)
    spread = lambda x: np.log(np.percentile(pitch(x), 95) / np.percentile(pitch(x), 5))
    assert spread(made) == pytest.approx(spread(sound) / 2, rel=0.25)


def test_sentences_move_towards_the_same_pitch():
    low, high = (np.median(pitch(np.concatenate(spoken(voice(*[(f, f)] * 6))))) for f in (200, 290))
    assert high / low < 1.08


def test_joins_do_not_click():
    sound = voice(*[(200, 290)] * 6)
    made = np.concatenate(spoken(sound))
    assert np.abs(np.diff(made)).max() < 1.5 * np.abs(np.diff(sound)).max()


def test_full_expression_changes_nothing():
    sound = voice((200, 290))
    assert np.array_equal(np.concatenate(spoken(sound, keep=1)), sound)


@pytest.mark.parametrize("sound", [np.zeros(0, np.float32), np.zeros(50, np.float32), np.zeros(RATE, np.float32)])
def test_silence_and_scraps_do_not_fail(sound):
    assert sum(map(len, spoken(sound))) == len(sound)


@pytest.mark.parametrize("keep", [0.5, 1])
def test_faster_speech_is_shorter_at_the_same_pitch(keep):
    sound = voice(*[(200, 290)] * 6)
    normal, fast = (np.concatenate(spoken(sound, keep, speed=speed)) for speed in (1, 1.25))
    assert len(fast) == pytest.approx(len(sound) / 1.25, rel=0.01)
    assert np.median(pitch(fast)) == pytest.approx(np.median(pitch(normal)), rel=0.03)
    assert np.abs(np.diff(fast)).max() < 1.5 * np.abs(np.diff(sound)).max()
