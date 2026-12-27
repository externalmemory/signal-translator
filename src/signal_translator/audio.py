"""Virtual audio devices and WAV files."""

import time
import wave
from pathlib import Path

import numpy as np
import sounddevice as sd

RATE = 48_000
CALL_AUDIO = "BlackHole 16ch"  # Signal's speaker: we record from it
TRANSLATOR_MIC = "BlackHole 2ch"  # Signal's microphone: we play into it


class AudioError(RuntimeError):
    pass


def find_device(name: str) -> int:
    for index, device in enumerate(sd.query_devices()):
        if device["name"] == name:
            return index
    raise AudioError(f'Audio device "{name}" not found. See "Audio devices" in README.md.')


def device_rate(name: str) -> int:
    return int(sd.query_devices(find_device(name))["default_samplerate"])


class Recorder:
    """Records the first two channels of a device, mixed to mono, in memory."""

    def __init__(self, name: str):
        self.glitches = 0
        self._blocks: list[np.ndarray] = []
        self._stream = sd.InputStream(
            device=find_device(name), samplerate=RATE, channels=2, callback=self._on_audio
        )

    def _on_audio(self, data, _frames, _time, status):
        if status:
            self.glitches += 1
        self._blocks.append(data.mean(axis=1))

    def __enter__(self):
        self._stream.start()
        return self

    def __exit__(self, *_):
        self._stream.stop()
        self._stream.close()

    @property
    def audio(self) -> np.ndarray:
        return np.concatenate(self._blocks) if self._blocks else np.zeros(0, np.float32)


def play(name: str, audio: np.ndarray) -> int:
    """Plays mono audio to both channels and waits. Returns the underrun count."""
    stereo = np.repeat(audio.astype(np.float32)[:, None], 2, axis=1)
    underruns = 0
    with sd.OutputStream(device=find_device(name), samplerate=RATE, channels=2) as stream:
        for start in range(0, len(stereo), 1024):
            underrun = stream.write(stereo[start : start + 1024])
            # The first write reports the empty start-up buffer, which loses no audio.
            underruns += bool(underrun) and start > 0
        time.sleep(stream.latency)
    return underruns


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as f:
        if f.getsampwidth() != 2 or f.getframerate() != RATE:
            raise AudioError(f"{path} must be a 16-bit, {RATE} Hz WAV file.")
        data = np.frombuffer(f.readframes(f.getnframes()), "<i2")
        return data.reshape(-1, f.getnchannels()).mean(axis=1).astype(np.float32) / 32768


def write_wav(path: Path, audio: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
