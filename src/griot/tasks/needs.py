"""'What needs you': the left-pane sections, built from threads. Pure data."""
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from griot.tasks.heat import sort_key
from griot.threads import opens
from griot.threads.bites import pick
from griot.threads.model import Call, Thread, is_changed, is_open, steps_done_since

CHANGED_MAX = 5


@dataclass(frozen=True)
class Needs:
    urgent: Thread | None
    interesting: Thread | None
    owed: tuple[Thread, ...]
    changed: tuple[Thread, ...]
    calls: tuple[tuple[Thread, Call], ...]
    today_steps: int
    circling: frozenset[Path]


def build_needs(threads: list[Thread], today: date, now: datetime,
                store: Path = opens.DEFAULT_STORE) -> Needs:
    """A thread appears in one section only: bites, then owed, then changed."""
    store = opens.snapshot(store)
    scores = {t.note.path: opens.interest(t.note.path, now, store) for t in threads}
    circling = frozenset(
        t.note.path for t in threads
        if opens.is_circling(t.note.path, steps_done_since(t, 7, now), now, store)
    )
    urgent, interesting = pick(threads, today, scores, circling)
    shown = {id(urgent), id(interesting)}

    owed = sorted(
        (t for t in threads if t.owed_to and is_open(t) and id(t) not in shown),
        key=lambda t: (t.due is None, t.due or date.max, t.note.title.lower()),
    )
    shown |= {id(t) for t in owed}
    changed = sorted(
        (t for t in threads if is_open(t) and id(t) not in shown
         and is_changed(t, opens.seen(t.note.path, store))),
        key=lambda t: t.changed, reverse=True,
    )[:CHANGED_MAX]
    today_steps = sum(
        1 for t in threads for s in t.steps if s.done and s.done_at and s.done_at.date() == today
    )
    # a call is a decision waiting on you, so it is listed even when its thread is shown above
    live = sorted((t for t in threads if is_open(t) and t.state != "Parked" and t.calls),
                  key=lambda t: sort_key(t.note, today))
    calls = tuple((t, c) for t in live for c in t.calls)
    return Needs(urgent, interesting, tuple(owed), tuple(changed), calls, today_steps, circling)
