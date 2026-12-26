"""Runs the commands against simulated loopback devices, so no audio hardware is needed."""

import argparse
import sys
import types

import numpy as np
import pytest

NAMES = ["BlackHole 2ch", "BlackHole 16ch"]


class FakeAudio(types.ModuleType):
    """Whatever is played to a device is heard on it, plus on any device in `leaks`."""

    PortAudioError = RuntimeError

    def __init__(self):
        super().__init__("sounddevice")
        self.inputs = []
        self.leaks = {}
        self.drop_block = None
        self.stopped = set()
        self.blocks = 0
        fake = self

        class InputStream:
            def __init__(self, device, samplerate, channels, callback):
                self.device, self.callback = device, callback

            def start(self):
                fake.inputs.append(self)

            def stop(self):
                fake.inputs.remove(self)

            def close(self):
                pass

        class OutputStream:
            latency = 0

            def __init__(self, device, samplerate, channels):
                self.device = device
                # macOS stops a recorder on this device if another one was opened after it.
                fake.stopped |= {s for s in fake.inputs[:-1] if s.device == device}

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def write(self, data):
                fake.blocks += 1
                if fake.blocks == fake.drop_block:
                    return False
                for stream in fake.inputs:
                    if stream in fake.stopped:
                        continue
                    linked = stream.device == self.device or fake.leaks.get(self.device) == stream.device
                    stream.callback(data if linked else np.zeros_like(data), len(data), None, None)
                return False

        self.InputStream, self.OutputStream = InputStream, OutputStream

    def query_devices(self, index=None):
        devices = [{"name": n, "default_samplerate": 48000.0} for n in NAMES]
        return devices if index is None else devices[index]


@pytest.fixture
def world(monkeypatch):
    fake = FakeAudio()
    monkeypatch.setitem(sys.modules, "sounddevice", fake)
    for name in ("signal_translator.audio", "signal_translator.cli"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    from signal_translator import audio, cli

    # `from package import module` can return a stale attribute from an earlier test.
    monkeypatch.setattr(audio, "sd", fake)
    monkeypatch.setattr(cli, "audio", audio)
    monkeypatch.setattr(cli.time, "sleep", lambda _s: None)
    return fake, audio, cli


def test_wav_round_trip(world, tmp_path):
    _, audio, _ = world
    original = np.linspace(-0.9, 0.9, 4800, dtype=np.float32)
    audio.write_wav(tmp_path / "x.wav", original)
    assert np.allclose(audio.read_wav(tmp_path / "x.wav"), original, atol=1e-4)


def test_selftest_passes_on_clean_devices(world):
    assert world[2].selftest(None)


def test_selftest_catches_a_leak_between_devices(world):
    world[0].leaks = {0: 1}
    assert not world[2].selftest(None)


def test_selftest_catches_a_dropped_block(world):
    world[0].drop_block = 100
    assert not world[2].selftest(None)


def test_selftest_reports_a_recorder_that_stops_early(world, monkeypatch, capsys):
    fake, _, cli = world
    start = fake.InputStream.start

    def start_then_stop(stream):
        start(stream)
        fake.stopped.add(stream)

    monkeypatch.setattr(fake.InputStream, "start", start_then_stop)
    assert not cli.selftest(None)
    output = capsys.readouterr().out
    assert "recorder stopped early" in output
    assert "microphone permission" not in output


def test_loopcheck(world, tmp_path):
    from test_analysis import speechlike

    fake, audio, cli = world
    path = tmp_path / "clip.wav"
    audio.write_wav(path, speechlike(6, 1))
    args = argparse.Namespace(clip=path)
    assert cli.loopcheck(args)
    fake.leaks = {0: 1}
    assert not cli.loopcheck(args)


def test_record_reports_silence(world, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert not world[2].record(argparse.Namespace(seconds=1))
