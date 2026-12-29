"""Prototype: translates the messages of one Signal chat, and replies there.

It starts Signal with a debugging channel that only this program holds. The channel gives full control of
the account, so no port is opened. Signal quits when the channel closes, and is then started as usual.
"""

import ctypes
import fcntl
import json
import os
import re
import select
import signal
import subprocess
import time
from collections import deque
from pathlib import Path

from . import engines, glossary, scoring

PROGRAM = "/Applications/Signal.app/Contents/MacOS/Signal"
OPTION = "--disable-backgrounding-occluded-windows"
AREA = "Electron Isolated Context"  # Where Signal keeps its own functions.
LONGEST = 1500  # Characters. The translation model has room for about 4000 tokens in all.
MOST = 20  # Replies in a minute. More looks like two programs answering each other.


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
        self.clock, self.sent = clock, deque()

    def allows(self) -> bool:
        now = self.clock()
        while self.sent and now - self.sent[0] > 60:
            self.sent.popleft()
        if len(self.sent) >= MOST:
            return False
        self.sent.append(now)
        return True


def running() -> list[int]:
    found = subprocess.run(["pgrep", "-x", "Signal"], capture_output=True, text=True).stdout
    return [int(number) for number in found.split()]


def quit_signal(seconds: float = 20) -> bool:
    for number in running():
        os.kill(number, signal.SIGTERM)
    end = time.monotonic() + seconds
    while running():
        if time.monotonic() > end:
            return False
        time.sleep(0.2)
    return True


def in_call() -> bool:
    """Signal keeps the display on during a call."""
    held = subprocess.run(["pmset", "-g", "assertions"], capture_output=True, text=True).stdout
    return bool(re.search(r"\(Signal\):.*(NoDisplaySleep|PreventUserIdleDisplaySleep)", held))


