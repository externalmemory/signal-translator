import shutil
import subprocess

import pytest

from signal_translator import answer


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(answer, "CALLERS", tmp_path / "callers.txt")
    monkeypatch.setattr(answer, "APP", tmp_path / "helper.app")
    return tmp_path


def test_nobody_is_answered_until_someone_is_listed(home):
    assert answer.callers() == []
    answer.CALLERS.write_text(answer.CALLERS_HELP + "\n# Off\n", "utf-8")
    assert answer.callers() == []
    with pytest.raises(ValueError, match="no callers listed"):
        answer.start(1)


def test_callers_are_read_one_per_line(home):
    answer.CALLERS.write_text(answer.CALLERS_HELP + "  Анна Example \n\nSam Example\n", "utf-8")
    assert answer.callers() == ["Анна Example", "Sam Example"]
    with pytest.raises(ValueError, match="answer-setup"):
        answer.start(1)


def test_only_complete_lines_are_reported(home):
    helper = answer.Helper(home)
    helper.output.write_text("Ответ one\npart", "utf-8")
    assert helper.lines() == ["Ответ one"]
    helper.output.write_text("Ответ one\npart two\n", "utf-8")
    assert helper.lines() == ["part two"]
    assert helper.lines() == []


@pytest.mark.skipif(not shutil.which("swiftc"), reason="needs Xcode's tools")
def test_the_helper_leaves_only_an_empty_call(tmp_path):
    program = tmp_path / "answer"
    subprocess.run(["swiftc", str(answer.SOURCE), "-o", str(program)], check=True)
    assert subprocess.run([str(program), "--self-test"], capture_output=True, text=True).stdout == "OK\n"
