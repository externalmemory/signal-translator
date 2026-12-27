from types import SimpleNamespace

import numpy as np
import pytest

from signal_translator import live
from signal_translator.live import FRAME, FRAME_SECONDS, Player, Segmenter, Utterance


def feed(segmenter, speech):
    """`speech` lists (seconds, probability). Returns the utterances, in seconds."""
    found = []
    for seconds, probability in speech:
        for _ in range(round(seconds / FRAME_SECONDS)):
            samples = segmenter.feed(np.zeros(FRAME, np.float32), probability)
            if samples is not None:
                found.append(len(samples) / 16_000)
    return found


def test_a_pause_ends_an_utterance_and_a_short_gap_does_not():
    assert len(feed(Segmenter(), [(1, 0), (2, 0.9), (0.4, 0), (2, 0.9), (1, 0)])) == 1
    assert len(feed(Segmenter(), [(1, 0), (2, 0.9), (1, 0), (2, 0.9), (1, 0)])) == 2


def test_the_start_of_a_word_is_kept():
    assert feed(Segmenter(), [(1, 0), (2, 0.9), (1, 0)])[0] == pytest.approx(0.3 + 2 + 0.7, abs=0.07)


def test_a_click_is_ignored_but_a_short_word_is_not():
    assert feed(Segmenter(), [(1, 0), (0.1, 0.9), (1, 0)]) == []
    assert len(feed(Segmenter(), [(1, 0), (0.3, 0.9), (1, 0)])) == 1


def test_a_monologue_is_cut_without_losing_any_of_it():
    found = feed(Segmenter(longest=5), [(12, 0.9), (1, 0)])
    assert len(found) == 3
    assert sum(found) == pytest.approx(12.7, abs=0.1)


def test_meter_tells_silence_from_sound():
    meter = live.Meter(every=FRAME_SECONDS)
    loud, silent = np.full(FRAME, 0.1), np.zeros(FRAME)
    assert meter.feed(silent, 0) is None
    assert "peak -20 dBFS" in meter.feed(loud, 0)
    assert "silent" in meter.feed(silent, 0)
    assert meter.feed(silent, 0) is None  # Said once, not every 10 s.


@pytest.mark.parametrize("up, down", [(1, 3), (2, 1)])
def test_resampling_in_blocks_matches_one_pass(up, down):
    pytest.importorskip("scipy")
    signal = np.sin(np.arange(9600) / 20).astype(np.float32)
    whole = live.Resampler(up, down)(signal)
    blocks = live.Resampler(up, down)
    parts = [blocks(signal[i : i + 960]) for i in range(0, 9600, 960)] + [blocks(signal[:0])]
    assert len(whole) == 9600 * up // down
    assert np.allclose(np.concatenate(parts), whole, atol=1e-5)
    assert np.abs(whole[len(whole) // 2 :]).max() == pytest.approx(1, abs=0.02)


def test_player_joins_pieces_and_fills_with_silence():
    player, first, second = Player(), Utterance(np.zeros(1), 0), Utterance(np.zeros(1), 0)
    player.add(np.full(3, 0.1), first)
    player.add(np.full(3, 0.2), second)
    out = np.ones((4, 2))
    player.fill(out, 4, None, None)
    assert out[:, 0].tolist() == [0.1, 0.1, 0.1, 0.2]
    assert first.started and second.started
    player.fill(out, 4, None, None)
    assert out[:, 1].tolist() == [0.2, 0.2, 0, 0]


def interpreter(show_text=False):
    args = SimpleNamespace(voice="v", show_text=show_text, pause=0.7)
    return live.Live(args, server=None)


def run(app, text, translation="Перевод"):
    calls = []
    translator = SimpleNamespace(for_speech=lambda t, target: calls.append((t, target)) or translation)
    speak = lambda text, lang, voice: iter([(np.ones(10, np.float32), 24_000)] * 3)
    app.interpret(Utterance(np.zeros(16_000), 0), lambda _: text, translator, speak)
    return calls


def test_direction_follows_the_language_and_text_stays_private(capsys):
    pytest.importorskip("scipy")
    app = interpreter()
    assert run(app, "Good morning") == [("Good morning", "ru")]
    assert run(app, "Доброе утро") == [("Доброе утро", "en")]
    assert "morning" not in capsys.readouterr().out
    assert sum(len(piece) for piece, _ in app.player.pieces) == 2 * 3 * 20


def test_unrecognised_sound_is_reported_and_not_spoken(capsys):
    app = interpreter()
    assert run(app, " ... ") == []
    assert "No words recognised" in capsys.readouterr().out
    assert not app.player.pieces


def test_an_echo_of_the_translation_is_not_translated_again(capsys):
    pytest.importorskip("scipy")
    app = interpreter()
    run(app, "Доброе утро, коллеги", "Good morning, dear colleagues")
    played = app.recent[0]
    played.sound, played.started, played.text = [np.ones(96_000)], 100.0, "Good morning dear colleagues"
    app.player.pieces.clear()
    translator = SimpleNamespace(for_speech=lambda *_: pytest.fail("translated an echo"))
    back = Utterance(np.zeros(32_000), 102.5, began=100.5)
    app.interpret(back, lambda _: "Good morning, dear colleagues.", translator, None)
    assert "Ignored an echo" in capsys.readouterr().out
    assert not app.player.pieces


def test_muting_drops_what_was_waiting_and_survives_a_restart(tmp_path, monkeypatch):
    pytest.importorskip("scipy")
    monkeypatch.setenv("SIGNAL_TRANSLATOR_STATE", str(tmp_path))
    app = interpreter()
    old = Utterance(np.zeros(1), 0)
    app.player.add(np.ones(4), old)
    app.mute(True)
    assert app.status()[1] == "Muted" and app.state.muted.exists()
    out = np.ones((4, 2))
    app.player.fill(out, 4, None, None)
    assert not out.any() and old.started is None
    app.mute(False)
    assert not app.state.muted.exists()
    app.player.add(np.ones(4), Utterance(np.zeros(1), 0, round=app.player.round))
    app.player.fill(out, 4, None, None)
    assert out.all()


def test_a_hung_sentence_and_a_silent_device_are_failures():
    app = interpreter()
    app.last_audio = live.time.monotonic()
    app.check()
    app.busy_since = app.last_audio - live.STUCK - 1
    with pytest.raises(RuntimeError, match="one sentence"):
        app.check()
    app.last_audio -= 10
    with pytest.raises(live.audio.AudioError):
        app.check()
