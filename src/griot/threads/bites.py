"""The two bites: one urgent, one interesting. Pure; opens data is passed in."""
from datetime import date
from pathlib import Path

from griot.tasks.heat import sort_key
from griot.threads.model import Thread


def pick(
    threads: list[Thread],
    today: date,
    scores: dict[Path, float] | None = None,
    circling: set[Path] | frozenset[Path] = frozenset(),
) -> tuple[Thread | None, Thread | None]:
    """(urgent, interesting), keyed by note path; never the same thread twice."""
    scores = scores or {}
    moving = [t for t in threads if t.state == "Moving"]
    done = {t.note.path for t in threads if t.state == "Done"}
    rank = lambda t: sort_key(t.note, today)

    owed = [t for t in threads if t.owed_to and t.state in ("Moving", "Waiting")]
    freed = [t for t in moving if t.waiting_on_path in done]
    urgent = None
    if owed:
        urgent = min(owed, key=lambda t: (t.due is None, t.due or date.max, rank(t)))
    elif freed:
        urgent = min(freed, key=rank)
    elif moving:
        urgent = min(moving, key=rank)

    pool = [t for t in moving if t is not urgent and t.note.path not in circling
            and scores.get(t.note.path, 0.0) > 0]
    interesting = min(pool, key=lambda t: (-scores[t.note.path], rank(t)), default=None)
    return urgent, interesting
