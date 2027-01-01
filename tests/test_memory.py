from types import SimpleNamespace

import pytest

from signal_translator import memory

GB = memory.GB


def stat(wired, anonymous, compressed=0.5):
    pages = lambda size: f"{int(size * GB / 16384)}."
    return (
        "Mach Virtual Memory Statistics: (page size of 16384 bytes)\n"
        f"Pages wired down:     {pages(wired)}\nAnonymous pages:    {pages(anonymous)}\n"
        f"Pages stored in compressor:  99.\nPages occupied by compressor:  {pages(compressed)}\n"
    )


@pytest.mark.parametrize("wired, anonymous, files, expected", [
    (2.5, 12, 17, 32), (27, 5, 17, 32.5), (3, 5, 0, 8.5),  # An idle model, a working one, and none.
])
def test_model_files_count_once(wired, anonymous, files, expected):
    assert memory.used(stat(wired, anonymous), files * GB) / GB == pytest.approx(expected, abs=0.1)


def test_model_files_are_found(tmp_path):
    names = ["My model.gguf", "big-00001-of-00002.gguf", "big-00002-of-00002.gguf", "small.gguf"]
    for name in names:
        (tmp_path / name).touch()
    found = memory.model_files(
        f"/x/llama-server --model {tmp_path}/My model.gguf --port 1\n"
        f"/x/llama-server -m {tmp_path}/big-00001-of-00002.gguf\n"
        f"/x/llama-server --no-mmap -m {tmp_path}/small.gguf\n"
        f"/x/llama-server -m {tmp_path}/gone.gguf\nother --model {tmp_path}/small.gguf\n"
    )
    assert sorted(path.name for path in found) == sorted(names[:3])


@pytest.mark.parametrize("anonymous, short", [(5, False), (15, False), (25, True)])
def test_when_memory_is_short(monkeypatch, anonymous, short):
    answers = {"sysctl": "51539607552\n", "ps": "", "vm_stat": stat(3, anonymous)}
    monkeypatch.setattr(memory, "_output", lambda name, *_: answers[name])
    assert bool(memory.shortage()) == short


def test_it_starts_if_it_cannot_tell(monkeypatch):
    monkeypatch.setattr(memory, "_output", lambda *_: "something new")
    assert memory.go_ahead()


@pytest.mark.parametrize("answer, starts", [("Start Anyway\n", True), ("Don't Start\n", False), ("\n", False)])
def test_the_owner_decides(monkeypatch, capsys, answer, starts):
    monkeypatch.setattr(memory, "shortage", lambda: "Too little.")
    monkeypatch.setattr(memory.subprocess, "run", lambda *_, **__: SimpleNamespace(stdout=answer))
    assert memory.go_ahead() == starts
    assert "NOT ENOUGH MEMORY: Too little." in capsys.readouterr().out
