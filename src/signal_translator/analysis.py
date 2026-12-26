"""Signal measurements. Pure numpy, no audio hardware needed."""

from dataclasses import dataclass

import numpy as np

SILENCE_DBFS = -70.0


def dbfs(value: float) -> float:
    return float(20 * np.log10(max(value, 1e-10)))


@dataclass
class Levels:
    seconds: float
    peak_dbfs: float
    rms_dbfs: float
    clipped_samples: int

    @property
    def silent(self) -> bool:
        return self.peak_dbfs < SILENCE_DBFS

    def __str__(self) -> str:
        return (
            f"{self.seconds:.1f} s, peak {self.peak_dbfs:.1f} dBFS, "
            f"rms {self.rms_dbfs:.1f} dBFS, {self.clipped_samples} clipped samples"
        )


def measure(audio: np.ndarray, rate: int) -> Levels:
    if audio.size == 0:
        return Levels(0.0, dbfs(0), dbfs(0), 0)
    magnitude = np.abs(audio)
    return Levels(
        seconds=len(audio) / rate,
        peak_dbfs=dbfs(magnitude.max()),
        rms_dbfs=dbfs(np.sqrt(np.mean(np.square(audio, dtype=np.float64)))),
        clipped_samples=int(np.count_nonzero(magnitude >= 0.999)),
    )


def sweep(seconds: float, rate: int, low: float = 200.0, high: float = 7000.0) -> np.ndarray:
    """Rising tone. Any dropped or repeated block visibly breaks its correlation."""
    t = np.arange(int(seconds * rate)) / rate
    tone = 0.3 * np.sin(2 * np.pi * (low * t + (high - low) * t**2 / (2 * seconds)))
    fade = min(len(t) // 2, int(0.01 * rate))
    ramp = np.linspace(0, 1, fade)
    tone[:fade] *= ramp
    tone[-fade:] *= ramp[::-1]
    return tone.astype(np.float32)


def best_match(needle: np.ndarray, haystack: np.ndarray) -> tuple[float, int]:
    """Normalised correlation (0..1) of needle at its best offset in haystack."""
    n = len(needle)
    if n == 0 or len(haystack) < n:
        return 0.0, 0
    needle = needle.astype(np.float64)
    haystack = haystack.astype(np.float64)
    size = 1 << (len(haystack) + n - 1).bit_length()
    spectrum = np.fft.rfft(haystack, size) * np.conj(np.fft.rfft(needle, size))
    corr = np.fft.irfft(spectrum, size)[: len(haystack) - n + 1]
    total = np.concatenate([[0.0], np.cumsum(haystack**2)])
    energy = np.maximum(total[n:] - total[:-n], 0.0)
    norm = np.sqrt(energy * np.sum(needle**2))
    # Near-silent windows would divide by rounding noise.
    usable = energy > n * 1e-9
    score = np.zeros_like(corr)
    np.divide(np.abs(corr), norm, out=score, where=usable & (norm > 0))
    offset = int(np.argmax(score))
    return float(score[offset]), offset


@dataclass
class EchoResult:
    detected: bool
    delay_ms: float
    agreeing: int
    chunks: int


def find_echo(
    played: np.ndarray, heard: np.ndarray, rate: int, max_delay: float = 3.0
) -> EchoResult:
    """Did `played` come back in `heard`?

    Codecs and jitter buffers distort an echo, so a single correlation threshold is
    unreliable. Instead each second of `played` votes for a delay: a real echo makes
    the votes agree, while unrelated audio scatters them.
    """
    delays = []
    for start in range(0, len(played) - rate + 1, rate):
        chunk = played[start : start + rate]
        if measure(chunk, rate).rms_dbfs < -50:
            continue
        window = heard[start : start + rate + int(max_delay * rate)]
        score, offset = best_match(chunk, window)
        delays.append(offset / rate * 1000 if score > 0 else None)
    votes = np.array([d for d in delays if d is not None])
    if len(delays) < 3 or len(votes) == 0:
        return EchoResult(False, 0.0, 0, len(delays))
    agreeing = [int(np.count_nonzero(np.abs(votes - v) <= 60)) for v in votes]
    best = int(np.argmax(agreeing))
    count = agreeing[best]
    return EchoResult(count >= max(3, len(delays) / 2), float(votes[best]), count, len(delays))
