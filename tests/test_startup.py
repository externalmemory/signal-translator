import plistlib
from types import SimpleNamespace

from signal_translator import startup


def test_login_is_set_up_once_and_can_be_turned_off(tmp_path, monkeypatch):
    monkeypatch.setattr(startup, "APP", tmp_path / "Test.app")
    monkeypatch.setattr(startup, "AGENT", tmp_path / "agents/test.plist")
    monkeypatch.setattr(startup, "IDENTIFIER", "local.signal-translator.test")
    monkeypatch.setattr(startup.subprocess, "run", lambda *_, **__: None)
    assert startup.build(tmp_path / "program")
    assert not startup.build(tmp_path / "program")  # A rebuild would lose the microphone access.
    assert startup.build(tmp_path / "moved")
    startup.login(SimpleNamespace(off=False))
    agent = plistlib.loads(startup.AGENT.read_bytes())
    assert "--disable-backgrounding-occluded-windows" in agent["ProgramArguments"][2]
    assert agent["RunAtLoad"] and agent["ProgramArguments"][-1] == str(startup.APP)
    startup.login(SimpleNamespace(off=True))
    assert not startup.AGENT.exists()
