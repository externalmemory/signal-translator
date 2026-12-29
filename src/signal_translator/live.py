"""Translates a call as it happens.

Listener thread: call audio -> pause detection -> queue of utterances.
Worker thread: speech-to-text -> translation -> speech -> player.
Each thread loads its own models, because MLX work belongs to the thread that made it.
"""

import argparse
import os
import queue
import signal
import socket
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import analysis, answer, audio, calm, captions, chat, echo, engines, glossary, keeper, scoring
from . import panel as menu

FRAME = 512  # Samples at 16 kHz: 32 ms, the size the pause detector needs.
FRAME_SECONDS = FRAME / engines.STT_RATE
LEAD_IN = 0.3  # Seconds kept from before the first word is noticed.
RATIO = audio.RATE // engines.STT_RATE
MODEL_FILE = "~/.lmstudio/models/tencent/Hy-MT3-30B-A3B-GGUF/Hy-MT3-30B-A3B-Q4_K_M.gguf"
# Everything stays possible except network connections that leave this Mac.
OFFLINE_PROFILE = """(version 1)(allow default)(deny network-outbound)
(allow network-outbound (remote ip "localhost:*"))(allow network-outbound (remote unix-socket))"""
OFFLINE_MARK = "SIGNAL_TRANSLATOR_OFFLINE"
ANSWER_FOLDER = "SIGNAL_TRANSLATOR_ANSWER"
# When to ask for a sentence again. Measured on 40 clips with noise, other voices, gaps and muffling:
# this never asked about noise, or about a sentence that was mostly understood.
SORRY = (("Повторите, пожалуйста.", "ru"), ("Please repeat.", "en"))
SORRY_SPEECH = 1.0  # Seconds of speech, at least. A cough or a knock is shorter.
SORRY_VOICE = 0.75  # How sure the pause detector must be that it was speech.
SORRY_WORDS = 0.7  # The recogniser is less sure of its words than this.
SORRY_AGAIN = 15.0  # Seconds before it may ask once more.
STUCK = 60  # Seconds one utterance may take before the translator counts as hung.


@dataclass
class Utterance:
    audio: np.ndarray
    ended: float  # When the speaker stopped, on the monotonic clock.
    started: float | None = field(default=None)  # When its translation began to play.
    direction: str = ""
    began: float = 0.0  # When the speaker's first word sounded.
    round: int = 0  # Muting starts a new round, and drops everything from the one before.
    sound: list[np.ndarray] = field(default_factory=list)  # The translation, as it was played.
    text: str | None = None  # What the recogniser makes of `sound`.
    played: int = 0  # Samples of the translation played so far.
    timing: captions.Timing | None = None  # When each word of the translation sounds.
    voiced: float = 0.0  # Seconds in which someone spoke.
    voice: float = 0.0  # How sure the pause detector was of that.


class Segmenter:
    """Cuts a stream of 32 ms frames into utterances, at pauses."""

    def __init__(self, pause: float = 0.7, longest: float = 25.0):
        self.pause_frames = round(pause / FRAME_SECONDS)
        self.longest_frames = round(longest / FRAME_SECONDS)
        self.lead_in = deque(maxlen=round(LEAD_IN / FRAME_SECONDS))
        self.frames: list[np.ndarray] = []
        self.voiced = self.quiet = 0
        self.chances = 0.0  # The sum over the voiced frames.

    @property
    def voice(self) -> float:
        """How likely the voiced part was speech, on average."""
        return self.chances / max(1, self.voiced)

    def feed(self, frame: np.ndarray, probability: float) -> np.ndarray | None:
        """Returns an utterance when one is complete."""
        if not self.frames:
            self.lead_in.append(frame)
            if probability < 0.5:
                return None
            self.frames, self.voiced, self.quiet = list(self.lead_in), 1, 0
            self.chances = probability
            self.lead_in.clear()
            return None
        self.frames.append(frame)
        if probability >= 0.35:
            self.voiced, self.quiet = self.voiced + 1, 0
            self.chances += probability
        else:
            self.quiet += 1
        if self.quiet < self.pause_frames and len(self.frames) < self.longest_frames:
            return None
        frames, voiced = self.frames, self.voiced
        self.frames = []
        # Under 0.2 s is a click or a breath, not a word.
        return np.concatenate(frames) if voiced * FRAME_SECONDS >= 0.2 else None


