"""The writes a tap can make. Each is one atomic frontmatter write via
tasks/writer.py, so a tap is exactly as safe as a key press in the panes.

Nothing here calls Claude. Steps, Next and the session trail are Claude's to
write; a tap only flips what the person decided.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import yaml

from griot.tasks.model import parse_task
from griot.tasks.writer import set_fields
from griot.threads import park as park_mod
from griot.threads.model import _steps


def _q(text: str) -> str:
    """Bare when YAML reads it back unchanged inside a flow map, else a JSON string
    (also valid YAML). Keeps a tap's diff to the lines that actually changed."""
    try:
        if yaml.safe_load("{name: " + text + "}") == {"name": text} and text == text.strip():
            return text
    except yaml.YAMLError:
        pass
    return json.dumps(text, ensure_ascii=False)


def steps_yaml(steps: list[dict]) -> str:
    """Steps as a block list of flow maps, the shape /griot:wrap writes."""
    lines = []
    for s in steps:
        parts = [f"name: {_q(s['name'])}", f"done: {'true' if s['done'] else 'false'}"]
        if s["done"] and s.get("done_at"):
            parts.append(f"done_at: {s['done_at']}")
        lines.append("  - {" + ", ".join(parts) + "}")
    return "\n" + "\n".join(lines)


def set_step(path: Path, index: int, done: bool, now: datetime) -> None:
    note = parse_task(path)
    if note.parse_error:
        raise ValueError(f"{path.name} could not be parsed")
    steps = [{"name": s.name, "done": s.done,
              "done_at": s.done_at.strftime("%Y-%m-%d %H:%M") if s.done_at else None}
             for s in _steps(note.meta.get("Steps"))]
    if not 0 <= index < len(steps):
        raise ValueError(f"no step {index} in {path.name}")
    if steps[index]["done"] == done:
        return
    steps[index]["done"] = done
    steps[index]["done_at"] = now.strftime("%Y-%m-%d %H:%M") if done else None
    fields = {"Steps": steps_yaml(steps)}
    if done:
        fields["Last Progress"] = now.date().isoformat()
    set_fields(path, fields)


def park(path: Path, back_when: str, next_step: str | None) -> None:
    value: date | str = park_mod.parse_custom(back_when)
    park_mod.park(path, value, next_step)


def kill(path: Path) -> None:
    park_mod.kill(path)


def resume(path: Path) -> None:
    """Bring a parked thread back by hand."""
    set_fields(path, {"State": "Moving"})


def chips(path: Path, now: datetime) -> list[dict]:
    note = parse_task(path)
    from griot.threads.model import _text
    waiting = _text(note.meta.get("Waiting On"))
    try:
        event = park_mod.next_event(now)
    except (OSError, ValueError):
        event = None
    out = []
    for c in park_mod.chips(waiting, event, now.date()):
        value = c.value.isoformat() if isinstance(c.value, date) else c.value
        out.append({"label": c.label, "value": value})
    return out
