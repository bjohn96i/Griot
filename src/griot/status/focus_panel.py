"""The focus card in the right pane: real clock beside the bite countdown."""
from datetime import datetime, timedelta
from pathlib import Path

from rich.text import Text
from textual.widgets import Static

from griot import theme
from griot.tasks.model import parse_task
from griot.threads import estimates, focus
from griot.threads.model import build

BAR = 20


def focus_card(f: focus.Focus, nxt: str | None, ratio: float, now: datetime) -> Text:
    out = Text()
    out.append(" FOCUS  ", style=f"bold {theme.ACCENT}")
    out.append(f.title + "\n", style=theme.TEXT)
    out.append(f" {now:%H:%M}", style=f"bold {theme.ACCENT_BRIGHT}")
    out.append(f"  ·  {focus.elapsed(f, now)} min in\n", style=theme.TEXT)
    left = focus.remaining(f, now)
    if left is not None:
        filled = 0 if left <= 0 else min(BAR, max(1, round(BAR * left / f.minutes)))
        out.append(" " + "█" * filled, style=theme.ACCENT_BRIGHT if left > 0 else theme.MUTED)
        out.append("░" * (BAR - filled), style=theme.MUTED)
        out.append(f"  {left} min left\n" if left >= 0 else f"  over by {-left} min\n",
                   style=theme.TEXT if left >= 0 else theme.MUTED)
        end = f.started + timedelta(minutes=f.minutes)
        out.append(f" {f.started:%H:%M} → {end:%H:%M}\n", style=theme.MUTED)
    if nxt:
        out.append(f" done when: {nxt}\n", style=theme.TEXT)
    if ratio != 1.0:
        out.append(f" bites take about {ratio:g}× your guess\n", style=theme.MUTED)
    out.rstrip()
    return out


class FocusPanel(Static):
    def __init__(self, store: Path, tasks_path: Path, **kwargs) -> None:
        super().__init__("", classes="panel", **kwargs)
        self.store = store
        self.tasks_path = tasks_path
        self._cached: tuple | None = None      # (started, path) -> (next, ratio)
        self._extra: tuple[str | None, float] = (None, 1.0)
        self.display = False

    def on_mount(self) -> None:
        self.set_interval(1.0, self.refresh_now)

    def _lookup(self, f: focus.Focus) -> tuple[str | None, float]:
        key = (f.started, f.path)
        if key != self._cached:
            nxt = None
            if f.path.is_file():
                note = parse_task(f.path)
                if not note.parse_error:
                    nxt = build(note, projects_path=None, tasks_path=f.path.parent).next
            self._extra = (nxt, estimates.ratio(estimates.collect(self.tasks_path)))
            self._cached = key
        return self._extra

    def refresh_now(self) -> None:
        now = datetime.now()
        f = focus.read(now, self.store)
        if f is None:
            self.display = False
            self._cached = None
            return
        nxt, ratio = self._lookup(f)
        self.update(focus_card(f, nxt, ratio, now))
        self.display = True
