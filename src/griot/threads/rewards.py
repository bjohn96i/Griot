"""Reward detection: compare two loads of the threads and say what got better.

Pure. The map app calls it on every data change. Positive-only by design: there
is no kind for a step going backwards, a thread going stale, or a missed day.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from griot.threads.model import Thread

TOAST = {
    "step": "Step done",
    "unblock": "Unblocked",
    "finish": "Finished",
    "settle": "Set down",
}
PING = {"step": "single", "unblock": "double", "finish": "rising", "settle": "soft"}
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


# ----------------------------------------------------------------- the week --

@dataclass
class Day:
    day: date
    steps: int
    finished: list[str]


def week_start(today: date) -> date:
    return today - timedelta(days=today.weekday())


def _finished_on(t: Thread) -> date | None:
    """A thread's finish day: its `Changed` (wrap sets it), else its latest step."""
    if t.changed:
        return t.changed.date()
    done = [s.done_at for s in t.steps if s.done and s.done_at]
    return max(done).date() if done else None


def week(threads: list[Thread], today: date) -> list[Day]:
    """Monday to Sunday of the week containing `today`, read fresh from the
    threads each time. Nothing is stored, so nothing can become a streak."""
    days = [Day(week_start(today) + timedelta(days=i), 0, []) for i in range(7)]
    index = {d.day: d for d in days}
    for t in threads:
        for s in t.steps:
            if s.done and s.done_at and s.done_at.date() in index:
                index[s.done_at.date()].steps += 1
        if t.state == "Done":
            when = _finished_on(t)
            if when in index:
                index[when].finished.append(t.note.title)
    return days
