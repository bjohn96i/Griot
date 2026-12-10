"""Focus: the thread you are working on right now, shared through one file.

The tasks pane, the status pane and Claude Code's status line are separate
processes, so the focus lives in a small JSON file, like the selection."""
import json
import os
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from griot.threads.model import Thread

DEFAULT = Path.home() / ".cache" / "griot" / "focus.json"
STALE = timedelta(hours=4)


@dataclass(frozen=True)
class Focus:
    path: Path
    title: str
    started: datetime
    minutes: int | None


def start(path: Path, title: str, minutes: int | None, now: datetime, store: Path = DEFAULT) -> None:
    store.parent.mkdir(parents=True, exist_ok=True)
    payload = {"path": str(path), "title": title, "started": now.isoformat(), "minutes": minutes}
    fd, tmp = tempfile.mkstemp(dir=store.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump(payload, fh)
        os.replace(tmp, store)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def stop(store: Path = DEFAULT) -> None:
    store.unlink(missing_ok=True)


def read(now: datetime, store: Path = DEFAULT) -> Focus | None:
    try:
        raw = json.loads(store.read_text())
        minutes = raw.get("minutes")
        f = Focus(Path(raw["path"]), str(raw["title"]), datetime.fromisoformat(raw["started"]),
                  minutes if isinstance(minutes, int) and not isinstance(minutes, bool) and minutes > 0 else None)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    if now - f.started > STALE:
        try:
            stop(store)
        except OSError:
            pass
        return None
    return f


def elapsed(f: Focus, now: datetime) -> int:
    return max(0, int((now - f.started).total_seconds() // 60))


def remaining(f: Focus, now: datetime) -> int | None:
    """Minutes left; negative once past the target; None with no target."""
    return None if f.minutes is None else f.minutes - elapsed(f, now)


def status_line(f: Focus, thread: Thread | None, now: datetime) -> str:
    parts = [f"Now: {thread.note.title if thread else f.title}"]
    if thread and thread.steps:
        done = sum(1 for s in thread.steps if s.done)
        parts.append(f"step {min(done + 1, len(thread.steps))}/{len(thread.steps)}")
    left = remaining(f, now)
    if left is not None:
        parts.append(f"{left} min left" if left >= 0 else f"over by {-left} min")
    return " · ".join(parts)


def main(argv: list[str], store: Path = DEFAULT, now: datetime | None = None) -> int:
    now = now or datetime.now()
    cmd = argv[0] if argv else ""
    if cmd == "stop":
        stop(store)
        return 0
    if cmd == "status-line":
        f = read(now, store)
        if f is None:
            return 0
        from griot.tasks.model import parse_task
        from griot.threads.model import build
        note = parse_task(f.path) if f.path.is_file() else None
        thread = build(note, projects_path=None, tasks_path=f.path.parent) if note and not note.parse_error else None
        print(status_line(f, thread, now))
        return 0
    print("usage: focus (status-line|stop)", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
