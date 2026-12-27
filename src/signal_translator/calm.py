"""Makes a voice less expressive and faster, as it is generated.

It reduces the rise and fall of the pitch. Speaking faster does not raise the pitch.
"""

import numpy as np

RATE = 24_000
FRAME = 120  # One pitch value every 5 ms.
FIRST = 0.8  # Seconds needed before the first stretch is played. More would delay the reply.
CONTEXT = 20  # Frames of earlier sound analysed again, so that a stretch starts settled.
JOIN = 120  # Samples over which two stretches are blended.
# Usual pitch in Hz of each voice, measured over eight sentences.
PITCH = {
    "serena": 242, "vivian": 250, "sohee": 232, "ono_anna": 274, "ryan": 149,
    "aiden": 141, "eric": 196, "dylan": 146, "uncle_fu": 205,
}


class Calm:
    """Feed it one sentence in pieces. Every sentence is moved to the same pitch.

    Speech is cut only where the voice is not sounding, because two stretches made separately do
    not line up inside a vowel.
    """

    def __init__(self, pitch: float, keep: float, speed: float = 1.0):
        self.pitch, self.keep = pitch, keep
        self.step = round(FRAME / speed)  # Samples made from each frame.
        self.sound = np.zeros(0)
        self.start = 0  # Frame up to which speech has been given out.
        self.seen: list[np.ndarray] = []  # Pitch of what has been given out.
        self.tail: np.ndarray | None = None

    def feed(self, piece: np.ndarray) -> np.ndarray | None:
        self.sound = np.concatenate([self.sound, piece])
        if len(self.sound) - self.start * FRAME < FIRST * RATE:
            return None
        return self._make(last=False)

    def finish(self) -> np.ndarray | None:
        return self._make(last=True) if len(self.sound) > self.start * FRAME else None

    def _make(self, last: bool) -> np.ndarray | None:
        import pyworld

        offset = max(0, self.start - CONTEXT)
        sound = np.ascontiguousarray(self.sound[offset * FRAME :], dtype=np.float64)
        rough, times = pyworld.dio(sound, RATE, f0_floor=70, f0_ceil=500)
        pitch = pyworld.stonemask(sound, rough, times, RATE)
        begin = self.start - offset
        end = len(sound) // FRAME if last else self._cut(sound, pitch, begin)
        if end is None:
            return None
        voiced = pitch > 0
        # The usual pitch stands in for the sentence's own until enough of it has been heard.
        heard = np.concatenate([*self.seen, pitch[begin:][voiced[begin:]]])
        middle = np.median(np.concatenate([heard, np.full(60, self.pitch)]))
        if self.keep >= 1:
            middle = self.pitch  # Leaves the pitch as it was.
        changed = pitch.copy()
        changed[voiced] = self.pitch * (pitch[voiced] / middle) ** self.keep
        shape = pyworld.cheaptrick(sound, pitch, times, RATE)
        breath = pyworld.d4c(sound, pitch, times, RATE)
        step = self.step
        made = pyworld.synthesize(changed, shape, breath, RATE, step / RATE * 1000)
        out = made[begin * step : len(sound) * step // FRAME if last else end * step].copy()
        if self.tail is not None:
            size = min(JOIN, len(out), len(self.tail))
            fade = np.linspace(0, 1, size)
            out[:size] = out[:size] * fade + self.tail[:size] * (1 - fade)
        self.tail = made[end * step : end * step + JOIN]
        self.seen.append(pitch[begin:end][voiced[begin:end]])
        self.start = offset + end
        return out.astype(np.float32)

    @staticmethod
    def _cut(sound: np.ndarray, pitch: np.ndarray, begin: int) -> int | None:
        """The quietest unvoiced frame, away from both edges, or None to wait for more sound."""
        edge = 8
        low, high = begin + round(FIRST * RATE / FRAME / 2), len(sound) // FRAME - edge
        best, level = None, np.inf
        for frame in range(low, high):
            if pitch[frame - 2 : frame + 3].any():
                continue
            power = np.square(sound[(frame - 2) * FRAME : (frame + 3) * FRAME]).sum()
            if power < level:
                best, level = frame, power
        return best


def pace(text: str) -> float:
    value = float(text)
    if not 0.8 <= value <= 1.6:
        raise ValueError(text)
    return value


def share(text: str) -> float:
    value = float(text)
    if not 0 <= value <= 1:
        raise ValueError(text)
    return value


def calm(speak, keep: float, speed: float = 1.0):
    """Wraps the function from `engines.load_tts`. `keep` is the share of expression to keep."""

    def quieter(text: str, lang: str, voice: str):
        if keep >= 1 and speed == 1:
            yield from speak(text, lang, voice)
            return
        change = Calm(PITCH[voice], keep, speed)
        for piece, rate in speak(text, lang, voice):
            if rate != RATE:
                raise ValueError(f"expected speech at {RATE} Hz, got {rate}")
            made = change.feed(piece)
            if made is not None:
                yield made, rate
        made = change.finish()
        if made is not None:
            yield made, rate

    return quieter
