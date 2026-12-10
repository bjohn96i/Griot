"""Thread = a task note read through the thread-map fields. Never raises."""
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from griot.tasks.model import TaskNote, _to_date

STATES = ("Moving", "Waiting", "Parked", "Done", "Killed")
_STATUS_STATE = {
    "In Progress": "Moving", "To Do": "Moving", "Active": "Moving",
    "Backlog": "Parked", "Paused": "Parked",
    "Done": "Done", "Cancelled": "Killed", "Failed": "Killed",
}
_LINK = re.compile(r"\[\[([^\]|#]+)")
RING_BUDGET = 4


@dataclass(frozen=True)
class Step:
    name: str
    done: bool
    done_at: datetime | None = None


@dataclass(frozen=True)
class Call:
    """A pending fork: a question, 2-3 options, and Griot's suggestion (one of them)."""
    question: str
    options: tuple[str, ...] = ()
    suggest: str | None = None


@dataclass(frozen=True)
class Thread:
    note: TaskNote
    state: str
    project: Path | None = None
    waiting_on: str | None = None
    waiting_on_path: Path | None = None
    owed_to: str | None = None
    due: date | None = None
    next: str | None = None
    next_minutes: int | None = None
    back_when: str | date | None = None
    steps: tuple[Step, ...] = ()
    changed: datetime | None = None
    calls: tuple[Call, ...] = ()


def derive_state(note: TaskNote) -> str:
    raw = str(note.meta.get("State", "")).strip().title()
    if raw in STATES:
        return raw
    return _STATUS_STATE.get(note.status, "Moving")


def _text(value) -> str | None:
    """A frontmatter value as text. Unquoted `[[x]]` parses as [["x"]]; restore it."""
    if isinstance(value, list) and len(value) == 1 and isinstance(value[0], list):
        inner = value[0]
        value = f"[[{inner[0]}]]" if len(inner) == 1 and isinstance(inner[0], str) else None
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()


def resolve_link(value: object, base: Path | None) -> Path | None:
    """`[[Name]]`, `[[Name|alias]]`, `[[Name#h]]` -> base/Name.md or base/Name/Name.md."""
    text = _text(value)
    m = _LINK.search(text) if text else None
    if not m or base is None:
        return None
    name = m.group(1).strip()
    if ".." in name:
        return None
    for cand in (base / f"{name}.md", base / name / f"{name}.md"):
        if cand.is_file():
            return cand
    return None


def _dt(value) -> datetime | None:
    if isinstance(value, datetime):
        return value.astimezone().replace(tzinfo=None) if value.tzinfo else value
    if isinstance(value, date):
        return datetime.combine(value, datetime.min.time())
    if isinstance(value, str):
        try:
            return _dt(datetime.fromisoformat(value.strip().strip('"')))
        except ValueError:
            return None
    return None


def _steps(value) -> tuple[Step, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(
        Step(str(s["name"]), s.get("done") is True, _dt(s.get("done_at")))
        for s in value if isinstance(s, dict) and "name" in s
    )


def _calls(value) -> tuple[Call, ...]:
    if not isinstance(value, list):
        return ()
    out = []
    for c in value:
        q = _text(c.get("question")) if isinstance(c, dict) else None
        if q is None:
            continue
        opts = c.get("options")
        opts = tuple(str(o) for o in opts if str(o).strip()) if isinstance(opts, list) else ()
        out.append(Call(q, opts, _text(c.get("suggest"))))
    return tuple(out)


def _minutes(value) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def build(note: TaskNote, *, projects_path: Path | None, tasks_path: Path) -> Thread:
    m = note.meta
    waiting = _text(m.get("Waiting On"))
    link = _LINK.search(waiting) if waiting else None
    back = m.get("Back When")
    return Thread(
        note=note,
        state=derive_state(note),
        project=resolve_link(m.get("Project"), projects_path),
        waiting_on=link.group(1).strip() if link else waiting,
        waiting_on_path=resolve_link(waiting, tasks_path),
        owed_to=_text(m.get("Owed To")),
        due=_to_date(m.get("Due")),
        next=_text(m.get("Next")),
        next_minutes=_minutes(m.get("Next Minutes")),
        back_when=_to_date(back) or _text(back),
        steps=_steps(m.get("Steps")),
        changed=_dt(m.get("Changed")),
        calls=_calls(m.get("Calls")),
    )


def is_open(t: Thread) -> bool:
    return t.state not in ("Done", "Killed")


def is_changed(t: Thread, seen: datetime | None) -> bool:
    if t.changed is None:
        return False
    return seen is None or t.changed > seen


def steps_done_since(t: Thread, days: int, now: datetime) -> int:
    cutoff = now - timedelta(days=days)
    return sum(1 for s in t.steps if s.done and s.done_at and s.done_at >= cutoff)


def rings(threads: list[Thread], pin: list[str]) -> list[Path]:
    """Projects to draw as rings: pinned first, then most open threads; max RING_BUDGET."""
    counts: dict[Path, int] = {}
    for t in threads:
        if t.project is not None and is_open(t):
            counts[t.project] = counts.get(t.project, 0) + 1
    chosen: list[Path] = []
    for name in pin:
        hit = next((p for p in counts if p.stem.lower() == name.lower()), None)
        if hit and hit not in chosen:
            chosen.append(hit)
    rest = sorted((p for p in counts if p not in chosen), key=lambda p: (-counts[p], p.stem))
    return (chosen + rest)[:RING_BUDGET]


def resolve(map_raw: dict, projects_dir: str, vault: Path, tasks_dir: str) -> dict:
    pin = map_raw.get("pin", [])
    if not isinstance(pin, list) or not all(isinstance(p, str) for p in pin):
        raise ValueError(f"[map].pin: expected a list of project names, got {pin!r}")
    projects = vault / projects_dir if projects_dir else (vault / tasks_dir).parent / "Ongoing Projects"
    return {"enabled": bool(map_raw.get("enabled", False)), "pin": pin, "projects_path": projects}
