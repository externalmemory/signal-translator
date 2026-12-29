import threading

import pytest

from signal_translator import chat


@pytest.mark.parametrize("text, target", [
    ("Увидимся завтра в 10?", "en"), ("See you at 10", "ru"), ("ok", "ru"), ("Да", "en"),
    ("Смотри https://example.com/some/long/path", "en"),
    ("👍", None), ("https://example.com/page", None), ("12:30", None), ("Побачимось о п'ятій, її дім", None),
    ("a" * 2000, None),
])
def test_which_messages_are_translated(text, target):
    assert chat.wanted(text) == target


class Signal:
    """Stands in for Signal: `new` arrives at the next look."""

    def __init__(self):
        self.new, self.call, self.sent, self.gone, self.now = [], False, [], False, 0.0
        self.chat = chat.Chat(lambda text, target: (f"[{target}] {text}", 0, 0), self.ask, lambda: self.now)

    def arrive(self, *texts, where="a", age=0):
        self.new += [{"id": text, "body": text, "chat": where, "age": age} for text in texts]

    def ask(self, request):
        if self.gone:
            raise ConnectionRefusedError
        if request["do"] == "look":
            new, self.new = self.new, []
            return {"messages": new, "call": self.call}
        self.sent.append((request["id"], request["text"]))
        return {"result": "sent"}

    def steps(self, count):
        for _ in range(count):
            self.chat.step()


def test_messages_are_answered_in_order_without_showing_them(capsys):
    signal = Signal()
    signal.arrive("Секрет", "secret", "👍")
    signal.steps(4)
    assert signal.sent == [("Секрет", "[en] Секрет"), ("secret", "[ru] secret")]
    shown = capsys.readouterr().out
    assert "екрет" not in shown and "secret" not in shown and "left alone" in shown


def test_messages_wait_during_a_call():
    signal = Signal()
    signal.call = True
    signal.arrive("one")
    signal.steps(3)
    assert signal.sent == []
    signal.call = False
    signal.steps(1)
    assert len(signal.sent) == 1


def test_old_messages_and_those_sent_while_chat_is_off_are_left_alone():
    signal = Signal()
    signal.arrive("old", age=chat.OLDEST + 1)
    signal.chat.switch()
    signal.arrive("off")
    signal.steps(2)
    signal.chat.switch()
    signal.arrive("late", age=chat.OLDEST + 1)
    signal.arrive("new")
    signal.steps(3)
    assert [id for id, _ in signal.sent] == ["new"]


def test_replies_are_limited_in_each_chat():
    signal = Signal()
    signal.arrive(*[f"message {n}" for n in range(chat.MOST + 5)])
    signal.arrive("other", where="b")
    signal.steps(chat.MOST + 7)
    assert len(signal.sent) == chat.MOST + 1 and signal.sent[-1][0] == "other"
    signal.now = 61
    signal.arrive("again")
    signal.steps(1)
    assert signal.sent[-1][0] == "again"


def test_a_missing_signal_gives_one_warning_and_then_recovers(capsys):
    signal = Signal()
    signal.gone = True
    signal.steps(2)
    assert capsys.readouterr().out == "" and signal.chat.status == "on"
    signal.now = 200
    signal.steps(3)
    assert capsys.readouterr().out.count("WARNING") == 1 and signal.chat.status == "not working"
    signal.gone = False
    signal.steps(1)
    assert signal.chat.status == "on"


def test_a_failed_translation_does_not_stop_the_next():
    signal = Signal()
    good = signal.chat.translate
    signal.chat.translate = lambda *_: 1 / 0
    signal.arrive("one", "two")
    signal.steps(1)
    signal.chat.translate = good
    signal.steps(1)
    assert [id for id, _ in signal.sent] == ["two"]


def test_it_stops_when_told():
    signal, stop = Signal(), threading.Event()
    stop.set()
    signal.chat.run(stop)
    assert signal.sent == []
