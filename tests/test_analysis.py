import numpy as np
import pytest

from signal_translator import analysis

RATE = 48_000


def speechlike(seconds, seed):
    """Noise with a speech-like spectrum and syllable-rate loudness."""
    rng = np.random.default_rng(seed)
    n = int(seconds * RATE)
    spectrum = np.fft.rfft(rng.standard_normal(n))
    freq = np.fft.rfftfreq(n, 1 / RATE)
    spectrum *= (freq > 100) / (1 + (freq / 500) ** 2)
    noise = np.fft.irfft(spectrum, n)
    noise *= 0.55 + 0.45 * np.sin(2 * np.pi * 4 * np.arange(n) / RATE + seed)
    return (0.3 * noise / np.abs(noise).max()).astype(np.float32)


def test_levels():
    levels = analysis.measure(np.array([0.5, -0.5, 1.0, -1.0]), RATE)
    assert levels.peak_dbfs == pytest.approx(0)
    assert levels.clipped_samples == 2
    assert analysis.measure(np.zeros(RATE), RATE).silent
    assert analysis.measure(np.zeros(0), RATE).silent


def test_intact_copy_matches_at_any_volume():
    tone = analysis.sweep(5, RATE)
    heard = np.concatenate([np.zeros(12_345), 0.1 * tone, np.zeros(5_000)])
    score, offset = analysis.best_match(tone, heard)
    assert score > 0.999
    assert offset == 12_345


def test_one_dropped_block_fails_the_match():
    tone = analysis.sweep(5, RATE)
    middle = len(tone) // 2
    heard = np.concatenate([np.zeros(1000), tone[:middle], tone[middle + 512 :], np.zeros(5000)])
    assert analysis.best_match(tone, heard)[0] < 0.98


def test_silence_does_not_match():
    tone = analysis.sweep(1, RATE)
    assert analysis.best_match(tone, np.zeros(2 * RATE))[0] == 0


def test_quiet_echo_under_other_speech_is_found():
    played = speechlike(10, 1)
    heard = 0.7 * speechlike(13, 2)
    delay = int(0.4 * RATE)
    heard[delay : delay + len(played)] += 0.3 * played
    echo = analysis.find_echo(played, heard, RATE)
    assert echo.detected
    assert echo.delay_ms == pytest.approx(400, abs=60)


@pytest.mark.parametrize("seed", range(2, 12))
def test_unrelated_speech_is_not_an_echo(seed):
    assert not analysis.find_echo(speechlike(10, 1), speechlike(13, seed), RATE).detected


def test_silence_is_not_an_echo():
    assert not analysis.find_echo(speechlike(10, 1), np.zeros(13 * RATE), RATE).detected
