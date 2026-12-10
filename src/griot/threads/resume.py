"""Parse the newest `## Sessions` block of a note into a resume trail. Never raises."""
import re
from dataclasses import dataclass
from datetime import datetime

_HEAD = re.compile(r"^###\s+(\d{4}-\d{2}-\d{2} \d{2}:\d{2})(?:\s*·\s*(\d+)\s*min)?")
_FILE = re.compile(r"^\S+\.\w+:\d+$")
_FIELD = re.compile(r"^-\s*(changed|need|next|trail):\s*(.*)$")


@dataclass(frozen=True)
class Trail:
    when: datetime | None = None
    minutes: int | None = None
    changed: str | None = None
    need: str | None = None
    next: str | None = None
    trail: tuple[str, ...] = ()
    last_file: str | None = None


def last_trail(note_text: str) -> Trail | None:
    lines = note_text.splitlines()
    start = next((i for i, ln in enumerate(lines) if ln.strip() == "## Sessions"), None)
    if start is None:
        return None
    block, seen_block = [], False
    for ln in lines[start + 1:]:
        if ln.startswith("## "):
            break
        if ln.startswith("###"):
            if seen_block:
                break
            seen_block = True
            block.append(ln)
        elif seen_block:
            block.append(ln)
    if not block:
        return None
    head = _HEAD.match(block[0])
    fields = {m.group(1): m.group(2).strip() for ln in block[1:] if (m := _FIELD.match(ln.strip()))}
    items = tuple(p.strip() for p in fields.get("trail", "").split("·") if p.strip())
    try:
        when = datetime.strptime(head.group(1), "%Y-%m-%d %H:%M") if head else None
    except ValueError:
        when = None
    return Trail(
        when=when,
        minutes=int(head.group(2)) if head and head.group(2) else None,
        changed=fields.get("changed") or None,
        need=fields.get("need") or None,
        next=fields.get("next") or None,
        trail=items,
        last_file=items[-1] if items and _FILE.match(items[-1]) else None,
    )


def trail_prompt(trail: Trail) -> str:
    """Context for a Claude session that resumes this thread."""
    parts = []
    if trail.when:
        parts.append(f"Last session: {trail.when:%Y-%m-%d %H:%M}.")
    if trail.trail:
        parts.append("What I did, in order: " + "; ".join(trail.trail) + ".")
    if trail.need:
        parts.append(f"Still needed: {trail.need}.")
    if trail.next:
        parts.append(f"Planned next step: {trail.next}.")
    return " ".join(parts)
