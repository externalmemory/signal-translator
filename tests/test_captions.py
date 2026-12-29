import io
import shutil
import subprocess
import time
from types import SimpleNamespace

import numpy as np
import pytest

from signal_translator import audio, captions
from signal_translator.live import Player, Utterance


def test_groups_hold_every_word_once_and_break_at_pauses():
    words = "Алло, вы меня слышите? Кажется, связь только что прерывалась.".split()
    found = [[words[i] for i in group] for group in captions.groups(words)]
    assert found == [["Алло,"], ["вы", "меня", "слышите?"], ["Кажется,"], ["связь", "только", "что"], ["прерывалась."]]
    assert captions.groups([]) == []
    assert captions.groups(["a" * 40]) == [range(0, 1)]


def test_words_follow_the_recogniser_and_the_rest_are_placed_between():
    timing = captions.Timing("The total is three hundred dollars today")
    timing.update([("The", 0.2), ("total", 0.4), ("is", 0.8), ("300", 1.0), ("dollars", 2.0)])
    assert timing.starts[:3] == [0.2, 0.4, 0.8] and timing.starts[5] == 2.0
    assert 0.8 < timing.starts[3] < timing.starts[4] < 2.0 < timing.starts[6]
    timing.update([("The", 0.2), ("total", 0.4), ("is", 0.8)], end=2.0)
    assert timing.starts == sorted(timing.starts) and timing.starts[-1] < 2.0


def test_words_are_placed_even_if_nothing_was_recognised():
    timing = captions.Timing("Да, 12.")
    timing.update([], end=1.0)
    assert len(timing.starts) == 2 and timing.starts == sorted(timing.starts)
    assert captions.Timing("").screen(5) == (0, [])


def test_the_screen_shows_the_group_that_is_spoken():
    timing = captions.Timing("Can you hear me?")
    timing.update([("can", 0.5), ("you", 0.7), ("hear", 0.9), ("me", 1.2)])
    assert timing.screen(0.3) == (0, [])
    assert timing.screen(0.71) == (2, ["Can", "you", "hear"])
    assert timing.screen(9) == (1, ["me?"])


def test_the_player_counts_what_was_played():
    player, utterance = Player(), Utterance(np.zeros(1), 0)
    player.add(np.ones(100, np.float32), utterance)
    out = np.zeros((60, 2), np.float32)
    for played in (60, 100, 100):
        player.fill(out, 60, None, None)
        assert utterance.played == played and player.current is utterance


@pytest.fixture
def shown(tmp_path, monkeypatch):
    """Captions with a program that writes what it is told into a file."""
    monkeypatch.setattr(captions, "OFF", tmp_path / "off")
    program, log = tmp_path / "program", tmp_path / "log"
    program.write_text(f"#!/bin/sh\necho ready\ncat >> '{log}'\n")
    program.chmod(0o755)
    log.touch()
    player = Player()
    made = captions.Captions(program, player)
    made.log = log
    yield made
    made.close()


def wait_for(test):
    end = time.monotonic() + 5
    while not test():
        assert time.monotonic() < end, "too slow"
        time.sleep(0.01)


def playing(shown, text="Good morning"):
    utterance = Utterance(np.zeros(1), 0)
    utterance.timing = captions.Timing(text)
    utterance.timing.update([("Good", 0.1), ("morning", 0.4)])
    utterance.played = int(0.2 * audio.RATE)
    shown.player.current = utterance
    return utterance


def test_words_are_sent_as_they_play_and_then_cleared(shown):
    utterance = playing(shown)
    wait_for(lambda: "\t1\tGood\tmorning\n" in shown.log.read_text())
    utterance.played = int(0.5 * audio.RATE)
    wait_for(lambda: shown.log.read_text().endswith("\t2\tGood\tmorning\n"))
    wait_for(lambda: shown.log.read_text().endswith("\t0\t0\t0\n"))


def test_muting_and_turning_off_clear_the_screen(shown):
    playing(shown)
    wait_for(lambda: "Good" in shown.log.read_text())
    shown.player.round += 1
    wait_for(lambda: shown.log.read_text().endswith("\t0\t0\t0\n"))
    shown.switch()
    assert not shown.showing and captions.OFF.exists()
    shown.switch()
    assert shown.showing and not captions.OFF.exists()


def test_a_failure_is_reported_and_can_be_retried(shown):
    shown.process.kill()
    wait_for(lambda: shown.failed)
    assert not shown.showing
    shown.switch()
    shown.switch()
    assert shown.showing
    playing(shown)
    wait_for(lambda: "Good" in shown.log.read_text())


def test_a_timing_error_never_reaches_the_voice(shown):
    utterance = playing(shown)
    utterance.sound = [np.zeros(4800, np.float32)]

    def broken(_samples):
        raise RuntimeError

    shown.follow(utterance, broken, done=True)
    assert "RuntimeError" in shown.failed


def test_the_reason_for_a_failure_is_passed_on():
    made = captions.Captions.__new__(captions.Captions)
    made.failed, made.closed = "", SimpleNamespace(is_set=lambda: False)
    made.process = SimpleNamespace(stdout=io.StringIO("FAIL not installed\n"))
    made._read(made.process)
    assert made.failed == "not installed"


@pytest.mark.skipif(not shutil.which("swiftc"), reason="needs Xcode's tools")
def test_a_picture_shows_only_the_words_spoken_so_far(tmp_path, monkeypatch):
    monkeypatch.setattr(captions, "HOME", tmp_path)
    program = captions.build()
    assert captions.build() == program
    size = []
    for count in "012":
        file = tmp_path / f"{count}.png"
        subprocess.run([program, "--picture", file, "listening", "0", "0", count, "Доброе", "утро"], check=True)
        size.append(file.stat().st_size)
    assert size[0] < size[1] < size[2]
    pictures = set()
    for state in (["listening", "0", "0"], ["listening", "5", "0"], ["thinking", "0", "0"], ["muted", "0", "0"], ["listening", "0", "2"]):
        subprocess.run([program, "--picture", file, *state, "0"], check=True)
        pictures.add(file.read_bytes())
    assert len(pictures) == 5


def test_louder_sound_lights_more():
    assert captions.lights(0) == captions.lights(0.001) == 0
    assert captions.lights(1) == captions.LIGHTS
    assert 0 < captions.lights(0.03) < captions.lights(0.1) < captions.LIGHTS


def test_the_state_is_sent_and_the_lights_go_out_one_by_one(shown):
    state = ["thinking", 1.0, 2]
    shown.look = lambda: tuple(state)
    wait_for(lambda: "thinking\t12\t2\t0\n" in shown.log.read_text())
    state[:] = ["muted", 0.0, 0]
    wait_for(lambda: shown.log.read_text().endswith("muted\t0\t0\t0\n"))
    assert all(f"muted\t{lit}\t0\t0\n" in shown.log.read_text() for lit in range(12))
