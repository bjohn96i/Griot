"""Task detail overlay: full note view rendered inside the left pane."""
from datetime import date
from pathlib import Path

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.screen import Screen
from textual.widgets import Markdown, Static

from griot import theme
from griot.tasks.heat import heat, heat_bar
from griot.tasks.model import TaskNote, parse_task, split_frontmatter
from griot.threads.model import Thread
from griot.threads.resume import Trail, last_trail


def note_body(path: Path) -> str:
    """The note's markdown body — everything after the frontmatter block."""
    try:
        text = path.read_text()
    except (OSError, UnicodeDecodeError):
        return "*could not read note*"
    if split_frontmatter(text) is None:
        return text
    lines = text.splitlines(keepends=True)
    close = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    return "".join(lines[close + 1:])


def resume_card(t: Thread, trail: Trail | None, circling: bool) -> Text | None:
    """Where you left off, then steps, then Next. None when there is nothing to show."""
    card = Text()
    if trail:
        card.append(" Where you left off", style=f"bold {theme.ACCENT}")
        if trail.when:
            card.append(f"  {trail.when:%Y-%m-%d %H:%M}", style=theme.MUTED)
            if trail.minutes:
                card.append(f" · {trail.minutes} min", style=theme.MUTED)
        card.append("\n")
        for item in trail.trail:
            card.append(f"   · {item}\n", style=theme.TEXT)
        if trail.need:
            card.append(f"   need: {trail.need}\n", style=theme.MUTED)
    for step in t.steps:
        card.append(f" {'✓' if step.done else '·'} {step.name}\n",
                    style=theme.MUTED if step.done else theme.TEXT)
    for c in t.calls:
        card.append(f" ? {c.question}", style=f"bold {theme.ACCENT_BRIGHT}")
        for o in c.options:
            card.append("  ▸" if o == c.suggest else "  ·", style=theme.ACCENT if o == c.suggest else theme.MUTED)
            card.append(f" {o}", style=theme.TEXT)
        card.append("\n")
    if t.next:
        card.append(f" Next  {t.next}", style=f"bold {theme.ACCENT_BRIGHT}")
        if t.next_minutes:
            card.append(f" · {t.next_minutes} min", style=theme.MUTED)
        card.append("\n")
    if circling:
        card.append(" ↻ you keep coming back to this — s splits the next step\n",
                    style=theme.MUTED)
    card.rstrip()
    return card if card.plain.strip() else None


class TaskDetailScreen(Screen):
    BINDINGS = [
        Binding("escape", "close", "Back"),
        ("q", "close", "Back"),
        ("o", "open_center", "Open tab"),
        ("c", "open_claude", "Claude"),
        ("J", "open_jira", "Jira"),
        ("t", "touch", "Touch"),
        ("p", "priority", "Priority"),
        ("s", "split", "Split"),
        ("x", "park", "Park"),
    ]

    def __init__(self, note: TaskNote) -> None:
        super().__init__()
        self.note = note

    def compose(self) -> ComposeResult:
        yield Static(id="detail-title", classes="detail-title")
        yield Static(id="detail-chips", classes="detail-chips")
        yield Static(id="detail-resume", classes="detail-resume")
        with VerticalScroll(id="detail-scroll"):
            yield Markdown(note_body(self.note.path), id="detail-body")
        yield Static(
            Text(" esc back · o open tab · c claude · t touch · p priority",
                 style=theme.MUTED),
            classes="detail-footer",
        )

    def on_mount(self) -> None:
        self._refresh_meta()

    def _refresh_meta(self) -> None:
        n = parse_task(self.note.path)
        self.note = n
        self.query_one("#detail-title", Static).update(
            Text(f" {n.title}", style=f"bold {theme.ACCENT}")
        )
        h = heat(n.progress_date, date.today())
        pri_style = f"bold {theme.ACCENT_BRIGHT}" if n.priority <= 2 else theme.MUTED
        chips = Text(" ")
        chips.append(f" {n.status} ", style=f"{theme.BG} on {theme.ACCENT}")
        chips.append("  ")
        chips.append(f"P{n.priority}", style=pri_style)
        chips.append("  ")
        chips.append(heat_bar(h), style=theme.ACCENT)
        chips.append("  ")
        chips.append(
            n.progress_date.isoformat() if n.progress_date else "no progress date",
            style=theme.MUTED,
        )
        self.query_one("#detail-chips", Static).update(chips)
        self._refresh_resume()

    def _refresh_resume(self) -> None:
        card = None
        if self.app.map_cfg["enabled"]:
            trail = last_trail(note_body(self.note.path))
            card = resume_card(self.app.thread_for(self.note), trail,
                               self.app.is_circling(self.note))
        resume = self.query_one("#detail-resume", Static)
        resume.update(card or "")
        resume.display = card is not None

    def action_park(self) -> None:
        self.app.park_note(self.note)

    def action_split(self) -> None:
        if self.app.map_cfg["enabled"] and self.app.is_circling(self.note):
            self.app.split_next_in_claude(self.note)

    def action_close(self) -> None:
        self.app.pop_screen()

    def action_open_center(self) -> None:
        self.app.open_note_tab(self.note)

    def action_open_claude(self) -> None:
        self.app.open_note_in_claude(self.note)

    def action_open_jira(self) -> None:
        self.app.open_jira(self.note)

    def action_touch(self) -> None:
        self.app.touch_note(self.note)
        self._refresh_meta()

    def action_priority(self) -> None:
        self.app.cycle_note_priority(self.note)
        self._refresh_meta()
