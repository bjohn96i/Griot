"""griot-tasks: the left pane. Vault tasks as status-grouped two-line cards."""
import shlex
import subprocess
from datetime import date, datetime
from pathlib import Path
from typing import Callable

from rich.text import Text
from textual.app import App, ComposeResult
from textual.widgets import OptionList, Static
from textual.widgets.option_list import Option

from griot import sound, theme
from griot.config import Config, load_config
from griot.tasks.heat import heat, heat_bar, is_do_or_die, mismatch
from griot.tasks.model import TaskNote
from griot.tasks.needs import Needs, build_needs
from griot.tasks.scanner import dir_signature, scan
from griot.tasks.writer import cycle_priority, touch
from griot.threads import estimates, focus, opens, park, selection
from griot.threads.model import Call, Thread, build, is_open, resolve as resolve_map, steps_done_since
from griot.threads.resume import last_trail, trail_prompt

# Task-list filters: (label, predicate). "Open" is the default working set —
# everything except completed/cancelled work, so Done tasks don't bury the
# live list. Named "Open" (not "Active") to avoid colliding with the literal
# "Active" frontmatter status, which appears as its own group header.
# One 'f' press steps through to Done, then All.
_DONE_LIKE = {"Done", "Cancelled"}
FILTERS: list[tuple[str, Callable[["TaskNote"], bool]]] = [
    ("Open", lambda n: n.status not in _DONE_LIKE),
    ("In Progress", lambda n: n.status == "In Progress"),
    ("To Do", lambda n: n.status == "To Do"),
    ("Done", lambda n: n.status == "Done"),
    ("All", lambda n: True),
]

# Order status groups appear in the list; unknown statuses trail, alphabetical.
_STATUS_ORDER = ["In Progress", "To Do", "Active", "Backlog", "Paused",
                 "Done", "Cancelled"]

_HDR_PREFIX = "__hdr__:"
_CALL_PREFIX = "__call__"   # __call__<n>:<path>; a thread can have several calls


def _default_tmux_runner(cmd: list[str]) -> None:
    subprocess.run(cmd, check=False, capture_output=True)


def _default_opener(url: str) -> None:
    subprocess.run(["open", url], check=False, capture_output=True)


