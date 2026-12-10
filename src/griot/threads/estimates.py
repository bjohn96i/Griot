"""Estimate history from session blocks: how long a bite takes against what you guessed."""
import math
import re
import statistics
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from griot.threads.resume import _HEAD

_EST = re.compile(r"^-\s*est:\s*(\d+)\s*(?:min)?\s*$")
RATIO_MIN, RATIO_MAX = 0.5, 3.0
TARGET_CAP = 240
WINDOW = 10


@dataclass(frozen=True)
class Bite:
    when: datetime | None
    estimate: int
    actual: int


def _when(text: str) -> datetime | None:
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def bites(note_text: str) -> list[Bite]:
    """Every Sessions block that has both an `est` and an actual, newest first."""
    lines = note_text.splitlines()
    start = next((i for i, ln in enumerate(lines) if ln.strip() == "## Sessions"), None)
    if start is None:
        return []
    blocks: list[list[str]] = []
    for ln in lines[start + 1:]:
        if ln.startswith("## "):
            break
        if ln.startswith("###"):
            blocks.append([ln])
        elif blocks:
            blocks[-1].append(ln)
    out = []
    for block in blocks:
        head = _HEAD.match(block[0])
        est = next((int(m.group(1)) for ln in block[1:] if (m := _EST.match(ln.strip()))), None)
        if not head or not head.group(2) or est is None:
            continue
        actual = int(head.group(2))
        if est > 0 and actual > 0:
            out.append(Bite(_when(head.group(1)), est, actual))
    return sorted(out, key=lambda b: b.when or datetime.min, reverse=True)


def collect(tasks_dir: Path) -> list[Bite]:
    out: list[Bite] = []
    try:
        paths = sorted(tasks_dir.glob("*.md"))
    except OSError:
        return []
    for p in paths:
        try:
            out.extend(bites(p.read_text()))
        except (OSError, UnicodeDecodeError):
            continue
    return sorted(out, key=lambda b: b.when or datetime.min, reverse=True)


def ratio(history: list[Bite], n: int = WINDOW) -> float:
    recent = sorted(history, key=lambda b: b.when or datetime.min, reverse=True)[:n]
    if not recent:
        return 1.0
    med = statistics.median(b.actual / b.estimate for b in recent)
    return round(min(max(med, RATIO_MIN), RATIO_MAX), 2)


def target(next_minutes: int | None, ratio_: float) -> int | None:
    if next_minutes is None or next_minutes <= 0:
        return None
    padded = math.ceil(round(next_minutes * ratio_, 6) / 5) * 5
    return min(padded, TARGET_CAP)
