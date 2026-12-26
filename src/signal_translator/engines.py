"""The models under test. Needs `uv sync --group benchmark`; models are fetched only by `download`."""

import json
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
STT_RATE = 16_000
LANGUAGES = {"en": "English", "ru": "Russian"}


PATTERNS = ["*.safetensors", "*.json", "*.model", "*.txt", "*.md", "*.jinja"]


def download() -> None:
    from huggingface_hub import snapshot_download

    for repo, revision in (STT | TTS).values():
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

        def transcribe(samples: np.ndarray) -> str:
            mel = mx.array(gigaam_mlx.compute_mel(samples)[None])
            encoded, length = model.encode(mel)
            tokens, _ = model.decode_with_timestamps(encoded, int(length))
            return tokenizer.decode(list(tokens)).strip()

        return transcribe

    from mlx_audio.stt import load

    model = load(Path(path))  # A Path, as mlx-audio finds the model type in its folder name.
    return lambda samples: model.generate(mx.array(samples)).text.strip()


def load_tts(name: str):
    """Returns a function from (text, language, voice) to (audio, rate, seconds to first audio)."""
    import mlx.core as mx
    from mlx_audio.tts import load

    model = load(_local(*TTS[name]))

    def speak(text: str, lang: str, voice: str):
        mx.random.seed(0)  # Same text, same speech.
        start, first, parts, rate = time.perf_counter(), None, [], 24_000
        for result in model.generate(
            text, voice=voice, lang_code=LANGUAGES[lang], stream=True, streaming_interval=0.4
        ):
            parts.append(np.array(result.audio, dtype=np.float32))
            first = first or time.perf_counter() - start
            rate = result.sample_rate
        return np.concatenate(parts), rate, first

    return speak


class Translator:
    """A translation model served by LM Studio on this Mac."""

    def __init__(self, model: str, server: str):
        if urlparse(server).hostname not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("The translation server must be on this Mac.")
        self.model, self.url = model, server.rstrip("/") + "/v1/chat/completions"

    def __call__(self, text: str, target: str) -> tuple[str, float, float]:
        """Returns the translation, seconds to the first word and seconds in total."""
        prompt = (
            f"Translate the following text into {LANGUAGES[target]}. Note that you should only "
            f"output the translated result without any additional explanation:\n\n{text}"
        )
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
        with urllib.request.urlopen(request, timeout=300) as response:
            for line in response:
                if not line.startswith(b"data: ") or line.strip() == b"data: [DONE]":
                    continue
                event = json.loads(line[6:])
                if "error" in event:
                    raise RuntimeError(f"LM Studio: {event['error']}")
                for choice in event.get("choices", []):
                    if choice["delta"].get("content"):
                        first = first or time.perf_counter() - start
                        parts.append(choice["delta"]["content"])
        total = time.perf_counter() - start
        return "".join(parts).strip(), first or total, total
