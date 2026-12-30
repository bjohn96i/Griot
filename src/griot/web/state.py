"""What the web view shows, as plain dicts. Pure apart from reading the vault.

Everything here is built from the same thread modules the terminal panes use,
so the web view and the panes always agree. Nothing calls Claude: Claude writes
the fields (via /griot:wrap and friends) and this module only draws from them.
"""
from __future__ import annotations

import hashlib
import math
from datetime import date, datetime
from pathlib import Path

from griot import theme
from griot.config import Config
from griot.tasks.heat import sort_key
from griot.tasks.model import parse_task
from griot.tasks.needs import build_needs
from griot.tasks.scanner import scan
from griot.threads import estimates, opens, rewards
from griot.threads.model import Thread, build, is_changed, is_open, rings
from griot.threads.model import resolve as resolve_map
from griot.threads.resume import last_trail, trail_prompt

# Same rings as the terminal map (threads/scene.py), so a thread sits in the
# same place in both and spatial memory carries over.
RING_FRACTIONS = (0.36, 0.52, 0.68, 0.82, 0.95)
LOOSE = len(RING_FRACTIONS) - 1
TWO_PI = 2.0 * math.pi


def angle_of(key: str) -> float:
    """Identical to griot.brain.reactor.angle_of (that module pulls in Rich)."""
    digest = hashlib.blake2b(key.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big") / float(1 << 64) * TWO_PI


def thread_id(t: Thread, tasks_path: Path) -> str:
    return t.note.path.relative_to(tasks_path).as_posix()


def resolve_id(thread_id_: str, tasks_path: Path) -> Path | None:
    """A thread id back to its note, or None if it is not a task note in tasks_path."""
    if not thread_id_ or "\x00" in thread_id_:
        return None
    root = tasks_path.resolve()
    path = (root / thread_id_).resolve()
    if path.parent != root or path.suffix != ".md" or not path.is_file():
        return None
    return path


def load(cfg: Config, today: date) -> tuple[list[Thread], dict]:
    map_cfg = resolve_map(cfg.map, cfg.projects_dir, cfg.vault_path, cfg.tasks_dir)
    notes = [n for n in scan(cfg.tasks_path, today) if not n.parse_error]
    threads = [build(n, projects_path=map_cfg["projects_path"], tasks_path=cfg.tasks_path)
               for n in notes]
    return threads, map_cfg


def palette(cfg: Config) -> dict[str, str]:
    name = cfg.theme_name if cfg.theme_name in theme.THEMES else "abyssal"
    colors = dict(theme.THEMES[name]["colors"])
    colors.update({k: v for k, v in cfg.theme_colors.items() if k in colors})
    return colors


def _steps_done(t: Thread) -> int:
    return sum(1 for s in t.steps if s.done)


def _summary(t: Thread, tasks_path: Path, today: date) -> dict:
    return {
        "id": thread_id(t, tasks_path),
        "title": t.note.title,
        "state": t.state,
        "project": t.project.stem if t.project else None,
        "next": t.next,
        "minutes": t.next_minutes,
        "owed_to": t.owed_to,
        "due": t.due.isoformat() if t.due else None,
        "steps_done": _steps_done(t),
        "steps_total": len(t.steps),
    }


def snapshot(cfg: Config, now: datetime, opens_store: Path = opens.DEFAULT_STORE) -> dict:
    today = now.date()
    threads, map_cfg = load(cfg, today)
    tasks_path = cfg.tasks_path
    ring_projects = rings(threads, map_cfg["pin"])
    store = opens.snapshot(opens_store)
    by_path = {t.note.path: t for t in threads}

    points = []
    for t in sorted(threads, key=lambda t: sort_key(t.note, today)):
        if not is_open(t):
            continue
        ring = ring_projects.index(t.project) if t.project in ring_projects else LOOSE
        a = angle_of(str(t.note.path))
        r = RING_FRACTIONS[ring]
        points.append({
            **_summary(t, tasks_path, today),
            "ring": ring,
            "x": round(math.cos(a) * r, 4),     # unit circle; the browser scales it
            "y": round(math.sin(a) * r, 4),
            "changed": is_changed(t, opens.seen(t.note.path, store)),
        })

    edges = [
        {"from": thread_id(t, tasks_path), "to": thread_id(by_path[t.waiting_on_path], tasks_path)}
        for t in threads
        if is_open(t) and t.waiting_on_path in by_path and is_open(by_path[t.waiting_on_path])
    ]

    needs = build_needs(threads, today, now, opens_store)
    pick = lambda t: _summary(t, tasks_path, today) if t else None
    done_today = needs.today_steps
    return {
        "now": now.strftime("%Y-%m-%d %H:%M"),
        "workspace": cfg.tasks_dir,
        "rings": [p.stem for p in ring_projects] + ["Loose"],
        "points": points,
        "edges": edges,
        "needs": {
            "urgent": pick(needs.urgent),
            "interesting": pick(needs.interesting),
            "owed": [pick(t) for t in needs.owed],
            "changed": [pick(t) for t in needs.changed],
            "calls": [{**pick(t), "question": c.question, "options": list(c.options),
                       "suggest": c.suggest} for t, c in needs.calls],
            "circling": sorted(thread_id(by_path[p], tasks_path) for p in needs.circling if p in by_path),
        },
        "today_steps": done_today,
        "week": [{"day": d.day.isoformat(), "steps": d.steps, "finished": d.finished}
                 for d in rewards.week(threads, today)],
        "ratio": estimates.ratio(estimates.collect(tasks_path)),
    }


def detail(cfg: Config, path: Path, now: datetime) -> dict:
    today = now.date()
    threads, _ = load(cfg, today)
    t = next((t for t in threads if t.note.path == path), None)
    if t is None:
        note = parse_task(path)
        t = build(note, projects_path=None, tasks_path=cfg.tasks_path)
    try:
        text = path.read_text()
    except OSError:
        text = ""
    trail = last_trail(text)
    ratio = estimates.ratio(estimates.collect(cfg.tasks_path))
    return {
        **_summary(t, cfg.tasks_path, today),
        "waiting_on": t.waiting_on,
        "back_when": t.back_when.isoformat() if isinstance(t.back_when, date) else t.back_when,
        "target": estimates.target(t.next_minutes, ratio),
        "steps": [{"name": s.name, "done": s.done,
                   "done_at": s.done_at.strftime("%Y-%m-%d %H:%M") if s.done_at else None}
                  for s in t.steps],
        "calls": [{"question": c.question, "options": list(c.options), "suggest": c.suggest}
                  for c in t.calls],
        "trail": None if trail is None else {
            "when": trail.when.strftime("%a %H:%M") if trail.when else None,
            "minutes": trail.minutes,
            "changed": trail.changed,
            "need": trail.need,
            "next": trail.next,
            "items": list(trail.trail),
            "last_file": trail.last_file,
            "prompt": trail_prompt(trail),
        },
        "obsidian": "obsidian://open?path=" + _quote(str(path)),
    }


def _quote(text: str) -> str:
    from urllib.parse import quote
    return quote(text, safe="")