class TasksApp(App):
    CSS_PATH = theme.TCSS_PATH
    BINDINGS = [
        ("j", "cursor_down", "Down"),
        ("k", "cursor_up", "Up"),
        ("o", "open_note", "Open tab"),
        ("c", "claude_task", "Claude"),
        ("J", "open_jira", "Jira"),
        ("t", "touch", "Touch"),
        ("p", "priority", "Priority"),
        ("x", "park", "Park"),
        ("z", "unfocus", "Unfocus"),
        ("f", "filter", "Filter"),
        ("r", "rescan", "Rescan"),
    ]
    # Enter and mouse click are handled via OptionList.OptionSelected → detail.

    def __init__(
        self,
        config: Config | None = None,
        tmux_runner: Callable[[list[str]], None] | None = None,
        opener: Callable[[str], None] | None = None,
        opens_store: Path = opens.DEFAULT_STORE,
        selection_store: Path = selection.DEFAULT,
        focus_store: Path = focus.DEFAULT,
    ) -> None:
        # The palette must be live BEFORE App.__init__: that is where Textual
        # reads CSS_PATH and freezes $bg/$panel/$border through
        # get_css_variables(). Activating afterwards leaves every CSS-driven
        # surface painted in the default theme.
        cfg = config or load_config()
        theme.activate_from_config(cfg)
        super().__init__()
        self.config = cfg
        self.sound_cfg = sound.resolve(theme.default_sound(), self.config.sound)
        self.tmux = tmux_runner or _default_tmux_runner
        self.opener = opener or _default_opener
        self.notes: list[TaskNote] = []
        self.map_cfg = resolve_map(cfg.map, cfg.projects_dir, cfg.vault_path, cfg.tasks_dir)
        self.opens_store = opens_store
        self.selection_store = selection_store
        self.focus_store = focus_store
        self._shared: Path | None = None   # last selection written or adopted, so the panes don't ping-pong
        self._view_changed = False
        self._day = date.today()   # a new day can wake parked threads even if no file changed
        # filter_idx -1 is the needs view; it only exists when the map is enabled
        self.filter_idx = -1 if self.map_cfg["enabled"] else 0
        self._sig: tuple = ()

    def get_css_variables(self) -> dict[str, str]:
        return {**super().get_css_variables(), **theme.css_variables()}

    def on_unmount(self) -> None:
        sound.shutdown()

    def compose(self) -> ComposeResult:
        yield Static(id="tasks-header", classes="panel-title")
        yield OptionList(id="task-list")
        yield Static(id="footer-hint")

    def on_mount(self) -> None:
        # This pane is a separate process from the status pane (bin/griot
        # send-keys into two tmux panes), so it needs its own engine or
        # sound.disk_write() on a vault write is a no-op. Ambient sound stays with
        # the status pane: no whir, no seek, and ticker=False so the idle tick
        # is not fired twice.
        sound.install({**self.sound_cfg, "whir": False, "seek": False}, ticker=False)
        # Hold direct references: query_one() resolves against the ACTIVE
        # screen, so timer-driven rescans would fail while the detail
        # overlay is pushed.
        self._list = self.query_one(OptionList)
        self._header = self.query_one("#tasks-header", Static)
        self._footer = self.query_one("#footer-hint", Static)
        self._list.focus()
        self._rescan(audible=True)   # startup reads every note
        self.set_interval(5.0, self._poll)
        if self.map_cfg["enabled"]:
            self.set_interval(1.0, self._sync_selection)

    # --- selection shared with the map pane ---

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        oid = event.option.id
        if not self.map_cfg["enabled"] or not oid or oid.startswith((_HDR_PREFIX, _CALL_PREFIX)):
            return
        path = Path(oid)
        if path != self._shared:
            self._shared = path
            try:
                selection.write(path, self.selection_store)
            except OSError:
                pass

    def _sync_selection(self) -> None:
        chosen = selection.read(self.selection_store)
        if chosen is None or chosen == self._shared:
            return
        try:
            idx = self._list.get_option_index(str(chosen))
        except Exception:
            return                      # not in this view, or no such thread
        self._shared = chosen
        self._list.highlighted = idx

    # --- data ---

    def _poll(self) -> None:
        sig = dir_signature(self.config.tasks_path)
        if sig != self._sig or date.today() != self._day:
            self._rescan()

    @staticmethod
    def _heat_style(h: float) -> str:
        """Bar brightness fades with the heat itself."""
        if h > 0.6:
            return theme.ACCENT_BRIGHT
        if h > 0.25:
            return theme.ACCENT
        if h > 0.05:
            return theme.MUTED
        return theme.BORDER

    @staticmethod
    def _priority_style(priority: int) -> str:
        if priority <= 2:
            return f"bold {theme.ACCENT_BRIGHT}"
        if priority == 3:
            return theme.TEXT
        return theme.MUTED

    def _card(self, n: TaskNote, today: date) -> Text:
        """Two-line card: title on top, dim metadata (P · heat · age) below."""
        if n.parse_error:
            t = Text()
            t.append("✗ ", style=theme.ERR)
            t.append(f"{n.title}\n", style=theme.MUTED)
            t.append("   parse error", style=theme.ERR)
            return t
        h = heat(n.progress_date, today)
        mark = mismatch(n.priority, h)
        glyph, gstyle = {
            "neglected": ("⚠ ", f"bold {theme.ACCENT_BRIGHT}"),
            "distraction": ("≈ ", theme.MUTED),
        }.get(mark, ("  ", theme.TEXT))
        days = (today - n.progress_date).days if n.progress_date else None
        t = Text()
        t.append(glyph, style=gstyle)
        t.append(f"{n.title}\n", style=theme.TEXT)
        t.append("   ")
        t.append(f"P{n.priority}", style=self._priority_style(n.priority))
        t.append(" · ", style=theme.MUTED)
        t.append(heat_bar(h), style=self._heat_style(h))
        t.append(" · ", style=theme.MUTED)
        t.append(f"{days}d" if days is not None else "—", style=theme.MUTED)
        if is_do_or_die(n, today):
            t.append("  ☠ DoD", style=f"bold {theme.ERR}")
        return t

    @staticmethod
    def _header_line(status: str) -> Text:
        rule = "─" * max(0, 20 - len(status))
        return Text(f"── {status} {rule}", style=f"bold {theme.ACCENT}")

    def _rescan(self, audible: bool = False) -> None:
        if audible:
            sound.disk_read()
        today = date.today()
        self._day = today
        current = self._current()
        selected_path = self._highlighted_id() if current else None
        # a view change keeps the selected task if it is still there, else starts at the top
        old_idx = None if self._view_changed else self._list.highlighted
        self._view_changed = False
        self._sig = dir_signature(self.config.tasks_path)
        all_notes = scan(self.config.tasks_path, today)
        if self.map_cfg["enabled"] and park.wake(all_notes, today, datetime.now()):
            sound.disk_write()   # woke parked threads: the drive works
            self._sig = dir_signature(self.config.tasks_path)
            all_notes = scan(self.config.tasks_path, today)
        lst = self._list
        lst.clear_options()
        if self.filter_idx == -1:
            self.notes, options = self._needs_view(all_notes, today)
            for opt in options:
                lst.add_option(opt)
            filter_label = "Needs"
        else:
            filter_label, predicate = FILTERS[self.filter_idx]
            self.notes = [n for n in all_notes if predicate(n)]

            groups: dict[str, list[TaskNote]] = {}
            for n in self.notes:
                groups.setdefault(n.status, []).append(n)
            ordered = ([s for s in _STATUS_ORDER if s in groups]
                       + sorted(s for s in groups if s not in _STATUS_ORDER))
            show_headers = len(groups) > 1
            for status in ordered:
                if show_headers:
                    lst.add_option(Option(self._header_line(status),
                                          id=f"{_HDR_PREFIX}{status}", disabled=True))
                for n in groups[status]:
                    lst.add_option(Option(self._card(n, today), id=str(n.path)))

        dod = sum(1 for n in self.notes if is_do_or_die(n, today))
        header = Text.assemble(
            (" ◆ ", f"bold {theme.ACCENT}"),
            (("NEEDS" if self.filter_idx == -1 else "TASKS") + " ", f"bold {theme.ACCENT}"),
            (f"{filter_label} " if self.filter_idx != -1 else "", theme.ACCENT_BRIGHT),
            (f"{len(self.notes)}", theme.MUTED),
        )
        if dod:
            header.append(f"  ☠ DoD {dod}", style=f"bold {theme.ERR}")
        self._header.update(header)
        vault_ok = self.config.tasks_path.is_dir()
        hint = "" if vault_ok else "vault not found — check iCloud sync"
        self._footer.update(
            Text(hint or (" ⏎ view · o tab · c claude · J jira · t touch · p pri · f filter"
                          + (" · x park · z unfocus" if self.map_cfg["enabled"] else "")),
                 style=theme.MUTED)
        )

        self._restore_highlight(selected_path, old_idx)

    def _highlighted_id(self) -> str | None:
        lst = self._list
        if lst.highlighted is None:
            return None
        try:
            return lst.get_option_at_index(lst.highlighted).id
        except Exception:
            return None

    def thread_for(self, note: TaskNote) -> Thread:
        return build(note, projects_path=self.map_cfg["projects_path"],
                     tasks_path=self.config.tasks_path)

    def _thread_card(self, t: Thread, today: date, circling: bool) -> Text:
        card = self._card(t.note, today)
        if circling:
            card.append("  ↻", style=theme.MUTED)
        if t.next:
            card.append(f"\n   {t.next}", style=theme.TEXT)
            if t.next_minutes:
                card.append(f" · {t.next_minutes} min", style=theme.MUTED)
        return card

    def _call_card(self, t: Thread, c: Call) -> Text:
        card = Text()
        card.append(f"? {c.question}", style=f"bold {theme.ACCENT_BRIGHT}")
        others = [o for o in c.options if o != c.suggest]
        card.append("\n   ")
        if c.suggest:
            card.append(f"▸ {c.suggest}", style=theme.ACCENT)
            if others:
                card.append(" · ", style=theme.MUTED)
        card.append(" / ".join(others), style=theme.TEXT)
        card.append(f"\n   {t.note.title}", style=theme.MUTED)
        return card

    def _needs_view(self, all_notes: list[TaskNote], today: date) -> tuple[list[TaskNote], list[Option]]:
        threads = [self.thread_for(n) for n in all_notes if not n.parse_error]
        needs: Needs = build_needs(threads, today, datetime.now(), self.opens_store)
        collapsed = self._focus_view(threads, needs, today)
        if collapsed:
            return collapsed
        sections = [
            ("Two bites", [t for t in (needs.urgent, needs.interesting) if t]),
            ("You owe", list(needs.owed)),
            ("Since yesterday", list(needs.changed)),
        ]
        shown: list[TaskNote] = []
        options: list[Option] = []
        for label, ts in sections:
            if not ts:
                continue
            options.append(Option(self._header_line(label), id=f"{_HDR_PREFIX}{label}", disabled=True))
            for t in ts:
                shown.append(t.note)
                options.append(Option(self._thread_card(t, today, t.note.path in needs.circling),
                                      id=str(t.note.path)))
        if needs.calls:
            options.append(Option(self._header_line("Your calls"),
                                  id=f"{_HDR_PREFIX}Your calls", disabled=True))
            for i, (t, c) in enumerate(needs.calls):
                if t.note not in shown:
                    shown.append(t.note)
                options.append(Option(self._call_card(t, c), id=f"{_CALL_PREFIX}{i}:{t.note.path}"))
        meter = Text.assemble(self._header_line("Today"), "  ",
                              ("▮" * min(needs.today_steps, 10), theme.ACCENT_BRIGHT),
                              (f" {needs.today_steps}", theme.MUTED))
        options.append(Option(meter, id=f"{_HDR_PREFIX}Today", disabled=True))
        return shown, options

    def _focus_view(self, threads: list[Thread], needs: Needs, today: date):
        """With a live focus the list is just that thread and a count of the rest.
        A focus on a thread that is gone, parked or finished is ended."""
        f = focus.read(datetime.now(), self.focus_store)
        if f is None:
            return None
        t = next((t for t in threads if t.note.path == f.path), None)
        if t is None or t.state not in ("Moving", "Waiting"):
            focus.stop(self.focus_store)
            return None
        others = [o for o in threads if o is not t and is_open(o)]
        changed = sum(1 for o in needs.changed if o is not t)
        summary = Text(f" +{len(others)} threads · {changed} changed", style=theme.MUTED)
        return [t.note], [
            Option(self._header_line("Focus"), id=f"{_HDR_PREFIX}Focus", disabled=True),
            Option(self._thread_card(t, today, t.note.path in needs.circling), id=str(t.note.path)),
            Option(summary, id=f"{_HDR_PREFIX}Rest", disabled=True),
        ]

    def action_unfocus(self) -> None:
        if self.map_cfg["enabled"]:
            focus.stop(self.focus_store)
            self._rescan()

    def _restore_highlight(self, path: str | None, old_idx: int | None = None) -> None:
        lst = self._list
        ids = [lst.get_option_at_index(i).id for i in range(lst.option_count)]
        if path is not None and path in ids:
            lst.highlighted = ids.index(path)
            return
        selectable = [i for i, oid in enumerate(ids) if oid and not oid.startswith(_HDR_PREFIX)]
        if not selectable:
            return
        # the row went away: land on the nearest selectable row to where it was
        want = 0 if old_idx is None else old_idx
        lst.highlighted = min(selectable, key=lambda i: (abs(i - want), i))

    def _note_for_id(self, oid: str | None) -> TaskNote | None:
        if not oid or oid.startswith(_HDR_PREFIX):
            return None
        if oid.startswith(_CALL_PREFIX):
            oid = oid.split(":", 1)[1]
        return next((n for n in self.notes if str(n.path) == oid), None)

    def _current(self) -> TaskNote | None:
        lst = getattr(self, "_list", None)
        if lst is None or lst.highlighted is None:
            return None
        try:
            oid = lst.get_option_at_index(lst.highlighted).id
        except Exception:
            return None
        return self._note_for_id(oid)

    # --- navigation ---

    def action_cursor_down(self) -> None:
        self._list.action_cursor_down()

    def action_cursor_up(self) -> None:
        self._list.action_cursor_up()

    # Enter or mouse click on a task → detail overlay.
    def on_option_list_option_selected(
        self, event: OptionList.OptionSelected
    ) -> None:
        note = self._note_for_id(event.option.id)
        if note and not note.parse_error:
            from griot.tasks.detail import TaskDetailScreen

            sound.disk_read()   # detail.note_body() read_text()s the note
            if self.map_cfg["enabled"]:
                try:
                    opens.record(note.path, datetime.now(), self.opens_store)
                except OSError:
                    pass   # a read-only cache dir must not stop you opening a task
                self._rescan()
            self.push_screen(TaskDetailScreen(note))

    # --- note operations (shared by list actions and the detail overlay) ---

    def open_note_tab(self, note: TaskNote) -> None:
        self.tmux([
            "tmux", "-L", "griot", "new-window", "-t", "griot-center",
            "-n", note.title[:18],
            f"griot-view {shlex.quote(str(note.path))}",
        ])

    def is_circling(self, note: TaskNote) -> bool:
        now = datetime.now()
        done = steps_done_since(self.thread_for(note), 7, now)
        return opens.is_circling(note.path, done, now, self.opens_store)

    def split_next_in_claude(self, note: TaskNote) -> None:
        self.open_note_in_claude(note, task=(
            "I keep opening this without finishing a step. Propose a much smaller "
            "first step (under 10 minutes) and update Next in the note."))

    def open_note_in_claude(self, note: TaskNote, task: str | None = None) -> None:
        """New center tab: a Claude Code session primed to work on this task,
        with both the vault (task context) and the repos dir (code edits)
        granted via --add-dir. The prompt comes first so the variadic
        --add-dir at the end can't swallow it."""
        prompt = (
            f"Read the task note at {note.path} and help me work on it. "
            + (task or "Start by summarizing the task and proposing a plan.")
        )
        if self.map_cfg["enabled"]:
            from griot.tasks.detail import note_body

            trail = last_trail(note_body(note.path))
            if trail:
                prompt = f"{trail_prompt(trail)} {prompt}"
        claude_cmd = (
            f"claude {shlex.quote(prompt)}"
            f" --add-dir {shlex.quote(str(self.config.vault_path))}"
            f" --add-dir {shlex.quote(str(self.config.repos_dir))}"
        )
        self.tmux([
            "tmux", "-L", "griot", "new-window", "-t", "griot-center",
            "-c", str(self.config.claude_default_dir),
            "-n", note.title[:18],
            claude_cmd,
        ])
        if self.map_cfg["enabled"]:
            self._start_focus(note)

    def _start_focus(self, note: TaskNote) -> None:
        now = datetime.now()
        minutes = estimates.target(self.thread_for(note).next_minutes,
                                   estimates.ratio(estimates.collect(self.config.tasks_path)))
        try:
            focus.start(note.path, note.title, minutes, now, self.focus_store)
        except OSError:
            return
        self._rescan()

    def park_note(self, note: TaskNote) -> None:
        """Popup to park or kill. tmux display-popup blocks until it closes; the 5s poll
        then picks up the note change."""
        if not self.map_cfg["enabled"] or note.parse_error:
            return
        script = theme.REPO_ROOT / "bin" / "griot-park"
        self.tmux(["tmux", "display-popup", "-E", "-w", "60%", "-h", "50%",
                   f"{shlex.quote(str(script))} {shlex.quote(str(note.path))}"])

    def touch_note(self, note: TaskNote) -> None:
        if not note.parse_error:
            touch(note.path, date.today())
            sound.disk_write()   # the drive works when the disk is actually written
            self._rescan()

    def cycle_note_priority(self, note: TaskNote) -> None:
        if not note.parse_error:
            cycle_priority(note.path, note.priority)
            sound.disk_write()
            self._rescan()

    def open_jira(self, note: TaskNote) -> None:
        from griot.tasks.model import jira_urls

        for url in jira_urls(note.jira, self.config.jira_base_url):
            self.opener(url)

    # --- actions ---

    def action_open_note(self) -> None:
        note = self._current()
        if note:
            self.open_note_tab(note)

    def action_claude_task(self) -> None:
        note = self._current()
        if note and not note.parse_error:
            self.open_note_in_claude(note)

    def action_open_jira(self) -> None:
        note = self._current()
        if note:
            self.open_jira(note)

    def action_touch(self) -> None:
        note = self._current()
        if note:
            self.touch_note(note)

    def action_park(self) -> None:
        note = self._current()
        if note:
            self.park_note(note)

    def action_priority(self) -> None:
        note = self._current()
        if note:
            self.cycle_note_priority(note)

    def action_filter(self) -> None:
        idx = self.filter_idx + 1
        if idx >= len(FILTERS):
            idx = -1 if self.map_cfg["enabled"] else 0
        self.filter_idx = idx
        self._view_changed = True
        self._rescan()

    def action_rescan(self) -> None:
        self._rescan(audible=True)


def main() -> None:
    TasksApp().run()


if __name__ == "__main__":
    main()
