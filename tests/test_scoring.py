import json
from pathlib import Path

import pytest

from signal_translator import engines, scoring

CLIPS = json.loads((Path(__file__).parent.parent / "benchmark/clips.json").read_text())


def test_word_errors():
    assert scoring.word_errors("one two three", "One, two three!") == (0, 3)
    assert scoring.word_errors("one two three", "one three four") == (2, 3)
    assert scoring.word_errors("ещё раз", "еще раз") == (0, 2)
    assert scoring.word_errors("one two", "") == (2, 2)


def test_formatting_is_not_an_error():
    assert scoring.word_errors("ten of them, 2 percent", "10 of them, 2%")[0] == 0
    assert scoring.word_errors("на два часа, 8,5 процента", "на 2 часа, 8,5%")[0] == 0
    assert scoring.word_errors("$3,480 at 555-0142", "3480 dollars at 5550142")[0] == 0
    assert scoring.word_errors("ten", "2")[0] == 1


@pytest.mark.parametrize("text", ["$3,480", "3 480", "3480", "3\u00a0480"])
def test_grouped_thousands(text):
    assert scoring.contains(f"Total {text} today", "3480")


def test_contains_allows_case_endings_but_not_other_numbers():
    assert scoring.contains("Позвоните Елене Щербаковой", "щербаков")
    assert not scoring.contains("gate 140", "14")
    assert scoring.contains("call +1 555-01-42", "5550142")


def test_spoken_or_written_numbers_both_count():
    clip = {"text": "Gate 14.", "spoken": "Gate fourteen."}
    assert scoring.clip_errors(clip, "gate fourteen")[0] == 0
    assert scoring.clip_errors(clip, "gate 14")[0] == 0
    assert scoring.clip_errors(clip, "gate 40")[0] == 1


def test_language():
    assert scoring.language("Привет, Tom") == "ru"
    assert scoring.language("Hello") == "en"


def test_percentile():
    assert scoring.percentile(list(range(1, 21)), 90) == 18
    assert scoring.percentile([5.0], 90) == 5.0


@pytest.mark.parametrize("clip", CLIPS, ids=lambda c: c["id"])
def test_scripts_satisfy_their_own_requirements(clip):
    assert scoring.missing(clip["text"], clip["must_hear"]) == []
    assert scoring.missing(clip.get("spoken", clip["text"]), clip["must_hear"]) == []
    assert scoring.missing(clip["reference"], clip["must_translate"]) == []
    assert scoring.language(clip["text"]) == clip["lang"] != scoring.language(clip["reference"])


def test_translation_never_leaves_this_mac():
    with pytest.raises(ValueError):
        engines.Translator("any", "http://192.168.1.5:8081")


def test_identical_translations_are_judged_once(tmp_path, monkeypatch):
    from argparse import Namespace

    from signal_translator import benchmark

    monkeypatch.setattr(benchmark, "RESULTS", tmp_path)
    for model, text in (("a", "Привет"), ("b", "Привет"), ("c", "Алло")):
        row = {"id": "en01", "text": text}
        (tmp_path / f"translate-scripts-{model}.json").write_text(json.dumps([row]))
    asked = []
    monkeypatch.setattr("builtins.input", lambda question: asked.append(question) or "u")
    monkeypatch.setattr(benchmark, "SCRIPTS", Path(__file__).parent.parent / "benchmark/clips.json")
    assert benchmark.judge(Namespace(what="translations"))
    assert len(asked) == 2
    assert len(json.loads((tmp_path / "judged-translations.json").read_text())) == 3
