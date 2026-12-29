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


RING = b'{"msg":"[callDisposition] transitionDirectCallStatus null LocalRinging Incoming"}\n'
GROUP = b'{"msg":"[callDisposition] saveCallHistory: Saving call history: CallHistory (x, groupv2(y), Group, Ringing, Incoming, Group"}\n'
MISSED = b'{"msg":"[callDisposition] saveCallHistory: Saving call history: CallHistory (x, y, Direct, Missed, Incoming, Audio"}\n'


class Phone:
    def __init__(self, folder):
        self.log, self.now, self.woken = folder / "app.log", 0, 0
        self.log.write_bytes(RING)  # An old call.
        self.bell = answer.Bell(self.log, self.wake, lambda: self.now)

    def wake(self):
        self.woken += 1

    def write(self, text):
        with open(self.log, "ab") as file:
            file.write(text)

    def look(self, answered=False):
        return self.bell.look(answered)


@pytest.mark.parametrize("ring", [RING, GROUP])
def test_a_ringing_call_wakes_the_display_once(tmp_path, ring):
    phone = Phone(tmp_path)
    assert phone.look() == []
    phone.write(ring[:60])
    assert phone.look() == []
    phone.write(ring[60:] + MISSED)
    assert len(phone.look()) == 1
    assert phone.look() == [] and phone.woken == 1


def test_a_missed_call_does_not_wake_the_display(tmp_path):
    phone = Phone(tmp_path)
    phone.write(MISSED)
    assert phone.look() == [] and phone.woken == 0


def test_the_bell_follows_signal_to_a_new_log(tmp_path):
    phone = Phone(tmp_path)
    phone.log.rename(tmp_path / "app.log.1")
    assert phone.look() == []
    phone.write(RING)
    phone.look()
    phone.write(RING)
    phone.look()
    assert phone.woken == 2


def test_an_answered_call_that_did_not_ring_gives_a_warning(tmp_path):
    phone = Phone(tmp_path)
    assert phone.look(answered=True) == []
    phone.now = 11
    assert "WARNING" in phone.look()[0]
    phone.write(RING)
    phone.look(answered=True)
    phone.now = 30
    assert phone.look() == []
