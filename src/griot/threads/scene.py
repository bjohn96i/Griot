"""The thread map: open threads as points on project rings, drawn with the
reactor's braille engine.

Positions are deterministic (a hash of the note path), so a thread keeps its
place across runs and the map becomes something you navigate by memory.
Nothing here animates: the app redraws on a data change, not on a clock.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Callable

from rich.text import Text

from griot.brain.braille import Canvas
from griot.brain.reactor import TWO_PI, _draw_arc, _draw_disc, _draw_ring, angle_of, ramp
from griot.threads import rewards
from griot.threads.model import Thread, is_changed, is_open

# Ring radii as fractions of the canvas radius: four project rings, then Loose.
RING_FRACTIONS = (0.36, 0.52, 0.68, 0.82, 0.95)
LOOSE = len(RING_FRACTIONS) - 1
AMBER = 5            # level past the reactor ramp: the theme's `changed` colour
SELECTED = 4
LABEL_MAX = 14
LABEL_STATES = ("Moving", "Waiting")
DURATION = 1.5          # seconds a reward effect lives


@dataclass(frozen=True)
class Point:
    path: Path
    ring: int
    x: float
    y: float
    state: str
    changed: bool


@dataclass(frozen=True)
class Effect:
    """A reward burst at the place the thread was drawn when it happened, so a
    finished thread (no longer a point) still has somewhere to fly from."""
    kind: str
    path: Path
    x: float
    y: float
    born: float


def _draw_effects(canvas: Canvas, cx: float, cy: float, effects, now: float) -> None:
    for e in effects:
        f = (now - e.born) / DURATION
        if not 0.0 <= f < 1.0:
            continue
        if e.kind == "step":                                    # pulse, and a line of light to the core
            _ring_dots(canvas, e.x, e.y, 1.5 + 6.0 * f, 3 if f < 0.6 else 2, 24)
            _draw_arc(canvas, cx, cy, e.x, e.y, cx, cy, f, 3)
        elif e.kind == "unblock":                               # the dashed ring snaps solid, with a flash
            _ring_dots(canvas, e.x, e.y, 2.5, 4, 24)
            if f < 0.5:
                _ring_dots(canvas, e.x, e.y, 2.5 + 10.0 * f, 3, 28)
        elif e.kind == "finish":                                # the point flies into the core
            _draw_arc(canvas, cx, cy, e.x, e.y, cx, cy, f, 2)
            _draw_disc(canvas, e.x + (cx - e.x) * f, e.y + (cy - e.y) * f, 1.5 - 0.8 * f, 4)
        elif e.kind == "settle":                                # dims and shimmers once
            _draw_disc(canvas, e.x, e.y, 0.8, 1)
            _ring_dots(canvas, e.x, e.y, 2.0 + 3.0 * f, 2 if int(f * 6) % 2 == 0 else 1, 16)


def _geometry(width: float, height: float) -> tuple[float, float, float]:
    return width / 2.0, height / 2.0, max(4.0, min(width, height) / 2.0 - 2.0)


def layout(threads: list[Thread], ring_projects: list[Path], width: float, height: float,
           seen: Callable[[Path], datetime | None] | None = None) -> list[Point]:
    cx, cy, radius = _geometry(width, height)
    out = []
    for t in threads:
        if not is_open(t):
            continue
        ring = ring_projects.index(t.project) if t.project in ring_projects else LOOSE
        angle = angle_of(str(t.note.path))
        r = radius * RING_FRACTIONS[ring]
        when = seen(t.note.path) if seen else None
        out.append(Point(t.note.path, ring, cx + r * math.cos(angle), cy + r * math.sin(angle),
                         t.state, is_changed(t, when)))
    return out


def today_steps(threads: list[Thread], today: date) -> int:
    return sum(1 for t in threads for s in t.steps if s.done and s.done_at and s.done_at.date() == today)


def core_level(done_today: int) -> int:
    return 1 if done_today <= 0 else 2 if done_today == 1 else 3 if done_today <= 3 else 4


def _ring_dots(canvas: Canvas, x: float, y: float, radius: float, level: int, count: int, every: int = 1) -> None:
    for i in range(0, count, every):
        a = TWO_PI * i / count
        canvas.plot(x + radius * math.cos(a), y + radius * math.sin(a), level)


def _draw_point(canvas: Canvas, cx: float, cy: float, p: Point, selected: bool, inner: float) -> None:
    if p.state == "Moving":
        dist = math.hypot(p.x - cx, p.y - cy)
        a = math.atan2(p.y - cy, p.x - cx)
        for r in range(int(inner), int(dist) - 2, 3):          # a spoke to the core
            canvas.plot(cx + r * math.cos(a), cy + r * math.sin(a), 1)
        _draw_disc(canvas, p.x, p.y, 1.5, 3)
    elif p.state == "Waiting":
        _ring_dots(canvas, p.x, p.y, 2.5, 2, 12, every=2)      # dashed outline
    else:
        _draw_disc(canvas, p.x, p.y, 0.8, 1)                   # parked: small and dim
    if selected:
        _ring_dots(canvas, p.x, p.y, 3.2, SELECTED, 20)
    if p.changed:
        _ring_dots(canvas, p.x, p.y, 4.4, AMBER, 24)


def draw(threads: list[Thread], ring_projects: list[Path], cols: int, rows: int,
         selected: Path | None, today: date,
         seen: Callable[[Path], datetime | None] | None = None,
         effects=(), now: float = 0.0) -> tuple[Canvas, list[Point]]:
    canvas = Canvas(cols, rows)
    cx, cy, radius = _geometry(canvas.width, canvas.height)
    points = layout(threads, ring_projects, canvas.width, canvas.height, seen)

    used = {p.ring for p in points} | set(range(min(len(ring_projects), LOOSE)))
    for ring in sorted(used):                                   # faint guide rings
        _ring_dots(canvas, cx, cy, radius * RING_FRACTIONS[ring], 1, 72, every=3)
    housing = radius * 0.2
    _draw_ring(canvas, cx, cy, housing, 1, 0.0, 36)
    lift = any(e.kind == "step" and 0.0 <= now - e.born < DURATION for e in effects)
    _draw_disc(canvas, cx, cy, radius * 0.12,
               min(SELECTED, core_level(today_steps(threads, today)) + lift))

    at = {p.path: p for p in points}
    for t in threads:                                           # Waiting On links
        a, b = at.get(t.note.path), at.get(t.waiting_on_path) if t.waiting_on_path else None
        if a and b:
            _draw_arc(canvas, cx, cy, a.x, a.y, b.x, b.y, 1.0, 2)
    for p in points:
        _draw_point(canvas, cx, cy, p, p.path == selected, housing)
    _draw_effects(canvas, cx, cy, effects, now)
    return canvas, points


def render(canvas: Canvas, points: list[Point], threads: list[Thread],
           selected: Path | None, palette: dict[str, str]) -> Text:
    """The canvas with labels for Moving, Waiting and the selected thread,
    placed on cells that have no dots."""
    title = {t.note.path: t.note.title for t in threads}
    overlay: dict[tuple[int, int], tuple[str, int]] = {}
    for p in sorted(points, key=lambda q: q.path != selected):   # the selected label wins collisions
        if p.path != selected and p.state not in LABEL_STATES:
            continue
        label = title.get(p.path, "")[:LABEL_MAX]
        if not label:
            continue
        row0, colp = int(p.y) // 4, int(p.x) // 2
        for dr, col in ((0, colp + 3), (0, colp - 3 - len(label)), (-1, colp + 3),
                        (1, colp + 3), (-1, colp - 3 - len(label)), (1, colp - 3 - len(label))):
            cells = [(row0 + dr, col + i) for i in range(len(label))]
            if col >= 0 and not any(not canvas.empty(*c) or c in overlay for c in cells):
                break
        else:
            continue
        level = SELECTED if p.path == selected else 3 if p.state == "Moving" else 2
        overlay.update({c: (ch, level) for c, ch in zip(cells, label)})
    return canvas.render(ramp(palette) + [palette["changed"]], overlay)


def hit(points: list[Point], col: int, row: int, reach: float = 2.0) -> Path | None:
    best, best_d = None, reach
    for p in points:
        d = math.hypot(p.x / 2.0 - (col + 0.5), p.y / 4.0 - (row + 0.5))
        if d <= best_d:
            best, best_d = p.path, d
    return best


def _line(canvas: Canvas, x0: float, y0: float, x1: float, y1: float, level: int) -> None:
    n = max(1, int(max(abs(x1 - x0), abs(y1 - y0))))
    for i in range(n + 1):
        canvas.plot(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n, level)


def constellation(threads: list[Thread], today: date, cols: int, rows: int,
                  palette: dict[str, str]) -> Text:
    """This week, Monday to Sunday: a dot per step done, a bright star per
    thread finished, stars joined in time order. Today's column is the loud one."""
    days = rewards.week(threads, today)
    canvas = Canvas(cols, rows)
    base = canvas.height - 8                      # the bottom two rows are for labels
    slot = canvas.width / 7.0
    stars: list[tuple[float, float]] = []
    for i, d in enumerate(days):
        x = slot * (i + 0.5)
        for k in range(d.steps):
            canvas.plot(x, base - 4.0 * k, 3 if d.day == today else 2)
            canvas.plot(x + 1, base - 4.0 * k, 3 if d.day == today else 2)
        top = base - 4.0 * d.steps - 6.0
        for j, _ in enumerate(d.finished):
            sy = max(2.0, top - 6.0 * j)
            _draw_disc(canvas, x, sy, 1.8, 4)
            stars.append((x, sy))
    for a, b in zip(stars, stars[1:]):
        _line(canvas, a[0], a[1], b[0], b[1], 1)
    overlay: dict[tuple[int, int], tuple[str, int]] = {}
    for i, d in enumerate(days):
        name = d.day.strftime("%a")
        name = name.upper() if d.day == today else name
        centre = int(slot * (i + 0.5)) // 2
        for row, text in ((canvas.rows - 1, name), (canvas.rows - 2, str(d.steps) if d.steps else "")):
            for j, ch in enumerate(text):
                col = centre - len(text) // 2 + j
                if 0 <= col < canvas.cols and canvas.empty(row, col):
                    overlay[(row, col)] = (ch, 4 if d.day == today else 1)
    return canvas.render(ramp(palette) + [palette["changed"]], overlay)
