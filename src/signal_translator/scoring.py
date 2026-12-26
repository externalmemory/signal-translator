"""Text scoring for the benchmark. No models or audio needed."""

import math
import re

# Small numbers as words, with the common Russian case forms.
NUMBER_WORDS = {
    "1": ("one", "один", "одна", "одно", "одного", "одной"), "2": ("two", "два", "две", "двух", "двум"),
    "3": ("three", "три", "трех"), "4": ("four", "четыре", "четырех"), "5": ("five", "пять", "пяти"),
    "6": ("six", "шесть", "шести"), "7": ("seven", "семь", "семи"), "8": ("eight", "восемь"),
    "9": ("nine", "девять", "девяти"), "10": ("ten", "десять", "десяти"),
}


def normalise(text: str) -> str:
    text = text.lower().replace("ё", "е").replace("'", "").replace("’", "")
    text = re.sub(r"\$\s?([\d.,]*\d)", r"\1 dollars", text)
    text = re.sub(r"%|\bpercent\b|\bпроцент\w*", " percent ", text)
    text = re.sub(r"(?<=\d)-(?=\d)", "", text)  # 555-0142
    # Join grouped thousands, so 2,765 and 2 765 both become 2765.
    text = re.sub(r"(?<=\d)[ ,.\u00a0\u202f](?=\d{3}(?!\d))", "", text)
    return " ".join(re.findall(r"[^\W_]+", text))


def same_word(a: str, b: str) -> bool:
    return a == b or b in NUMBER_WORDS.get(a, ()) or a in NUMBER_WORDS.get(b, ())


def word_errors(reference: str, heard: str) -> tuple[int, int]:
    """Edit distance in words, and the number of reference words."""
    ref, hyp = normalise(reference).split(), normalise(heard).split()
    row = list(range(len(hyp) + 1))
    for i, expected in enumerate(ref, 1):
        previous, row[0] = row[0], i
        for j, word in enumerate(hyp, 1):
            previous, row[j] = row[j], min(
                row[j] + 1, row[j - 1] + 1, previous + (not same_word(expected, word))
            )
    return row[-1], len(ref)


def clip_errors(clip: dict, heard: str) -> tuple[int, int]:
    """Numbers may come back as digits or as words: the closer form counts."""
    text = clip["text"]
    forms = [text, text.replace("-", " "), clip.get("spoken", text)]
    return min((word_errors(form, heard) for form in forms), key=lambda e: e[0] / e[1])


def contains(text: str, item: str) -> bool:
    """Is `item` in `text`? Words match by their beginning, to allow for case endings."""
    words, wanted = normalise(text).split(), normalise(item).split()
    if len(wanted) == 1 and wanted[0].isdigit() and len(wanted[0]) >= 7:
        return wanted[0] in re.sub(r"\D", "", text)  # A phone number, however it is grouped.

    def same(word: str, want: str) -> bool:
        return word == want if want[0].isdigit() else word.startswith(want)

    return any(
        all(map(same, words[i : i + len(wanted)], wanted))
        for i in range(len(words) - len(wanted) + 1)
    )


def missing(text: str, required: list[list[str]]) -> list[str]:
    """The required names and numbers that are absent. Each one lists accepted spellings."""
    return [options[0] for options in required if not any(contains(text, o) for o in options)]


def language(text: str) -> str:
    """The live translator will choose its direction this way: Cyrillic or Latin."""
    cyrillic = len(re.findall(r"[а-яё]", text.lower()))
    latin = len(re.findall(r"[a-z]", text.lower()))
    return "ru" if cyrillic > latin else "en"


def percentile(values: list[float], percent: float) -> float:
    """Nearest-rank percentile, so 90 means that 90% of values are at or below it."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * percent / 100) - 1)]
