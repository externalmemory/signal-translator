import subprocess

import pytest

from signal_translator import keeper


def run(results):
    waits, left, now = [], list(results), [0.0]
    code = keeper.keep(lambda: left.pop(0), lambda s: waits.append(s), lambda: now[0])
    return code, waits, left


def test_a_failed_start_is_not_repeated():
    assert run([(1, False), (0, True)]) == (1, [], [(0, True)])


def test_a_failure_in_use_is_repeated_even_if_the_next_start_fails():
    assert run([(1, True), (1, False), (-11, True), (0, True)]) == (0, [1, 2, 4], [])


def test_it_gives_up_in_the_end(capsys):
    code, waits, _ = run([(1, True)] * 9)
    assert code == 1 and len(waits) == keeper.MOST
    assert "GIVING UP" in capsys.readouterr().out


def test_only_the_translation_server_is_ended(tmp_path):
    state = keeper.State(tmp_path)
    state.end_server()  # None was started.
    other = subprocess.Popen(["sleep", "30"])
    state.server.write_text(str(other.pid))
    state.end_server()
    assert other.poll() is None and not state.server.exists()
    other.kill()


def test_only_one_translator_runs(tmp_path):
    lock = keeper.only_one(tmp_path / "lock")
    with pytest.raises(RuntimeError, match="already running"):
        keeper.only_one(tmp_path / "lock")
    lock.close()
    keeper.only_one(tmp_path / "lock").close()
