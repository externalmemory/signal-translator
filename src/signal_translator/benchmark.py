"""Phase 2: compare models offline on scripted clips. See docs/phase2-plan.md."""

import gc
import json
import random
import subprocess
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from . import analysis, audio, engines, scoring

SCRIPTS = Path("benchmark/clips.json")
CLIPS = Path("clips/benchmark")  # Ignored by git, like all audio.
RESULTS = Path("results")  # Ignored by git: holds transcripts.
SPOKEN_SENTENCES = 15
SYSTEM_VOICES = {"en": "Samantha", "ru": "Milena"}


def scripts(lang: str | None = None) -> list[dict]:
    clips = json.loads(SCRIPTS.read_text())
    return [c for c in clips if lang in (None, c["lang"])]


def save(name: str, rows: list[dict]) -> None:
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{name}.json"
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    print(f"Saved {path}")


def load(name: str) -> list[dict]:
    path = RESULTS / f"{name}.json"
    if not path.exists():
        raise ValueError(f"{path} does not exist yet: run that step first")
    return json.loads(path.read_text())


def say(voice: str, text: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    command = ["say", "-v", voice, "-o", str(path), "--data-format=LEI16@48000", text]
    subprocess.run(command, check=True, capture_output=True)


def download(_args) -> bool:
    """Download the speech models, at pinned versions."""
    engines.download()
    return True


def synth(_args) -> bool:
    """Make stand-in clips with the macOS voices, to try the tools without a call."""
    for clip in scripts():
        say(SYSTEM_VOICES[clip["lang"]], clip["text"], CLIPS / "synthetic" / f"{clip['id']}.wav")
    print(f"Made {len(scripts())} clips in {CLIPS / 'synthetic'}")
    return True


def capture(args) -> bool:
    """In a call: record the caller reading each script. Finished clips are skipped."""
    for clip in scripts(args.lang):
        path = CLIPS / "call" / f"{clip['id']}.wav"
        while not path.exists():
            input(f"\n{clip['id']}: {clip.get('spoken', clip['text'])}\nEnter to start: ")
            with audio.Recorder(audio.CALL_AUDIO) as recorder:
                input("Recording. Enter to stop: ")
                time.sleep(0.3)
            levels = analysis.measure(recorder.audio, audio.RATE)
            print(levels)
            if levels.silent or levels.clipped_samples or recorder.glitches:
                print("Silent, clipped or glitched, so not saved. Please repeat it.")
            elif input("Enter to keep, r to repeat: ").strip().lower() != "r":
                audio.write_wav(path, recorder.audio)
    return True


def read_16k(path: Path) -> np.ndarray:
    from scipy.signal import resample_poly

    return resample_poly(audio.read_wav(path), 1, audio.RATE // engines.STT_RATE).astype(np.float32)


def stt(args) -> bool:
    """Transcribe the clips and score each speech-to-text model."""
    import mlx.core as mx

    clips = [(c, CLIPS / args.source / f"{c['id']}.wav") for c in scripts()]
    clips = [(c, read_16k(p)) for c, p in clips if p.exists()]
    if not clips:
        raise ValueError(f"no clips in {CLIPS / args.source}: run synth or capture first")
    for name in [args.model] if args.model else engines.STT:
        mx.reset_peak_memory()
        transcribe = engines.load_stt(name)
        transcribe(clips[0][1])  # The first run compiles the model, so it is not timed.
        rows = []
        for clip, samples in clips:
            start = time.perf_counter()
            text = transcribe(samples)
            seconds = time.perf_counter() - start
            errors, words = scoring.clip_errors(clip, text)
            rows.append({
                "id": clip["id"], "lang": clip["lang"], "text": text, "seconds": seconds,
                "errors": errors, "words": words,
                "missing": scoring.missing(text, clip["must_hear"]),
                "required": len(clip["must_hear"]),
                "right_language": scoring.language(text) == clip["lang"],
            })
        save(f"stt-{args.source}-{name}", rows)
        print(f"{name}: {mx.get_peak_memory() / 1e9:.1f} GB peak")
        for lang in ("en", "ru"):
            part = [r for r in rows if r["lang"] == lang]
            if part:
                print(
                    f"  {lang}: {100 * sum(r['errors'] for r in part) / sum(r['words'] for r in part):.1f}% "
                    f"word errors, {sum(len(r['missing']) for r in part)} of "
                    f"{sum(r['required'] for r in part)} names and numbers missed, "
                    f"{sum(not r['right_language'] for r in part)} in the wrong language, "
                    f"90% within {scoring.percentile([r['seconds'] for r in part], 90):.2f} s"
                )
        del transcribe
        gc.collect()
        mx.clear_cache()
    return True


def translate(args) -> bool:
    """Translate the exact scripts, or the transcripts of one speech-to-text run."""
    heard = {r["id"]: r["text"] for r in load(args.transcripts)} if args.transcripts else None
    clips = [c for c in scripts() if heard is None or c["id"] in heard]
    translator = engines.Translator(args.model, args.server)
    translator("Good morning.", "ru")  # Loads the model, so it is not timed.
    rows = []
    for clip in clips:
        source = clip["text"] if heard is None else heard[clip["id"]]
        target = "ru" if clip["lang"] == "en" else "en"
        text, first, total = translator(source, target)
        rows.append({
            "id": clip["id"], "lang": clip["lang"], "source": source, "text": text,
            "first": first, "seconds": total,
            "missing": scoring.missing(text, clip["must_translate"]),
            "required": len(clip["must_translate"]),
            "right_language": scoring.language(text) == target,
        })
    label = args.model.split("/")[-1]
    save(f"translate-{args.transcripts or 'scripts'}-{label}", rows)
    for lang, title in (("en", "en to ru"), ("ru", "ru to en")):
        part = [r for r in rows if r["lang"] == lang]
        if part:
            print(
                f"  {title}: {sum(len(r['missing']) for r in part)} of "
                f"{sum(r['required'] for r in part)} key words missed, "
                f"{sum(not r['right_language'] for r in part)} in the wrong language, "
                f"90% within {scoring.percentile([r['seconds'] for r in part], 90):.2f} s"
            )
    return True


def speak(args) -> bool:
    """Speak 15 sentences per language, with each voice."""
    import mlx.core as mx

    sentences = [(lang, c) for lang in ("en", "ru") for c in scripts(lang)[:SPOKEN_SENTENCES]]
    for lang, clip in sentences:
        say(SYSTEM_VOICES[lang], clip["text"], CLIPS / "speech" / "macos" / f"{clip['id']}.wav")
    synthesise = engines.load_tts("qwen-tts")
    rows = []
    for voice in args.voices.split(","):
        list(synthesise("Good morning.", "en", voice))  # Not timed.
        for lang, clip in sentences:
            start = time.perf_counter()
            # Qwen3-TTS misreads Russian numbers written as digits, so they are spelled out.
            pieces, first = [], None
            for piece, rate in synthesise(clip.get("spoken", clip["text"]), lang, voice):
                pieces.append(piece)
                first = first or time.perf_counter() - start
            samples = np.concatenate(pieces)
            total = time.perf_counter() - start
            path = CLIPS / "speech" / f"qwen-{voice}" / f"{clip['id']}.wav"
            write_speech(path, samples, rate)
            rows.append({
                "id": clip["id"], "lang": lang, "voice": voice, "first": first,
                "seconds": total, "audio_seconds": len(samples) / rate,
            })
        for lang in ("en", "ru"):
            part = [r for r in rows if r["lang"] == lang and r["voice"] == voice]
            slowest = max(r["seconds"] / r["audio_seconds"] for r in part)
            print(
                f"  {voice} {lang}: first audio, 90% within "
                f"{scoring.percentile([r['first'] for r in part], 90):.2f} s; slowest clip took "
                f"{slowest:.2f} s per second of speech (must stay under 1)"
            )
    save("speech-qwen-tts", rows)
    print(f"{mx.get_peak_memory() / 1e9:.1f} GB peak. Audio is in {CLIPS / 'speech'}")
    return True


def write_speech(path: Path, samples: np.ndarray, rate: int) -> None:
    from scipy.signal import resample_poly

    audio.write_wav(path, resample_poly(samples, audio.RATE, rate))


def judge(args) -> bool:
    """Score translations or voices in random order, without seeing which model made them."""
    clips = {c["id"]: c for c in scripts()}
    items = []
    if args.what == "translations":
        for path in RESULTS.glob("translate-*.json"):
            items += [(path.stem, r["id"], r) for r in json.loads(path.read_text())]
        question = "u usable, n not usable, r reverses the meaning, q quit: "
        answers = "unr"
    else:
        for path in (CLIPS / "speech").glob("*/*.wav"):
            items.append((path.parent.name, path.stem, path))
        question = "g good, s wrong stress, b bad otherwise, a again, q quit: "
        answers = "gsb"
    if not items:
        raise ValueError(f"there are no {args.what} to judge yet")
    scores_path = RESULTS / f"judged-{args.what}.json"
    scores = json.loads(scores_path.read_text()) if scores_path.exists() else {}
    groups = defaultdict(list)  # Identical translations are judged once, for every model.
    for model, clip_id, item in items:
        text = item["text"] if args.what == "translations" else model
        groups[clip_id, text].append((f"{model}/{clip_id}", item))
    pending = []
    for (clip_id, _), group in groups.items():
        keys = [key for key, _ in group]
        known = next((scores[key] for key in keys if key in scores), None)
        if known:
            scores.update(dict.fromkeys(keys, known))
        else:
            pending.append((keys, clip_id, group[0][1]))
    random.shuffle(pending)
    for number, (keys, clip_id, item) in enumerate(pending, 1):
        print(f"\n[{number} of {len(pending)}] {clips[clip_id]['text']}")
        if args.what == "translations":
            print(f"  -> {item['text']}")
        answer = "a"
        while answer not in answers or not answer:
            if args.what == "speech" and answer == "a":
                subprocess.run(["afplay", str(item)], check=True)
            answer = input(question).strip().lower()[:1]
            if answer == "q":
                break
        if answer == "q":
            break
        scores.update(dict.fromkeys(keys, answer))
        RESULTS.mkdir(exist_ok=True)
        scores_path.write_text(json.dumps(scores, indent=1))
    totals = defaultdict(lambda: defaultdict(int))
    for key, answer in scores.items():
        model, clip_id = key.rsplit("/", 1)
        totals[f"{model} {clip_id[:2]}"][answer] += 1
    print()
    for name, counts in sorted(totals.items()):
        print(f"{name}: " + ", ".join(f"{a} {counts[a]}" for a in answers))
    return True


def add_commands(commands) -> None:
    parser = commands.add_parser("benchmark", help="Compare models offline (phase 2)")
    steps = parser.add_subparsers(required=True, metavar="step")
    for function in (download, synth, capture, stt, translate, speak, judge):
        sub = steps.add_parser(function.__name__, help=function.__doc__)
        sub.set_defaults(run=function)
        if function is capture:
            sub.add_argument("lang", choices=["en", "ru"])
        if function is stt:
            sub.add_argument("--source", choices=["synthetic", "call"], default="call")
            sub.add_argument("--model", choices=list(engines.STT))
        if function is translate:
            sub.add_argument("model", help="name shown by `lms ls`")
            sub.add_argument("--transcripts", help="for example stt-call-gigaam")
            sub.add_argument("--server", default="http://127.0.0.1:8081")
        if function is speak:
            sub.add_argument("--voices", default="ryan,aiden,serena")
        if function is judge:
            sub.add_argument("what", choices=["translations", "speech"])