class Meter:
    """Says what is arriving from the call, so that silence can be told from a missed sentence."""

    def __init__(self, every: float = 10.0):
        self.size = round(every / FRAME_SECONDS)
        self.peaks: list[float] = []
        self.voiced = 0
        self.connected = False

    def feed(self, frame: np.ndarray, probability: float) -> str | None:
        self.peaks.append(float(np.abs(frame).max()))
        self.voiced += probability >= 0.5
        if len(self.peaks) < self.size:
            return None
        peak, voiced = analysis.dbfs(max(self.peaks)), self.voiced * FRAME_SECONDS
        self.peaks, self.voiced = [], 0
        was, self.connected = self.connected, peak > analysis.SILENCE_DBFS
        if self.connected:
            return f"Call sound: peak {peak:.0f} dBFS, {voiced:.1f} s of speech in the last 10 s"
        return "Call sound: silent" if was else None


class Resampler:
    """Changes the rate by a whole number, without clicks where blocks join."""

    def __init__(self, up: int = 1, down: int = 1):
        from scipy.signal import firwin

        self.up, self.down = up, down
        self.taps = firwin(48 * max(up, down) + 1, 0.92 / max(up, down)) * up
        self.state = np.zeros(len(self.taps) - 1)

    def __call__(self, block: np.ndarray) -> np.ndarray:
        from scipy.signal import lfilter

        if not len(block):  # The voice model can end with an empty piece.
            return np.zeros(0, np.float32)
        spaced = np.zeros(len(block) * self.up)
        spaced[:: self.up] = block
        smooth, self.state = lfilter(self.taps, 1.0, spaced, zi=self.state)
        return smooth[:: self.down].astype(np.float32)


def loudness(samples: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(samples)))) if len(samples) else 0.0


class Player:
    """Feeds Signal's microphone. Plays silence between translations, so it never restarts."""

    def __init__(self):
        self.pieces: deque[tuple[np.ndarray, Utterance]] = deque()
        self.gaps = 0
        self.round = 0  # Only utterances of this round are played.
        self.current: Utterance | None = None  # The last one played.
        self.level = 0.0  # How loud it is playing.

    def add(self, samples: np.ndarray, utterance: Utterance) -> None:
        self.pieces.append((samples, utterance))
        utterance.sound.append(samples)

    def fill(self, out, frames, _time, status) -> None:
        self.gaps += bool(status)
        out[:] = 0
        done = 0
        while done < frames and self.pieces:
            samples, utterance = self.pieces[0]
            if utterance.round != self.round:
                self.pieces.popleft()
                continue
            if utterance.started is None:
                utterance.started = time.monotonic()
            self.current = utterance
            take = min(frames - done, len(samples))
            utterance.played += take
            out[done : done + take] = samples[:take, None]
            done += take
            if take == len(samples):
                self.pieces.popleft()
            else:
                self.pieces[0] = (samples[take:], utterance)
        self.level = loudness(out[:, 0])


