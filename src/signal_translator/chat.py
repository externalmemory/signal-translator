"""Translates chat messages, and replies to each with its translation. See `host.py` for how it reaches Signal."""

import json
import re
import socket
import threading
import time
from collections import defaultdict, deque

from . import scoring
from .host import SOCKET

LONGEST = 1500  # Characters. The translation model has room for about 4000 tokens in all.
MOST = 20  # Replies in one chat in a minute. More looks like two programs answering each other.
OLDEST = 600  # Seconds. After a break, old messages are left alone.


def wanted(text: str) -> str | None:
    """The language to translate into, or None for a message to leave alone."""
    words = re.sub(r"https?://\S+|www\.\S+|\S+@\S+", " ", text)
    if len(re.findall(r"[a-zа-яё]", words.lower())) < 2 or len(text) > LONGEST:
        return None
    if re.search(r"[іїєґў]", words.lower()):  # Ukrainian or Belarusian.
        return None
    return {"en": "ru", "ru": "en"}[scoring.language(words)]


class Limit:
    def __init__(self, clock=time.monotonic):
        self.clock, self.sent = clock, defaultdict(deque)

    def allows(self, chat: str) -> bool:
        now, sent = self.clock(), self.sent[chat]
        while sent and now - sent[0] > 60:
            sent.popleft()
        if len(sent) >= MOST:
            return False
        sent.append(now)
        return True


def ask(request: dict, path=SOCKET) -> dict:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(40)
        connection.connect(str(path))
        connection.sendall(json.dumps(request).encode() + b"\n")
        answer = json.loads(connection.makefile("rb").readline())
    if "error" in answer:
        raise OSError(answer["error"])
    return answer


class Chat:
    """Never prints text or names. Nothing that goes wrong here may stop a call."""

    PATIENCE = 120  # Seconds that Signal may take to start.

    def __init__(self, translate, ask=ask, clock=time.monotonic):
        self.translate, self.ask, self.clock = translate, ask, clock
        self.on, self.waiting, self.limit = True, deque(), Limit(clock)
        self.worked, self.told = clock(), False

    @property
    def status(self) -> str:
        return "off" if not self.on else "not working" if self.told else "on"

    def switch(self) -> None:
        self.on = not self.on

    def step(self) -> float:
        """Handles one message at most. Returns how long to wait before the next step."""
        try:
            seen = self.ask({"do": "look"})
        except (OSError, ValueError):
            if not self.told and self.clock() - self.worked > self.PATIENCE:
                self.told = True
                print("WARNING: chat messages are not translated: Signal was not started by `signal-translator signal`.")
            return 5
        if self.told:
            print("Chat messages are translated again.")
        self.worked, self.told = self.clock(), False
        if not self.on:
            self.waiting.clear()
            return 1
        fresh = [message for message in seen["messages"] if message["age"] < OLDEST]
        if old := len(seen["messages"]) - len(fresh):
            print(f"Chat: {old} old messages left alone")
        self.waiting.extend(fresh)
        if not self.waiting or seen["call"]:  # Calls come first.
            return 0.5
        try:
            print(f"Chat: {self.handle(self.waiting.popleft())}")
        except Exception as error:
            print(f"WARNING: a chat message was not translated: {type(error).__name__}")
        return 0

    def handle(self, message: dict) -> str:
        target = wanted(message["body"])
        if target is None:
            return "left alone"
        if not self.limit.allows(message["chat"]):
            return "WARNING: too many messages in a minute in one chat, so one was left alone"
        start = self.clock()
        text = self.translate(message["body"], target)[0]
        if not text:
            return "WARNING: no translation"
        result = self.ask({"do": "reply", "id": message["id"], "text": text})["result"]
        return f"into {target} in {self.clock() - start:.1f} s: {result}"

    def run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            stop.wait(self.step())
