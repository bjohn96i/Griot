"""The thread map as its own Textual app, for a tmux window in the centre session.

Static between data changes: it redraws when the tasks directory changes, the
selection changes or the pane resizes, never on a clock.
"""
import time
from datetime import date, datetime
from pathlib import Path

from rich.text import Text
from textual.app import App, ComposeResult
from textual.widgets import Static

from griot import sound, theme
from griot.config import Config, load_config
from griot.tasks.detail import resume_card
from griot.tasks.scanner import dir_signature, scan
from griot.threads import opens, rewards, scene, selection
from griot.threads.model import Thread, build, rings, resolve as resolve_map, steps_done_since
from griot.threads.resume import last_trail


class MapApp(App):
    CSS_PATH = theme.TCSS_PATH
    CSS = "#map { height: 1fr; } #map-card { height: auto; max-height: 14; }"
    BINDINGS = [("q", "quit", "Quit"), ("enter", "card", "Card"), ("escape", "hide_card", "Back"),
                ("w", "week", "Week")]
    FX_INTERVAL = 1 / 12   # the only clock: it exists for DURATION seconds after a reward

    def __init__(self, config: Config | None = None, store: Path = selection.DEFAULT,
                 opens_store: Path = opens.DEFAULT_STORE) -> None:
        cfg = config or load_config()
        theme.activate_from_config(cfg)
        super().__init__()
        self.config = cfg
        self.store = store
        self.opens_store = opens_store
        self.map_cfg = resolve_map(cfg.map, cfg.projects_dir, cfg.vault_path, cfg.tasks_dir)
        self.threads: list[Thread] = []
        self.ring_projects: list[Path] = []
        self.points: list[scene.Point] = []
        self.selected: Path | None = None
        self._sig: tuple = ()
        self._day = date.today()
        self._prev: list[Thread] | None = None   # last load, for reward detection
        self.effects: list[scene.Effect] = []
        self._fx_timer = None
        self._clock = time.monotonic
        self.view = "map"

    def get_css_variables(self) -> dict[str, str]:
        return {**super().get_css_variables(), **theme.css_variables()}

    def compose(self) -> ComposeResult:
        yield Static(id="map")
        yield Static(id="map-card", classes="detail-resume")

    def on_mount(self) -> None:
        self._map = self.query_one("#map", Static)
        self._card = self.query_one("#map-card", Static)
        self._card.display = False
        if not self.map_cfg["enabled"]:
            self._map.update(Text("The map is off: set enabled = true under [map] in config.toml.",
                                  style=theme.MUTED))
            return
        sound_cfg = sound.resolve(theme.default_sound(), self.config.sound)
        if sound_cfg["enabled"]:   # no engine, and no hook params written, unless asked for
            sound.install({**sound_cfg, "whir": False, "seek": False}, ticker=False)
        self._reload()
        self._adopt_selection()
        self.call_after_refresh(self._redraw)   # the widget has no size until laid out
        self.set_interval(2.0, self._poll)

    def on_unmount(self) -> None:
        sound.shutdown()

    def on_resize(self, event) -> None:
        if self.map_cfg["enabled"] and hasattr(self, "_map"):
            self._redraw()

    # --- data ---

    def _reload(self) -> None:
        today = date.today()
        self._day = today
        self._sig = dir_signature(self.config.tasks_path)
        notes = [n for n in scan(self.config.tasks_path, today) if not n.parse_error]
        self.threads = [build(n, projects_path=self.map_cfg["projects_path"],
                              tasks_path=self.config.tasks_path) for n in notes]
        self.ring_projects = rings(self.threads, self.map_cfg["pin"])
        if self._prev is not None:     # the first load is not news
            self._reward(rewards.diff(self._prev, self.threads))
        self._prev = self.threads

    def _reward(self, found: list[rewards.Reward]) -> None:
        for r in found:
            self.notify(f"{rewards.TOAST[r.kind]} · {r.title}", timeout=4)
            sound.ping(rewards.PING[r.kind])
            p = next((p for p in self.points if p.path == r.path), None)   # where it was drawn
            if p is not None:
                self.effects.append(scene.Effect(r.kind, r.path, p.x, p.y, self._clock()))
        if self.effects and self._fx_timer is None:
            self._fx_timer = self.set_interval(self.FX_INTERVAL, self._tick_fx)

    def _tick_fx(self) -> None:
        now = self._clock()
        self.effects = [e for e in self.effects if now - e.born < scene.DURATION]
        if not self.effects and self._fx_timer is not None:
            self._fx_timer.stop()
            self._fx_timer = None
        self._redraw()

    def _adopt_selection(self) -> bool:
        """Take the selection another pane wrote, if it names a thread we have."""
        chosen = selection.read(self.store)
        known = {t.note.path for t in self.threads}
        if chosen in known and chosen != self.selected:
            self.selected = chosen
            return True
        return False

    def _poll(self) -> None:
        changed = False
        if dir_signature(self.config.tasks_path) != self._sig or date.today() != self._day:
            self._reload()
            changed = True
        changed = self._adopt_selection() or changed
        if changed:
            self._redraw()

    def _redraw(self) -> None:
        size = self._map.size
        if size.width < 1 or size.height < 1:
            return
        if self.view == "week":
            self._map.update(scene.constellation(self.threads, date.today(), size.width,
                                                 size.height, theme.PALETTE))
            return
        snap = opens.snapshot(self.opens_store)
        canvas, self.points = scene.draw(self.threads, self.ring_projects, size.width, size.height,
                                         self.selected, date.today(), seen=lambda p: opens.seen(p, snap),
                                         effects=self.effects, now=self._clock())
        self._map.update(scene.render(canvas, self.points, self.threads, self.selected, theme.PALETTE))
        if self._card.display:
            self._show_card()

    # --- input ---

    def on_click(self, event) -> None:
        if (event.widget is not getattr(self, "_map", None) or not self.map_cfg["enabled"]
                or self.view != "map"):
            return
        path = scene.hit(self.points, event.x, event.y)
        if path is not None and path != self.selected:
            self.selected = path
            selection.write(path, self.store)
            self._redraw()

    def _thread(self) -> Thread | None:
        return next((t for t in self.threads if t.note.path == self.selected), None)

    def _show_card(self) -> None:
        t = self._thread()
        if t is None:
            self._card.display = False
            return
        try:
            text = t.note.path.read_text()
        except (OSError, UnicodeDecodeError):
            text = ""
        now = datetime.now()
        circling = opens.is_circling(t.note.path, steps_done_since(t, 7, now), now, self.opens_store)
        body = resume_card(t, last_trail(text), circling)
        card = Text(t.note.title + "\n", style=f"bold {theme.TEXT}")
        if body:
            card.append_text(body)
        self._card.update(card)
        self._card.display = True

    def action_week(self) -> None:
        if not self.map_cfg["enabled"]:
            return
        self.view = "map" if self.view == "week" else "week"
        self._card.display = False
        self._redraw()

    def action_card(self) -> None:
        if self.view != "map" or self._thread() is None:
            return
        try:
            opens.record(self.selected, datetime.now(), self.opens_store)
        except OSError:
            pass
        self._show_card()

    def action_hide_card(self) -> None:
        self._card.display = False
        if self.view == "week":
            self.view = "map"
            self._redraw()


def main() -> None:
    MapApp().run()


if __name__ == "__main__":
    main()
