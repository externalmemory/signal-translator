"""The models under test. Needs `uv sync --group benchmark`; models are fetched only by `download`."""

import json
import re
import socket
import subprocess
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

import numpy as np

# name: (Hugging Face repository, pinned version)
STT = {
    "gigaam": ("aystream/GigaAM-v4-e2e-rnnt-mlx", "d9bf6960e5987a19fc4d4b60544b61c509f4b6e4"),
    "parakeet": ("mlx-community/parakeet-tdt-0.6b-v3", "ed2b7e8c15f9aaa0b5772e2efb986255eaef7e15"),
    "qwen-asr": ("mlx-community/Qwen3-ASR-1.7B-8bit", "a8379a2e2f9e313c9292cdf1af4055ab56d50d55"),
}
TTS = {"qwen-tts": ("mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit", "41d3337e8b7f2843a75841595fc14e4b9a7a4b96")}
VAD = ("mlx-community/silero-vad-v6", "2ebf4a5e10726a2e78ddd4d70eedfb6f1c33eb06")
GIGAAM_FRAME = 0.04  # Seconds.
STT_RATE = 16_000
LANGUAGES = {"en": "English", "ru": "Russian"}

# Never send text through a system proxy.
_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))


PATTERNS = ["*.safetensors", "*.json", "*.model", "*.txt", "*.md", "*.jinja"]


def download() -> None:
    from huggingface_hub import snapshot_download

    for repo, revision in [*(STT | TTS).values(), VAD]:
        print(f"{repo} at {revision[:8]}")
        snapshot_download(repo, revision=revision, allow_patterns=PATTERNS)


def _local(repo: str, revision: str) -> str:
    from huggingface_hub import snapshot_download

    return snapshot_download(repo, revision=revision, allow_patterns=PATTERNS, local_files_only=True)


def load_stt(name: str):
    """Returns a function from 16 kHz mono audio to text."""
    import mlx.core as mx

    path = _local(*STT[name])
    if name == "gigaam":
        import gigaam_mlx

        model, tokenizer = gigaam_mlx.load_model("rnnt", repo_id=path)

        def decode(samples: np.ndarray):
            mel = mx.array(gigaam_mlx.compute_mel(samples)[None])
            encoded, length = model.encode(mel)
            return model.decode_with_timestamps(encoded, int(length))

        def transcribe(samples: np.ndarray) -> str:
            return tokenizer.decode(list(decode(samples)[0])).strip()

        def sure(samples: np.ndarray) -> tuple[str, float]:
            """The text, and how sure the model was of it on average, from 0 to 1."""
            mel = mx.array(gigaam_mlx.compute_mel(samples)[None])
            encoded, length = model.encode(mel)
            tokens, frames = model.decode_with_timestamps(encoded, int(length))
            if not tokens:
                return "", 0.0
            # The decoder keeps no probabilities, so take the same steps again and look at them.
            joint = model.joint
            sound = joint.enc_proj(encoded[0].T.astype(joint.enc_proj.weight.dtype))
            state = last = None
            chances = []
            for token, frame in zip(tokens, frames):
                step, state = model.decoder.predict(None if last is None else mx.array([[last]]), state)
                logits = joint.out(mx.maximum(sound[frame] + joint.pred_proj(step)[0, 0], 0)).astype(mx.float32)
                chances.append(mx.softmax(logits)[token])
                last = token
            return tokenizer.decode(list(tokens)).strip(), float(mx.mean(mx.stack(chances)).item())

        def timed(samples: np.ndarray) -> list[tuple[str, float]]:
            """Each word, and the second at which it starts."""
            tokens, frames = decode(samples)
            words, before = [], ""
            for i, frame in enumerate(frames):
                text = tokenizer.decode(list(tokens[: i + 1]))
                new, before = text[len(before) :], text
                if not words or new.startswith(" "):
                    words.append([new.strip(), float(frame) * GIGAAM_FRAME])
                else:
                    words[-1][0] += new
            return [(word, start) for word, start in words]

        transcribe.timed = timed
        transcribe.sure = sure
        return transcribe

    from mlx_audio.stt import load

    model = load(Path(path))  # A Path, as mlx-audio finds the model type in its folder name.
    return lambda samples: model.generate(mx.array(samples)).text.strip()


def load_tts(name: str):
    """Returns a function from (text, language, voice) to a stream of (audio, rate) pieces."""
    import mlx.core as mx
    from mlx_audio.tts import load

    model = load(_local(*TTS[name]))

    def speak(text: str, lang: str, voice: str):
        mx.random.seed(0)  # Same text, same speech.
        for result in model.generate(
            text, voice=voice, lang_code=LANGUAGES[lang], stream=True, streaming_interval=0.4,
            # Lower keeps the voice steadier between sentences, but below this it garbles words.
            temperature=0.7,
            # The model can run on without end. Normal speech needs under 80% of this.
            max_tokens=60 + int(1.6 * len(text)),
        ):
            yield np.array(result.audio, dtype=np.float32), result.sample_rate

    return speak