class Live:
    def __init__(self, args, server: engines.TranslationServer, panel: menu.Panel | None = None):
        self.args, self.server, self.panel = args, server, panel
        self.raw: queue.Queue[tuple[np.ndarray, float]] = queue.Queue()
        self.utterances: queue.Queue[Utterance] = queue.Queue()
        self.player = Player()
        self.spoken: deque[Utterance] = deque()
        self.stop = threading.Event()
        self.ready = [threading.Event(), threading.Event()]
        self.failure: Exception | None = None
        self.last_audio = 0.0
        self.recent: deque[Utterance] = deque(maxlen=8)  # Translations that could still echo.
        self.muted = False
        self.busy_since: float | None = None
        self.last_delay = ""
        self.sound_status = ""
        self.state = keeper.State(Path(os.environ[keeper.FOLDER])) if keeper.FOLDER in os.environ else None
        self.input_gaps = 0
        self.captions: captions.Captions | None = None
        self.chat: chat.Chat | None = None
        self.level = 0.0  # How loud the call is.
        self.thinking: Utterance | None = None  # Being translated, or its speech is being made.
        self.sorry: list[np.ndarray] = []  # The spoken request to repeat.
        self.asked = float("-inf")  # When it last asked.

    def heard(self, data, _frames, _time, status) -> None:
        self.input_gaps += bool(status)
        self.last_audio = time.monotonic()
        self.raw.put((data.mean(axis=1), self.last_audio))

    def guard(self, work) -> None:
        try:
            work()
        except Exception as error:  # Any failure must stop the program, not one thread.
            self.failure = error
            self.stop.set()

    def listen(self) -> None:
        probability, segmenter = engines.load_vad(), Segmenter(self.args.pause)
        down, meter = Resampler(down=RATIO), Meter()
        probability(np.zeros(FRAME, np.float32))
        self.ready[0].set()
        while not self.stop.is_set():
            try:
                block, when = self.raw.get(timeout=0.2)
            except queue.Empty:
                continue
            frame = down(block)
            chance = probability(frame)
            self.level = loudness(frame)
            if status := meter.feed(frame, chance):
                print(status)
                self.sound_status = status
            if self.muted:
                segmenter.frames = []
                continue
            samples = segmenter.feed(frame, chance)
            if samples is not None:
                self.utterances.put(Utterance(
                    samples, when - segmenter.quiet * FRAME_SECONDS, round=self.player.round,
                    began=when - len(samples) / engines.STT_RATE + LEAD_IN,
                    voiced=segmenter.voiced * FRAME_SECONDS, voice=segmenter.voice,
                ))
                if self.utterances.qsize() > 1:
                    print(f"{self.utterances.qsize()} utterances are waiting")

    def work(self) -> None:
        transcribe = engines.load_stt("gigaam")
        speak = calm.calm(engines.load_tts("qwen-tts"), self.args.expression, self.args.speed)
        self.server.wait()
        translator = engines.Translator("hy-mt3", self.server.url, glossary.Glossary().find)
        # The first run of each model is slow, so do it before the call needs it.
        transcribe(np.random.default_rng(0).normal(0, 0.01, 32_000).astype(np.float32))
        for lang, text in (("en", "Good morning."), ("ru", "Доброе утро.")):
            translator.for_speech(text, "ru" if lang == "en" else "en")
            list(speak(text, lang, self.args.voice))
        for text, lang in SORRY:
            up = None
            for piece, rate in speak(text, lang, self.args.voice):
                up = up or Resampler(up=audio.RATE // rate)
                self.sorry.append(up(piece))
        if self.args.chat:
            messages = engines.Translator("hy-mt3", self.server.url, glossary.Glossary().find)
            self.chat = chat.Chat(messages)
            threading.Thread(target=self.chat.run, args=(self.stop,), daemon=True).start()
        self.ready[1].set()
        failures = 0
        while not self.stop.is_set():
            try:
                utterance = self.utterances.get(timeout=0.2)
            except queue.Empty:
                continue
            if utterance.round != self.player.round:
                continue
            try:
                self.busy_since = time.monotonic()
                self.interpret(utterance, transcribe, translator, speak)
                failures = 0
            except Exception as error:  # Losing one sentence is better than losing the call.
                failures += 1
                self.server.check()
                print(f"NOT TRANSLATED: {type(error).__name__}.")
                if failures == 3:
                    raise
                self.ask_again(utterance)
            finally:
                self.busy_since = self.thinking = None

    def interpret(self, utterance: Utterance, transcribe, translator, speak) -> None:
        text, sure = transcribe.sure(utterance.audio)
        seconds = len(utterance.audio) / engines.STT_RATE
        if not scoring.normalise(text):
            text, sure = "", 0.0
        if self.unclear(utterance, sure):
            about = f"{utterance.voiced:.1f} s of speech, {utterance.voice:.0%} voice, {sure:.0%} sure of the words"
            if self.ask_again(utterance):
                print(f"Asked them to repeat: {about}")
                return
            print(f"Unclear: {about}")
        if not text:
            print(f"No words recognised in {seconds:.1f} s of sound")
            return
        text, echoed = self.without_echo(text, utterance, transcribe)
        if echoed:
            print(f"Ignored an echo of the translation in {seconds:.1f} s of sound"
                  + (", and translated the rest" if text else ""))
        if not text:
            return
        self.thinking = utterance
        source = scoring.language(text)
        target = "ru" if source == "en" else "en"
        translation = translator.for_speech(text, target)
        utterance.direction = f"{source} to {target}, {seconds:.1f} s of speech"
        if self.args.show_text:
            print(f"  {source}: {text}\n  {target}: {translation}")
        # Hold back the first piece until the second is ready, so that playback cannot run dry.
        if self.captions:
            utterance.timing = captions.Timing(translation)
        held, up = [], None
        for piece, rate in speak(translation, target, self.args.voice):
            up = up or Resampler(up=audio.RATE // rate)
            held.append(up(piece))
            if len(held) >= 2 or utterance.started is not None:
                while held:
                    self.player.add(held.pop(0), utterance)
                if self.captions:
                    self.captions.follow(utterance, transcribe.timed, done=False)
        for samples in held:
            self.player.add(samples, utterance)
        if self.captions:
            self.captions.follow(utterance, transcribe.timed, done=True)
        self.spoken.append(utterance)
        self.recent.append(utterance)

    def unclear(self, utterance: Utterance, sure: float) -> bool:
        """Whether someone did speak, but the words could not be made out."""
        return (
            utterance.voiced >= SORRY_SPEECH and utterance.voice >= SORRY_VOICE and sure < SORRY_WORDS
        )

    def ask_again(self, utterance: Utterance) -> bool:
        """Asks for the sentence again, in both languages. Returns False if this is no time to ask."""
        now = time.monotonic()
        over_it = any(  # Its own voice, coming back from a speakerphone, makes speech unclear too.
            played.started is not None
            and utterance.began < played.started + sum(map(len, played.sound)) / audio.RATE + 1
            and utterance.ended > played.started
            for played in list(self.recent)
        )
        if not self.sorry or over_it or now - self.asked < SORRY_AGAIN or self.utterances.qsize():
            return False
        self.asked = now
        request = Utterance(utterance.audio, utterance.ended, round=utterance.round)
        for samples in self.sorry:
            self.player.add(samples, request)
        self.recent.append(request)
        return True

    def look(self) -> tuple[str, float, int]:
        """For the video: what it is doing, how loud the call is, and how many sentences wait."""
        if self.muted:
            return "muted", 0.0, 0
        coming = {id(utterance): utterance for _, utterance in list(self.player.pieces)}
        playing = bool(coming)
        if self.thinking:
            coming[id(self.thinking)] = self.thinking
        waiting = sum(utterance.started is None for utterance in coming.values())
        if waiting == len(coming):
            waiting = max(0, waiting - 1)  # The spinner stands for the first one, or it is about to sound.
        mood = "thinking" if self.thinking and not playing else "listening"
        return mood, max(self.level, self.player.level), waiting + self.utterances.qsize()

    def without_echo(self, text: str, utterance: Utterance, transcribe) -> tuple[str, bool]:
        """Takes out the translator's own speech, if a speakerphone sent it back."""
        echoed = False
        for played in list(self.recent):
            if played.started is None or not played.sound or not text:
                continue
            length = sum(map(len, played.sound)) / audio.RATE
            if utterance.began > played.started + length + 3:
                self.recent.remove(played)
                continue
            if utterance.ended < played.started:
                continue
            if played.text is None:
                # Compare with what the recogniser hears, so that it writes numbers the same way.
                played.text = transcribe(Resampler(down=RATIO)(np.concatenate(played.sound)))
            rest = echo.remove(
                echo.Speech(text, utterance.began, utterance.ended - utterance.began),
                echo.Speech(played.text, played.started, length),
            )
            if rest is not None:
                text, echoed = rest, True
        return text, echoed

    def mute(self, on: bool) -> None:
        """Muted, it neither speaks nor translates, and forgets what was waiting."""
        self.muted = on
        self.player.round += 1
        if self.state:
            self.state.set_muted(on)
        print("Muted: nothing is translated." if on else "Unmuted.")

    def status(self) -> tuple[str, ...]:
        """For the menu bar: a symbol, a title and details. Never what anyone said."""
        waiting = self.utterances.qsize()
        details = [text for text in (self.last_delay, self.sound_status) if text]
        if self.captions:
            details.append(f"Captions: {'off' if not self.captions.on else 'not working' if self.captions.failed else 'on'}")
        if self.chat:
            details.append(f"Chat: {self.chat.status}")
        if waiting:
            details.append(f"{waiting} waiting")
        if self.muted:
            return ("mic.slash.fill", "Muted", *details)
        if self.player.pieces:
            return ("speaker.wave.2.fill", "Speaking", *details)
        if self.busy_since:
            return ("ellipsis.bubble", "Translating", *details)
        return ("ear", "Listening", *details)

    def report(self) -> None:
        while self.spoken and (
            self.spoken[0].started is not None or self.spoken[0].round != self.player.round
        ):
            done = self.spoken.popleft()
            if done.started is not None:
                delay = f"spoken {done.started - done.ended:.1f} s after it ended"
                print(f"{done.direction}: {delay}")
                self.last_delay = f"Last translation {delay}"

    def run(self) -> bool:
        threads = [
            threading.Thread(target=self.guard, args=(work,), daemon=True)
            for work in (self.listen, self.work)
        ]
        for thread in threads:
            thread.start()
        while not all(event.is_set() for event in self.ready) and not self.stop.is_set():
            time.sleep(0.1)
        if not self.stop.is_set():
            self.call()
        self.stop.set()
        for thread in threads:
            thread.join(10)
        if self.failure:
            raise RuntimeError(f"the translator stopped: {self.failure}") from self.failure
        return True

    def check(self) -> None:
        if time.monotonic() - self.last_audio > 3:
            raise audio.AudioError("the call audio device stopped sending sound")
        if self.server:
            self.server.check()
        busy = self.busy_since
        if busy and time.monotonic() - busy > STUCK:
            raise RuntimeError(f"one sentence took over {STUCK} s")

    def call(self) -> None:
        source = audio.sd.InputStream(
            device=audio.find_device(audio.CALL_AUDIO), samplerate=audio.RATE, channels=2,
            blocksize=FRAME * RATIO, callback=self.heard,
        )
        sink = audio.sd.OutputStream(
            device=audio.find_device(audio.TRANSLATOR_MIC), samplerate=audio.RATE, channels=2,
            callback=self.player.fill,
        )
        with sink, source:  # The recorder opens last, or it can stop when playback starts.
            self.last_audio = time.monotonic()
            helper = answer.Helper(Path(os.environ[ANSWER_FOLDER])) if self.args.answer else None
            if helper:
                helper.lines()  # Already shown.
                helper.allow()
            if self.state:
                self.state.ready.touch()
                if self.state.muted.exists():
                    self.mute(True)
            bell = answer.Bell() if helper else None
            told = False
            print("Ready. Translating until you press Ctrl-C.", flush=True)
            try:
                while not self.stop.is_set():
                    time.sleep(0.1)
                    self.report()
                    if helper:
                        lines = helper.lines()
                        for line in lines + bell.look("Answered a call." in lines):
                            print(line, flush=True)
                    for choice in self.panel.chosen() if self.panel else ():
                        if choice == "mute":
                            self.mute(not self.muted)
                        elif choice == "stop":
                            raise KeyboardInterrupt
                        elif choice == "captions" and self.captions:
                            self.captions.switch()
                            print("Captions on." if self.captions.on else "Captions off.")
                        elif choice == "chat" and self.chat:
                            self.chat.switch()
                            print("Chat on." if self.chat.on else "Chat off.")
                        elif choice != "ready":
                            print(f"Menu bar item: {choice}")
                    if self.captions:
                        if self.captions.failed and not told:
                            told = True
                            print(f"WARNING: no captions: {self.captions.failed}. The voice carries on.")
                        if helper:
                            helper.want_camera(self.captions.showing)
                    if self.panel:
                        self.panel.show(*self.status())
                    self.check()
            except KeyboardInterrupt:
                print("\nStopping.")
            finally:
                if helper:
                    helper.close()  # The helper itself ends when this process does.
        print(f"{self.input_gaps} recording and {self.player.gaps} playback glitches")


def go_offline() -> None:
    """Restarts this program with outside connections blocked, then proves that they are."""
    if os.environ.get(OFFLINE_MARK) != "1":
        os.environ |= {OFFLINE_MARK: "1", "HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1"}
        os.execv(
            "/usr/bin/sandbox-exec",
            ["sandbox-exec", "-p", OFFLINE_PROFILE, sys.executable, *sys.argv],
        )
    try:
        socket.create_connection(("1.1.1.1", 443), timeout=3).close()
    except PermissionError:
        print("Internet access is blocked for the translator.")
        return
    except OSError:
        pass
    raise RuntimeError("could not confirm that internet access is blocked")


def live(args) -> bool:
    """Translate a call as it happens."""
    if keeper.FOLDER not in os.environ:
        return keeper.run()  # This function then runs in a second process.
    if os.environ.get(OFFLINE_MARK) != "1":
        # Going offline keeps the process id, so the helper still knows when this program ends.
        if args.answer:
            os.environ[ANSWER_FOLDER] = str(answer.start(os.getpid()).folder)
        try:
            menu.build()
        except (OSError, subprocess.SubprocessError):
            pass  # Reported below.
        if args.captions:
            try:
                captions.build()
            except (OSError, subprocess.SubprocessError):
                pass  # Reported below.
        sys.stdout.flush()
    go_offline()
    threading.Thread(target=end_with_parent, args=(os.getppid(),), daemon=True).start()
    # Closing the terminal must also stop the translation server, which holds 19 GB.
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, signal.default_int_handler)
    print("Loading the models...", flush=True)
    panel = server = words = None
    code = 0
    try:
        panel = menu.open_panel()
        server = engines.TranslationServer(Path(args.model_file).expanduser())
        keeper.State(Path(os.environ[keeper.FOLDER])).server.write_text(str(server.pid))
        translator = Live(args, server, panel)
        if args.captions:
            try:
                words = translator.captions = captions.Captions(
                    captions.build(), translator.player, translator.look
                )
            except (OSError, subprocess.SubprocessError) as error:
                print(f"No captions: {type(error).__name__}")
        translator.run()
    except KeyboardInterrupt:
        pass
    except Exception as error:
        print(f"FAIL  {error}")
        code = 1
    finally:
        if server:
            server.close()
        if panel:
            panel.close()
        if words:
            words.close()
    if code:
        # A hung model would keep a normal exit waiting.
        sys.stdout.flush()
        os._exit(code)
    return True


def end_with_parent(parent: int) -> None:
    """Stops this process if the one that watches over it was killed."""
    while os.getppid() == parent:
        time.sleep(1)
    os.kill(os.getpid(), signal.SIGINT)


def add_command(commands) -> None:
    parser = commands.add_parser("live", help=live.__doc__)
    parser.set_defaults(run=live)
    parser.add_argument("--pause", type=float, default=0.7, help="seconds of silence to wait for")
    parser.add_argument(
        "--voice", default="aiden", choices=sorted(calm.PITCH), help="used for both languages"
    )
    parser.add_argument(
        "--expression", type=calm.share, default=0.5,
        help="share of the voice's rise and fall to keep, from 0 to 1 (0.5 is calm, 0.3 is flat)",
    )
    parser.add_argument(
        "--speed", type=calm.pace, default=1.25, help="how fast it speaks, from 0.8 to 1.6 (1 is the voice's own pace)"
    )
    parser.add_argument(
        "--answer", action="store_true", help="answer every call that Signal lets ring"
    )
    parser.add_argument(
        "--captions", action=argparse.BooleanOptionalAction, default=True,
        help="show the translation in Signal's video, if OBS is installed (default: on)",
    )
    parser.add_argument(
        "--chat", action=argparse.BooleanOptionalAction, default=True,
        help="translate messages in accepted chats, if Signal was started by `signal` (default: on)",
    )
    parser.add_argument("--model-file", default=MODEL_FILE)
    parser.add_argument(
        "--show-text", action="store_true", help="show the conversation on screen; nothing is saved"
    )
