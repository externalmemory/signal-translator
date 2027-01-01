"""Checks that there is room for the models before loading them.

Without enough memory, macOS cannot start the call's audio, and other programs' models fail too.
"""

import re
import subprocess
from pathlib import Path

GB = 2**30
NEEDED = 23 * GB  # What the translator uses.
SPARE = 2 * GB
SYSTEM = 5 * GB  # About what macOS itself keeps wired.


def _output(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, check=True, timeout=10).stdout


def model_files(processes: str) -> list[Path]:
    """Models that llama.cpp uses straight from disk. macOS counts them as free memory."""
    found = []
    for line in processes.splitlines():
        if "llama-server" in line and "--no-mmap" not in line:
            if match := re.search(r" (?:--model|-m) (/.+?\.gguf)", line):
                first = Path(match[1])
                parts = re.sub(r"-\d{5}-of-(\d{5})\.gguf$", r"-*-of-\1.gguf", first.name)
                found += first.parent.glob(parts) if parts != first.name else [first]
    return [path for path in found if path.exists()]


def used(vm_stat: str, files: float) -> float:
    """`files` is the size of the model files in use. They are wired only while their model works."""
    page = int(re.search(r"page size of (\d+)", vm_stat)[1])

    def size(name: str) -> int:
        return page * int(re.search(rf"^{name}:\s+(\d+)", vm_stat, re.MULTILINE)[1])

    wired = size("Pages wired down")
    missing = max(0.0, files - max(0.0, wired - SYSTEM))
    return wired + size("Anonymous pages") + size("Pages occupied by compressor") + missing


def shortage() -> str | None:
    """Says what is wrong, or nothing if there is room or if it cannot tell."""
    try:
        total = int(_output("sysctl", "-n", "hw.memsize"))
        files = sum(path.stat().st_size for path in model_files(_output("ps", "-axo", "command")))
        taken = used(_output("vm_stat"), files)
    except (OSError, subprocess.SubprocessError, TypeError, ValueError):
        return None
    if taken + NEEDED + SPARE <= total:
        return None
    return (
        f"The translator needs about {NEEDED / GB:.0f} GB of memory, but other programs use about "
        f"{taken / GB:.0f} GB of this Mac's {total / GB:.0f} GB."
        + (" Unload the model in LM Studio, or close other programs, and try again." if files
           else " Close other programs, and try again.")
    )


SCRIPT = """on run argv
set chosen to display alert "Not enough memory for Signal Translator" message (item 1 of argv) ¬
as critical buttons {"Start Anyway", "Don't Start"} default button "Don't Start" giving up after 120
return button returned of chosen
end run"""


def go_ahead() -> bool:
    """Asks on screen if memory is short. Without an answer, it does not start."""
    problem = shortage()
    if problem is None:
        return True
    print(f"NOT ENOUGH MEMORY: {problem}", flush=True)
    try:
        answer = subprocess.run(["osascript", "-e", SCRIPT, problem], capture_output=True, text=True, timeout=130)
    except (OSError, subprocess.SubprocessError):
        return False
    if answer.stdout.strip() == "Start Anyway":
        print("Starting anyway.", flush=True)
        return True
    return False