def load_vad():
    """Returns a function from 512 samples at 16 kHz to the probability of speech."""
    import mlx.core as mx
    from mlx_audio.vad import load

    model, state = load(Path(_local(*VAD))), None

    def probability(samples: np.ndarray) -> float:
        nonlocal state
        value, state = model.feed(samples, state, sample_rate=STT_RATE)
        mx.eval(value, state.state, state.context)
        return float(value.item())

    return probability


class TranslationServer:
    """Hy-MT3 in llama.cpp. Only this Mac can reach it, and it keeps no log or history."""

    def __init__(self, model_file: Path):
        if not model_file.exists():
            raise ValueError(f"translation model not found: {model_file}")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        self._process = subprocess.Popen(
            ["llama-server", "-m", str(model_file), "--host", "127.0.0.1", "--port", str(port),
             "-c", "4096", "-np", "1", "-ngl", "99", "--offline", "--no-ui", "--no-slots",
             "--log-disable"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
        )

    def wait(self, seconds: float = 120) -> None:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                raise RuntimeError("llama-server stopped while loading the translation model")
            try:
                with _direct.open(self.url + "/health", timeout=2):
                    return
            except OSError:
                time.sleep(0.2)
        raise RuntimeError("the translation model took too long to load")

    @property
    def pid(self) -> int:
        return self._process.pid

    def check(self) -> None:
        if self._process.poll() is not None:
            raise RuntimeError("the translation server stopped")

    def close(self) -> None:
        self._process.terminate()
        try:
            self._process.wait(10)
        except subprocess.TimeoutExpired:
            self._process.kill()


class Translator:
    """A translation model served on this Mac, by LM Studio or llama.cpp."""

    def __init__(self, model: str, server: str, terms=None):
        """`terms` finds the glossary entries for (text, target language)."""
        if urlparse(server).hostname not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("The translation server must be on this Mac.")
        self.terms = terms or (lambda _text, _target: [])
        self.model, self.url = model, server.rstrip("/") + "/v1/chat/completions"

    def for_speech(self, text: str, target: str) -> str:
        """Translates, with numbers in words: the Russian voice misreads digits."""
        if target != "ru":
            return self(text, target)[0]
        if re.search(r"\d", text):
            text = self._ask(
                f"{self._reference(text, target)}[Source Text]\n{text}\n\n[Translation Tasks]\n"
                "1. Write every number, date and time in words, never in digits.\n"
                "2. Translate the [Source Text] into Russian. Only output the translated result "
                "without any additional explanation."
            )[0]
        else:
            text = self(text, target)[0]
        if re.search(r"\d", text):
            text = self._ask(
                "Rewrite this Russian text so that every number, date, time and phone number is "
                "written in words in the correct grammatical form. Change nothing else and only "
                f"output the text:\n\n{text}"
            )[0]
        return text

    def __call__(self, text: str, target: str) -> tuple[str, float, float]:
        """Returns the translation, seconds to the first word and seconds in total."""
        return self._ask(
            f"{self._reference(text, target)}Translate the following text into {LANGUAGES[target]}. Note that you should only "
            f"output the translated result without any additional explanation:\n\n{text}"
        )

    def _reference(self, text: str, target: str) -> str:
        """The makers' own wording for a glossary."""
        lines = [f"{source} translates to {result}" for source, result in self.terms(text, target)]
        return "\n".join(["Reference the following translations:", *lines, "", ""]) if lines else ""

    def _ask(self, prompt: str) -> tuple[str, float, float]:
        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": True,
            "max_tokens": 1024,
            "temperature": 0,  # Repeatable. The live pipeline can revisit this.
        }
        if "qwen" in self.model.lower():
            # LM Studio ignores the usual switches, but an empty thought skips the reasoning.
            skip = {"role": "assistant", "content": "<think>\n\n</think>\n\n"}
            body["messages"].append(skip)
        request = urllib.request.Request(
            self.url, json.dumps(body).encode(), {"Content-Type": "application/json"}
        )
        start, first, parts = time.perf_counter(), None, []
        with _direct.open(request, timeout=300) as response:
            for line in response:
                if not line.startswith(b"data: ") or line.strip() == b"data: [DONE]":
                    continue
                event = json.loads(line[6:])
                if "error" in event:
                    raise RuntimeError(f"translation server: {event['error']}")
                for choice in event.get("choices", []):
                    if choice["delta"].get("content"):
                        first = first or time.perf_counter() - start
                        parts.append(choice["delta"]["content"])
        total = time.perf_counter() - start
        return "".join(parts).strip(), first or total, total
