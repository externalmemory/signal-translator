from types import SimpleNamespace

from signal_translator import engines
from signal_translator.glossary import HELP, Glossary, mentions, parse


def test_the_file_format():
    assert parse(HELP + "\n Kowalski|Kovalsky = Ковальский \nbroken\n= x\n") == [
        {"en": ["Kowalski", "Kovalsky"], "ru": ["Ковальский"]}
    ]


def test_words_match_with_other_endings():
    assert mentions("Я говорил с Ковальским вчера", "Ковальский")
    assert mentions("Договор с Северной звездой готов", "Северная звезда")
    assert not mentions("Ковать железо", "Ковальский")
    assert not mentions("Я был там", "Ян")


def test_edits_are_noticed_and_other_spellings_found(tmp_path):
    path = tmp_path / "glossary.txt"
    book = Glossary(path)
    assert book.find("Kovalsky is here", "ru") == []
    path.write_text("Kowalski | Kovalsky = Ковальский", "utf-8")
    assert book.find("Kovalsky is here", "ru") == [("Kovalsky", "Ковальский")]
    assert book.find("Ковальского нет", "en") == [("Ковальский", "Kowalski")]


def test_the_prompt_names_only_terms_in_the_sentence():
    book = SimpleNamespace(find=lambda text, _: [("Kovalsky", "Ковальский")] if "Kov" in text else [])
    translator = engines.Translator("m", "http://127.0.0.1:1", book.find)
    prompts = []
    translator._ask = lambda prompt: (prompts.append(prompt) or "ответ", 0, 0)
    translator.for_speech("Kovalsky is here", "ru")
    translator.for_speech("Kovalsky has 3", "ru")
    translator.for_speech("Nobody is here", "ru")
    assert all(p.startswith("Reference the following translations:\nKovalsky translates to Ковальский\n\n") for p in prompts[:2])
    assert prompts[2].startswith("Translate")
