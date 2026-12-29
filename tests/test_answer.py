import shutil
import subprocess

import pytest

from signal_translator import answer


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(answer, "APP", tmp_path / "helper.app")
    return tmp_path


def test_a_missing_helper_is_not_started(home):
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


def test_the_camera_is_asked_for_with_a_file(home):
    helper = answer.Helper(home)
    helper.want_camera(True)
    assert (home / "camera").exists()
    helper.want_camera(False)
    assert not (home / "camera").exists()
