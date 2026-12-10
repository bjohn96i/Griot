"""Park, kill and wake threads. Writes go through tasks/writer.py (atomic, byte-preserving)."""
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from griot.config import Config, load_config
from griot.tasks.model import TaskNote, _to_date, parse_task
from griot.tasks.writer import set_fields
from griot.threads.model import build, derive_state

_EVENT = re.compile(r"^(\d{4}-\d{2}-\d{2})(?: at (\d{2}:\d{2}))?.*? ~ (\S.*)$")
# shortcut: format guessed from icalBuddy's docs, unverified against real output; if the
# calendar chip never appears, run this command by hand and fix _EVENT to match.
# -nrd: without it icalBuddy may print "today"/"tomorrow" instead of the date, which would
# fail _EVENT and silently pick a later event.
_ICAL = ["icalBuddy", "-n", "-nc", "-nrd", "-b", "", "-iep", "title,datetime", "-po", "datetime,title",
         "-ps", "| ~ |", "-df", "%Y-%m-%d", "-tf", "%H:%M", "eventsToday+7"]


@dataclass(frozen=True)
class Chip:
    label: str
    value: date | str


def chips(waiting_on: str | None, event: tuple[str, date] | None, today: date) -> list[Chip]:
    out = []
    if event:
        out.append(Chip(f"after {event[0]}", event[1]))
    out.append(Chip("next Monday", today + timedelta(days=(7 - today.weekday()) % 7 or 7)))
    if waiting_on:
        out.append(Chip(f"when {waiting_on} replies", f"when {waiting_on} replies"))
    out.append(Chip("someone asks", "someone asks"))
    return out


def parse_custom(text: str) -> date | str:
    text = text.strip()
    try:
        return date.fromisoformat(text)
    except ValueError:
        return text


def parse_next_event(text: str, now: datetime) -> tuple[str, date] | None:
    """First event that has not started yet (all-day events count from tomorrow)."""
    for line in text.splitlines():
        m = _EVENT.match(line.strip())
        if not m:
            continue
        try:
            day = date.fromisoformat(m.group(1))
            start = datetime.combine(day, datetime.strptime(m.group(2), "%H:%M").time()) if m.group(2) else None
        except ValueError:
            continue
        if (start > now) if start else (day > now.date()):
            return m.group(3).strip(), day
    return None


def next_event(now: datetime, run=subprocess.run) -> tuple[str, date] | None:
    try:
        done = run(_ICAL, capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_next_event(done.stdout, now) if done.returncode == 0 else None


def _yaml_str(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)   # a JSON string is a valid YAML scalar


def park(path: Path, back_when: date | str, next_step: str | None) -> None:
    if isinstance(back_when, str) and not back_when.strip():
        raise ValueError("parking needs a Back When trigger")
    fields = {"State": "Parked",
              "Back When": back_when.isoformat() if isinstance(back_when, date) else _yaml_str(back_when.strip())}
    if next_step and next_step.strip():
        fields["Next"] = _yaml_str(next_step.strip())
    set_fields(path, fields)


def kill(path: Path) -> None:
    set_fields(path, {"State": "Killed"})


def wake(notes: list[TaskNote], today: date, now: datetime) -> list[Path]:
    """Parked threads whose Back When is a date on or before today go back to Moving."""
    woken = []
    for n in notes:
        if n.parse_error or derive_state(n) != "Parked":
            continue
        due = _to_date(n.meta.get("Back When"))
        if due is None or due > today:
            continue
        try:
            set_fields(n.path, {"State": "Moving", "Changed": now.strftime("%Y-%m-%d %H:%M")})
        except (OSError, ValueError):
            continue
        woken.append(n.path)
    return woken


def main(argv: list[str], cfg: Config | None = None, now: datetime | None = None,
         run=subprocess.run) -> int:
    """CLI for bin/griot-park: chips PATH | next PATH | park PATH VALUE [STEP] | kill PATH."""
    cfg, now = cfg or load_config(), now or datetime.now()
    try:
        cmd, path = argv[0], Path(argv[1])
        if cmd == "chips":
            t = build(parse_task(path), projects_path=None, tasks_path=cfg.tasks_path)
            for c in chips(t.waiting_on, next_event(now, run), now.date()):
                print(f"{c.label}\t{c.value.isoformat() if isinstance(c.value, date) else c.value}")
        elif cmd == "park":
            park(path, parse_custom(argv[2]), argv[3] if len(argv) > 3 else None)
        elif cmd == "kill":
            kill(path)
        elif cmd == "next":
            print(build(parse_task(path), projects_path=None, tasks_path=cfg.tasks_path).next or "")
        else:
            raise ValueError(f"unknown command {cmd!r}")
    except (OSError, ValueError, IndexError) as e:
        print(f"griot-park: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
