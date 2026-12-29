"""Starts Signal, and holds the channel through which the translator reads and answers chat messages.

The channel controls the whole account, so no port is opened for it: only this program has it, and it offers
two things to other programs of this user, through a socket: new messages, and replies to them. Signal quits when the channel
closes. So this is a program of its own, which does not stop when the translator does.
"""

import ctypes
import fcntl
import json
import os
import re
import select
import signal
import socket
import subprocess
import time
from pathlib import Path

from .answer import HOME
from .keeper import only_one

PROGRAM = "/Applications/Signal.app/Contents/MacOS/Signal"
OPTION = "--disable-backgrounding-occluded-windows"  # Lets the answering helper use a covered window.
AREA = "Electron Isolated Context"  # Where Signal keeps its own functions.
SCRIPT = Path(__file__).with_name("host.js")
SOCKET = HOME / "chat.socket"
LOADING = 90  # Seconds that Signal may take to load before a warning.


class SignalQuit(RuntimeError):
    pass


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
        self.text, self.number, self.areas = b"", 0, []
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
        c.posix_spawnattr_setflags(ctypes.byref(attributes), ctypes.c_short(0x0400))  # A session of its own.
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
        try:
            os.write(self.out, json.dumps(message).encode() + b"\0")
        except BrokenPipeError:
            raise SignalQuit from None
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            while b"\0" in self.text:
                line, self.text = self.text.split(b"\0", 1)
                answer = json.loads(line)
                if answer.get("method") == "Runtime.executionContextCreated":
                    self.areas.append(answer["params"]["context"])
                if answer.get("id") == self.number:
                    if "error" in answer:
                        raise RuntimeError(answer["error"].get("message", "refused"))
                    return answer["result"]
            if select.select([self.into], [], [], 0.2)[0]:
                more = os.read(self.into, 1 << 16)
                if not more:
                    raise SignalQuit
                self.text += more
        raise RuntimeError("Signal did not answer")

    def drain(self) -> None:
        """Reads what nobody asked for. A full pipe would make Signal wait."""
        while select.select([self.into], [], [], 0)[0]:
            if not os.read(self.into, 1 << 16):
                raise SignalQuit
        self.text = b""

    def install(self) -> None:
        """Finds Signal's functions and puts ours beside them."""
        pages = [t for t in self.ask("Target.getTargets")["targetInfos"]
                 if t["type"] == "page" and "background.html" in t["url"]]
        if not pages:
            raise RuntimeError("Signal's page is not open yet")
        self.session = self.ask("Target.attachToTarget", targetId=pages[0]["targetId"], flatten=True)["sessionId"]
        self.areas = []
        self.ask("Runtime.enable", self.session)  # Lists the areas, but also sends all that Signal logs.
        self.ask("Runtime.disable", self.session)
        areas = [area["id"] for area in self.areas if area["name"] == AREA]
        if not areas:
            raise RuntimeError("Signal's functions are not where they were")
        self.area = areas[-1]
        if not self.run("typeof window.reduxStore?.getState === 'function' && window.ConversationController.getAll().length > 0"):
            raise RuntimeError("Signal has not loaded its chats")
        result = self.run(f"({SCRIPT.read_text()})()")
        if result != "OK":
            raise RuntimeError(str(result))

    def run(self, code: str):
        result = self.ask("Runtime.evaluate", self.session, expression=code, contextId=self.area,
                          returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in result:
            raise RuntimeError("Signal reported an error")  # Its text could quote a message.
        return result["result"].get("value")


    def close(self) -> None:
        os.close(self.out)
        os.close(self.into)


def say(text: str) -> None:
    print(time.strftime("%Y-%m-%d %H:%M:%S ") + text, flush=True)


def answer_request(channel, line: bytes) -> dict:
    """The only two things that other programs can ask for."""
    request = json.loads(line)
    if request.get("do") == "look":
        return channel.run("signalTranslator.look()")
    if request.get("do") == "reply":
        id, text = str(request["id"]), str(request["text"])
        return {"result": channel.run(f"signalTranslator.reply({json.dumps(id)}, {json.dumps(text)})")}
    return {"error": "unknown request"}


def listen(path: Path) -> socket.socket:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    before = os.umask(0o177)  # For this user only.
    try:
        server.bind(str(path))
    finally:
        os.umask(before)
    server.listen(4)
    return server


def serve(channel, server: socket.socket, clock=time.monotonic) -> None:
    """Works until Signal quits. Without its functions, Signal still runs, and so do calls."""
    ready, told, began, tried = False, False, clock(), float("-inf")
    while True:
        if not ready and clock() - tried > (2 if not told else 60):
            tried = clock()
            try:
                channel.install()
                ready, told = True, False
                say("Chat is ready.")
            except SignalQuit:
                raise
            except RuntimeError as error:
                if not told and clock() - began > LOADING:
                    told = True
                    say(f"WARNING: chat messages are not translated: {error}. Calls are not affected.")
        channel.drain()
        if not select.select([server, channel.into], [], [], 1)[0]:
            continue
        if not select.select([server], [], [], 0)[0]:
            continue
        connection, _ = server.accept()
        with connection:
            connection.settimeout(2)
            try:
                line = connection.makefile("rb").readline()
                answer = answer_request(channel, line) if ready else {"error": "Signal is not ready"}
                connection.sendall(json.dumps(answer).encode() + b"\n")
            except SignalQuit:
                raise
            except (OSError, ValueError, KeyError):
                pass  # The other program's mistake.
            except RuntimeError:  # Signal's page may have been loaded again.
                ready, began, tried = False, clock(), float("-inf")
                say("Signal's page changed. Looking for its functions again.")


def host(_args) -> bool:
    """Start Signal so that chat messages can be translated, and keep it that way."""
    lock = only_one(HOME / "signal.lock")
    for number in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, signal.default_int_handler)
    server = listen(SOCKET)
    short = 0
    try:
        while True:
            if running():
                while in_call():
                    time.sleep(5)
                say("Restarting Signal, to open the channel.")
                if not quit_signal():
                    raise RuntimeError("Signal did not quit")
            channel, began = Channel(), time.monotonic()
            say("Signal has started.")
            try:
                serve(channel, server)
            except SignalQuit:
                say("Signal has quit.")
            channel.close()
            short = short + 1 if time.monotonic() - began < 20 else 0
            if short == 3:  # It may refuse the channel. Calls matter more.
                say("WARNING: Signal does not run with the channel. Starting it without: no chat translation.")
                subprocess.run(["open", "-g", "-b", "org.whispersystems.signal-desktop", "--args", OPTION])
                return True
            if not short:
                # Someone quit it, or it is being updated. When it opens again, it has no channel.
                while not running():
                    time.sleep(2)
                time.sleep(10)
    except KeyboardInterrupt:
        say("Stopping. Signal quits too.")
        return True
    finally:
        SOCKET.unlink(missing_ok=True)
        server.close()
        lock.close()


def add_command(commands) -> None:
    parser = commands.add_parser("signal", help=host.__doc__)
    parser.set_defaults(run=host)