class Channel:
    def __init__(self):
        theirs_in, self.out = os.pipe()
        self.into, theirs_out = os.pipe()
        # Out of the way of 3 and 4, which Signal expects.
        ends = [fcntl.fcntl(end, fcntl.F_DUPFD_CLOEXEC, 50) for end in (theirs_in, theirs_out)]
        os.close(theirs_in), os.close(theirs_out)
        self.text, self.number, self.events = b"", 0, []
        self.pid = self._start(*ends)
        for end in ends:
            os.close(end)

    @staticmethod
    def _start(theirs_in: int, theirs_out: int) -> int:
        """Starts Signal so that macOS checks its own microphone and camera access, not this program's."""
        c = ctypes.CDLL(None)
        attributes, actions, pid = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_int()
        c.posix_spawnattr_init(ctypes.byref(attributes))
        c.posix_spawn_file_actions_init(ctypes.byref(actions))
        c.responsibility_spawnattrs_setdisclaim(ctypes.byref(attributes), 1)
        c.posix_spawn_file_actions_adddup2(ctypes.byref(actions), theirs_in, 3)
        c.posix_spawn_file_actions_adddup2(ctypes.byref(actions), theirs_out, 4)
        for number in (1, 2):
            c.posix_spawn_file_actions_addopen(ctypes.byref(actions), number, b"/dev/null", os.O_WRONLY, 0)
        words = [PROGRAM, OPTION, "--remote-debugging-pipe"]
        settings = [f"{key}={os.environ[key]}" for key in ("HOME", "USER", "LOGNAME", "TMPDIR", "LANG") if key in os.environ]
        settings.append("PATH=/usr/bin:/bin")
        array = lambda items: (ctypes.c_char_p * (len(items) + 1))(*(item.encode() for item in items), None)
        error = c.posix_spawn(ctypes.byref(pid), PROGRAM.encode(), ctypes.byref(actions),
                              ctypes.byref(attributes), array(words), array(settings))
        if error:
            raise OSError(error, "could not start Signal")
        return pid.value

    def ask(self, method: str, session: str | None = None, seconds: float = 30, **parameters) -> dict:
        self.number += 1
        message = {"id": self.number, "method": method, "params": parameters}
        if session:
            message["sessionId"] = session
        os.write(self.out, json.dumps(message).encode() + b"\0")
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            while b"\0" in self.text:
                line, self.text = self.text.split(b"\0", 1)
                answer = json.loads(line)
                if answer.get("method") == "Runtime.executionContextCreated":
                    self.events.append(answer["params"]["context"])
                if answer.get("id") == self.number:
                    if "error" in answer:
                        raise RuntimeError(answer["error"].get("message", "refused"))
                    return answer["result"]
            if select.select([self.into], [], [], 0.2)[0]:
                more = os.read(self.into, 1 << 16)
                if not more:
                    raise RuntimeError("Signal has quit")
                self.text += more
        raise RuntimeError("Signal did not answer")

    def open_page(self, seconds: float = 40) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            time.sleep(1)
            pages = [t for t in self.ask("Target.getTargets")["targetInfos"]
                     if t["type"] == "page" and "background.html" in t["url"]]
            if not pages:
                continue
            self.session = self.ask("Target.attachToTarget", targetId=pages[0]["targetId"], flatten=True)["sessionId"]
            self.ask("Runtime.enable", self.session)
            areas = [area["id"] for area in self.events if area["name"] == AREA]
            while areas and time.monotonic() < end:
                self.area = areas[-1]
                if self.run("typeof window.reduxStore?.getState === 'function' && window.ConversationController.getAll().length > 0"):
                    return
                time.sleep(1)
        raise RuntimeError("Signal's functions were not found: this version may have changed")

    def run(self, code: str):
        result = self.ask("Runtime.evaluate", self.session, expression=code, contextId=self.area,
                          returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in result:
            raise RuntimeError("Signal reported an error")  # Its text could quote a message.
        return result["result"].get("value")


def translation_server() -> str:
    """The one the running translator uses: a second copy would need another 19 GB."""
    found = subprocess.run(["ps", "-axo", "command"], capture_output=True, text=True).stdout
    ports = re.findall(r"^\S*llama-server .*--port (\d+) .*--no-slots", found, re.MULTILINE)
    if len(ports) != 1:
        raise RuntimeError("start Signal Translator first: chat uses its translation model")
    return f"http://127.0.0.1:{ports[0]}"


def handle(message: dict, translate, reply, limit: Limit) -> str:
    """Returns what to log: never the text."""
    target = wanted(message["body"])
    if target is None:
        return "left alone"
    start = time.monotonic()
    text = translate(message["body"], target)[0]
    if not text or not limit.allows():
        return "WARNING: no translation" if not text else "WARNING: too many replies in a minute, so not sent"
    return f"into {target}, {time.monotonic() - start:.1f} s: {reply(message['id'], text)}"


def chat(args) -> bool:
    """Prototype: translate the messages of one chat, and reply there."""
    translate = engines.Translator("hy-mt3", translation_server(), glossary.Glossary().find)
    if in_call():
        raise RuntimeError("a call is in progress")
    for number in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, signal.default_int_handler)
    if not quit_signal():
        raise RuntimeError("Signal did not quit")
    try:
        channel = Channel()
        channel.open_page()
        result = channel.run(f"({Path(__file__).with_name('chat.js').read_text()})({json.dumps(args.name)})")
        if result != "OK":
            print(result)
            return False
        print("Ready. Translating one chat until you press Ctrl-C.", flush=True)
        limit, waiting = Limit(), deque()
        reply = lambda id, text: channel.run(f"signalTranslator.reply({json.dumps(id)}, {json.dumps(text)})")
        while True:
            seen = channel.run("signalTranslator.look()")
            waiting.extend(seen["messages"])
            if waiting and not seen["call"]:
                try:
                    print("Message " + handle(waiting.popleft(), translate, reply, limit), flush=True)
                except OSError as error:
                    print(f"WARNING: a message was not translated: {type(error).__name__}", flush=True)
            else:
                time.sleep(0.5)
    except KeyboardInterrupt:
        print("Stopping.")
        return True
    finally:
        quit_signal()
        subprocess.run(["open", "-g", "-b", "org.whispersystems.signal-desktop", "--args", OPTION])
        print("Signal runs as usual again.", flush=True)


def add_command(commands) -> None:
    parser = commands.add_parser("chat", help=chat.__doc__)
    parser.add_argument("name", help="the chat's name, exactly as Signal shows it")
    parser.set_defaults(run=chat)
