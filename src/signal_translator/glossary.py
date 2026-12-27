"""Names and terms that must be translated one way. The list is private and stays out of the repo."""

from pathlib import Path

from . import scoring
from .answer import HOME

PATH = HOME / "glossary.txt"
HELP = """\
# Names and terms to translate one way. One per line: English = Russian
# Put the usual form first. Add other spellings the translator should know after a |
#   Kowalski | Kovalsky = Ковальский
# Changes apply from the next sentence. Lines with # are ignored.
"""


def parse(text: str) -> list[dict[str, list[str]]]:
    terms = []
    for line in text.splitlines():
        english, equals, russian = line.partition("=")
        if line.strip().startswith("#") or not equals:
            continue
        sides = [[form.strip() for form in side.split("|") if form.strip()] for side in (english, russian)]
        if all(sides):
            terms.append({"en": sides[0], "ru": sides[1]})
    return terms


def _same(word: str, wanted: str) -> bool:
    """Allows for endings: Ковальский, Ковальского."""
    if any(c.isdigit() for c in wanted) or len(wanted) <= 2:
        return word == wanted
    stem = wanted[: max(3, len(wanted) - 2)]
    return word.startswith(stem) and len(word) <= len(wanted) + 3


def mentions(text: str, form: str) -> bool:
    words, wanted = scoring.normalise(text).split(), scoring.normalise(form).split()
    return bool(wanted) and any(
        all(map(_same, words[i : i + len(wanted)], wanted))
        for i in range(len(words) - len(wanted) + 1)
    )


class Glossary:
    def __init__(self, path: Path = PATH):
        self.path, self.changed, self.terms = path, None, []

    def load(self) -> list[dict[str, list[str]]]:
        """Reads the file again if it was edited."""
        try:
            changed = self.path.stat().st_mtime_ns
            if changed != self.changed:
                self.terms = parse(self.path.read_text("utf-8"))
                self.changed = changed
        except FileNotFoundError:
            self.terms, self.changed = [], None
        except (OSError, UnicodeDecodeError):
            pass  # A half-saved file must not cost a sentence. Keep the last good list.
        return self.terms

    def find(self, text: str, target: str) -> list[tuple[str, str]]:
        """The terms in `text`, each with its translation."""
        source = "en" if target == "ru" else "ru"
        found = []
        for term in self.load():
            for form in term[source]:
                if mentions(text, form):
                    found.append((form, term[target][0]))
                    break
        return found


def glossary(_args) -> bool:
    """Open the list of names and terms to translate one way."""
    import subprocess

    if not PATH.exists():
        PATH.parent.mkdir(parents=True, exist_ok=True)
        PATH.write_text(HELP, "utf-8")
    print(f"{len(Glossary().load())} terms in {PATH}")
    return subprocess.run(["open", "-e", str(PATH)]).returncode == 0


def add_command(commands) -> None:
    commands.add_parser("glossary", help=glossary.__doc__).set_defaults(run=glossary)
