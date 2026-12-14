"""Reward detection: compare two loads of the threads and say what got better.

Pure. The map app calls it on every data change. Positive-only by design: there
is no kind for a step going backwards, a thread going stale, or a missed day.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from griot.threads.model import Thread

TOAST = {
    "step": "Step done",
    "unblock": "Unblocked",
    "finish": "Finished",
    "settle": "Set down",
}
_OPEN = ("Moving", "Waiting")


@dataclass(frozen=True)
class Reward:
    kind: str
    path: Path
    title: str


def _kind(before: Thread, after: Thread) -> str | None:
    if after.state == "Done" and before.state != "Done":
        return "finish"
    if before.state == "Waiting" and after.state == "Moving":
        return "unblock"
    if before.state in _OPEN and after.state in ("Parked", "Killed"):
        return "settle"
    if sum(s.done for s in after.steps) > sum(s.done for s in before.steps):
        return "step"
    return None


def diff(prev: list[Thread], cur: list[Thread]) -> list[Reward]:
    """One reward per thread that is in both loads; new and vanished threads are silent."""
    before = {t.note.path: t for t in prev}
    out = []
    for t in cur:
        old = before.get(t.note.path)
        kind = _kind(old, t) if old else None
        if kind:
            out.append(Reward(kind, t.note.path, t.note.title))
    return out
