from datetime import date, datetime
from pathlib import Path

import pytest

from griot.config import Config
from griot.tasks.app import TasksApp
from griot.status.app import StatusApp
from griot.status.sources import Status


def _cfg(tmp_path) -> Config:
    return Config(
        vault_path=tmp_path,
        tasks_dir="Tasks",
        claude_default_dir=tmp_path,
        redis_tunnel_port=36379,
        latitude=0.0,
        longitude=0.0,
        left_percent=20,
        right_percent=16,
        repos_dir=tmp_path / "repos",
        startup_prompt="/griot:brief",
        commands={},
        jira_base_url="https://your-org.atlassian.net/browse",
    )


def _task(dirp, name, priority=3, progress=None, status="To Do"):
    dirp.mkdir(exist_ok=True)
    fm = [f"Status: {status}", f"Priority: {priority}"]
    if progress:
        fm.append(f"Last Progress: {progress}")
    (dirp / name).write_text("---\n" + "\n".join(fm) + "\n---\nbody\n")


def _option_prompts(app) -> list[str]:
    lst = app.query_one("#task-list")
    return [str(lst.get_option_at_index(i).prompt) for i in range(lst.option_count)]


async def test_mounts_and_lists_tasks(tmp_path):
    _task(tmp_path / "Tasks", "Alpha.md", priority=1)
    _task(tmp_path / "Tasks", "Beta.md", priority=5)
    app = TasksApp(config=_cfg(tmp_path), tmux_runner=lambda cmd: None)
    async with app.run_test() as pilot:
        assert len(app.notes) == 2
        assert app.query_one("#task-list").option_count >= 2


async def test_grouped_two_line_cards(tmp_path):
    _task(tmp_path / "Tasks", "Doing.md", priority=1, status="In Progress",
          progress="2026-09-01")
    _task(tmp_path / "Tasks", "Todo.md", priority=2, status="To Do")
    app = TasksApp(config=_cfg(tmp_path), tmux_runner=lambda cmd: None)
    async with app.run_test() as pilot:
        prompts = _option_prompts(app)
        # group headers present (Active view spans two statuses)
        assert any("In Progress" in p and "──" in p for p in prompts)
        assert any("To Do" in p and "──" in p for p in prompts)
        # each task card is two lines: full title + a metadata line (P · heat · age)
        card = next(p for p in prompts if "Doing" in p)
        assert "\n" in card
        meta = card.splitlines()[1]
        assert "Doing" in card and "P1" in meta and "d" in meta


async def test_enter_opens_detail_overlay(tmp_path):
    from griot.tasks.detail import TaskDetailScreen

    _task(tmp_path / "Tasks", "Alpha.md")
    app = TasksApp(config=_cfg(tmp_path), tmux_runner=lambda cmd: None)
    async with app.run_test() as pilot:
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, TaskDetailScreen)
        assert app.screen.note.title == "Alpha"


async def test_o_opens_note_in_center_tab(tmp_path):
    _task(tmp_path / "Tasks", "Alpha.md")
    calls: list[list[str]] = []
    app = TasksApp(config=_cfg(tmp_path), tmux_runner=calls.append)
    async with app.run_test() as pilot:
        await pilot.press("o")
    assert calls, "o should invoke tmux"
    cmd = calls[0]
    assert cmd[:6] == ["tmux", "-L", "griot", "new-window", "-t", "griot-center"]
    assert "griot-view" in cmd[-1]
    assert "Alpha.md" in cmd[-1]


async def test_touch_updates_last_progress(tmp_path):
    _task(tmp_path / "Tasks", "Alpha.md")
    app = TasksApp(config=_cfg(tmp_path), tmux_runner=lambda cmd: None)
    async with app.run_test() as pilot:
        await pilot.press("t")
    text = (tmp_path / "Tasks" / "Alpha.md").read_text()
    assert f"Last Progress: {date.today().isoformat()}" in text


async def test_priority_cycle_writes_frontmatter(tmp_path):
    _task(tmp_path / "Tasks", "Alpha.md", priority=1)
    app = TasksApp(config=_cfg(tmp_path), tmux_runner=lambda cmd: None)
    async with app.run_test() as pilot:
        await pilot.press("p")
    assert "Priority: 2" in (tmp_path / "Tasks" / "Alpha.md").read_text()


async def test_priority_cycle_tracks_note_across_rescan_reorder(tmp_path):
    # Alpha starts at priority 1 (row 0, cursor default). Beta starts at
    # priority 2 with full heat (Last Progress = today), so on the priority
    # tie created by Alpha's first cycle (1 -> 2), Beta's higher heat sorts
    # it ahead of Alpha, swapping their row order. If the cursor row isn't
    # re-anchored to the selected note's identity after _rescan(), the
    # second "p" press will hit whatever now sits at the stale row index
    # (Beta) instead of continuing to act on Alpha.
    _task(tmp_path / "Tasks", "Alpha.md", priority=1)
    _task(
        tmp_path / "Tasks",
        "Beta.md",
        priority=2,
        progress=date.today().isoformat(),
    )
    app = TasksApp(config=_cfg(tmp_path), tmux_runner=lambda cmd: None)
    async with app.run_test() as pilot:
        await pilot.press("p")
        await pilot.press("p")
    alpha_text = (tmp_path / "Tasks" / "Alpha.md").read_text()
    beta_text = (tmp_path / "Tasks" / "Beta.md").read_text()
    assert "Priority: 3" in alpha_text
    assert "Priority: 2" in beta_text


async def test_filter_cycles(tmp_path):
    _task(tmp_path / "Tasks", "Doing.md", status="In Progress")
    _task(tmp_path / "Tasks", "Todo.md", status="To Do")
    _task(tmp_path / "Tasks", "Finished.md", status="Done")
    _task(tmp_path / "Tasks", "Killed.md", status="Cancelled")
    app = TasksApp(config=_cfg(tmp_path), tmux_runner=lambda cmd: None)
    async with app.run_test() as pilot:
        # default = Active: hides Done and Cancelled
        assert len(app.notes) == 2
        await pilot.press("f")  # -> In Progress
        assert len(app.notes) == 1
        await pilot.press("f")  # -> To Do
        assert len(app.notes) == 1
        await pilot.press("f")  # -> Done (now visible)
        assert len(app.notes) == 1
        await pilot.press("f")  # -> All (everything)
        assert len(app.notes) == 4
        await pilot.press("f")  # -> back to Active
        assert len(app.notes) == 2


def _batt(**over):
    d = {"ok": True, "pct": 84, "on_ac": False, "status": "discharging",
         "remaining_min": 240, "drain_pct_per_hr": 21.0, "eta_10_min": 211}
    d.update(over)
    return d


def _net(**over):
    d = {"ok": True, "ip": "192.168.1.42", "wifi": Status(True, "on"),
         "vpn": Status(True, "Corp VPN"),
         "ports": [{"proc": "docker", "pid": 1, "port": 8080, "addr": "*"},
                   {"proc": "node", "pid": 2, "port": 3000, "addr": "*"}],
         "tunnels": [{"proc": "ssh", "pid": 3, "port": 36379, "addr": "127.0.0.1"}]}
    d.update(over)
    return d


def _usage(**over):
    d = {"total": 898_582_515, "input": 10_229, "output": 3_334_364,
         "cache_read": 820_448_560, "cache_create": 74_789_362}
    d.update(over)
    return d


def _status_fetchers(**overrides):
    fetchers = {
        "weather": lambda: Status(True, "☀ 72°F Clear"),
        "battery": _batt,
        "network": _net,
        "usage": _usage,
        "calendar": lambda: ["15:00 API cache sync"],
    }
    fetchers.update(overrides)
    return fetchers


async def test_status_app_mounts_all_widgets(tmp_path):
    app = StatusApp(config=_cfg(tmp_path), fetchers=_status_fetchers())
    async with app.run_test() as pilot:
        await pilot.pause()
        for wid in ["#battery", "#network", "#usage", "#weather",
                    "#clock", "#beads", "#calendar"]:
            assert app.query_one(wid)


async def test_battery_panel_shows_drain_and_eta(tmp_path):
    app = StatusApp(config=_cfg(tmp_path), fetchers=_status_fetchers())
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        content = str(app.query_one("#battery").content)
        assert "84%" in content and "battery" in content
        assert "%/hr" in content and "10%" in content


async def test_network_panel_shows_ip_ports_tunnels(tmp_path):
    app = StatusApp(config=_cfg(tmp_path), fetchers=_status_fetchers())
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        content = str(app.query_one("#network").content)
        assert "192.168.1.42" in content
        assert "8080" in content and "docker" in content
        assert "36379" in content  # redis tunnel


async def test_usage_panel_breaks_out_tokens(tmp_path):
    app = StatusApp(config=_cfg(tmp_path), fetchers=_status_fetchers())
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        content = str(app.query_one("#usage").content)
        assert "898" in content   # total (898.6M)
        assert "820" in content   # cache read broken out (820.4M)


async def test_network_vpn_flip_excites_beads(tmp_path):
    state = {"up": True}
    fetchers = _status_fetchers(
        network=lambda: _net(vpn=Status(state["up"], "Corp VPN" if state["up"] else "down"))
    )
    app = StatusApp(config=_cfg(tmp_path), fetchers=fetchers)
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        beads = app.query_one("#beads")
        state["up"] = False
        app.query_one("#network").refresh_now()
        await pilot.pause(0.2)
        assert beads.excited > 0


async def test_stale_indicator_on_failure(tmp_path):
    state = {"ok": True}
    fetchers = _status_fetchers(weather=lambda: (
        Status(True, "☀ 72°F Clear") if state["ok"] else Status(False, "?")
    ))
    app = StatusApp(config=_cfg(tmp_path), fetchers=fetchers)
    async with app.run_test() as pilot:
        await pilot.pause()
        widget = app.query_one("#weather")
        widget.refresh_now()
        await pilot.pause(0.2)
        state["ok"] = False
        widget.refresh_now()
        await pilot.pause(0.2)
        assert "◌" in str(widget.content)
        assert "72°F" in str(widget.content)  # last good value kept


async def test_calendar_panel_uses_injected_fetcher_not_real_icalbuddy(tmp_path):
    # Finding 1: calendar_events() must never be called directly by
    # CalendarPanel/StatusApp in tests - it must go through the injected
    # "calendar" fetcher, same as every other PolledStatus source.
    calls = {"n": 0}

    def fake_calendar():
        calls["n"] += 1
        return ["15:00 API cache sync", "16:00 QA guild"]

    fetchers = _status_fetchers(calendar=fake_calendar)
    app = StatusApp(config=_cfg(tmp_path), fetchers=fetchers)
    async with app.run_test() as pilot:
        await pilot.pause()
        calendar = app.query_one("#calendar")
        calendar.refresh_now()
        await pilot.pause(0.2)
        assert calls["n"] > 0
        assert "API cache sync" in str(calendar.content)


async def test_click_opens_detail_overlay(tmp_path):
    from griot.tasks.detail import TaskDetailScreen

    _task(tmp_path / "Tasks", "Alpha.md")  # single task -> no group header, card at y=0
    app = TasksApp(config=_cfg(tmp_path), tmux_runner=lambda cmd: None)
    async with app.run_test() as pilot:
        lst = app.query_one("#task-list")
        await pilot.hover(lst, offset=(2, 1))  # hover registers the option under pointer
        await pilot.click(lst, offset=(2, 1))
        await pilot.pause()
        assert isinstance(app.screen, TaskDetailScreen)
        assert app.screen.note.title == "Alpha"
        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.screen, TaskDetailScreen)


async def test_detail_o_opens_center_tab(tmp_path):
    from griot.tasks.detail import TaskDetailScreen

    _task(tmp_path / "Tasks", "Alpha.md")
    calls: list[list[str]] = []
    app = TasksApp(config=_cfg(tmp_path), tmux_runner=calls.append)
    async with app.run_test() as pilot:
        await pilot.press("enter")  # open detail overlay
        await pilot.pause()
        assert isinstance(app.screen, TaskDetailScreen)
        await pilot.press("o")
        await pilot.pause()
    assert calls and "Alpha.md" in calls[0][-1]


async def test_detail_touch_updates_note_and_survives_rescan(tmp_path):
    from datetime import date as _date

    from griot.tasks.detail import TaskDetailScreen

    _task(tmp_path / "Tasks", "Alpha.md")
    app = TasksApp(config=_cfg(tmp_path), tmux_runner=lambda cmd: None)
    async with app.run_test() as pilot:
        await pilot.press("enter")  # open detail overlay
        await pilot.pause()
        assert isinstance(app.screen, TaskDetailScreen)
        await pilot.press("t")  # touch from inside the overlay; triggers _rescan too
        await pilot.pause()
        assert isinstance(app.screen, TaskDetailScreen)  # still open, no crash
    text = (tmp_path / "Tasks" / "Alpha.md").read_text()
    assert f"Last Progress: {_date.today().isoformat()}" in text


async def test_c_loads_task_into_claude(tmp_path):
    _task(tmp_path / "Tasks", "Alpha.md")
    calls: list[list[str]] = []
    app = TasksApp(config=_cfg(tmp_path), tmux_runner=calls.append)
    async with app.run_test() as pilot:
        await pilot.press("c")
    assert calls, "c should invoke tmux new-window"
    cmd = calls[0]
    assert cmd[:6] == ["tmux", "-L", "griot", "new-window", "-t", "griot-center"]
    assert cmd[-1].startswith("claude ")
    assert "Alpha.md" in cmd[-1]
    # vault context AND repo write access are both granted
    assert "--add-dir" in cmd[-1]
    assert str(tmp_path) in cmd[-1]   # vault
    assert "repos" in cmd[-1]         # repos_dir


async def test_detail_c_loads_task_into_claude(tmp_path):
    from griot.tasks.detail import TaskDetailScreen

    _task(tmp_path / "Tasks", "Alpha.md")
    calls: list[list[str]] = []
    app = TasksApp(config=_cfg(tmp_path), tmux_runner=calls.append)
    async with app.run_test() as pilot:
        await pilot.press("enter")  # open detail overlay
        await pilot.pause()
        assert isinstance(app.screen, TaskDetailScreen)
        await pilot.press("c")
        await pilot.pause()
    assert calls and calls[0][-1].startswith("claude ")
    assert "Alpha.md" in calls[0][-1]


def _lines(content: str) -> list[str]:
    return content.splitlines()


async def test_panels_stack_one_stat_per_line(tmp_path):
    app = StatusApp(config=_cfg(tmp_path), fetchers=_status_fetchers())
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        batt = _lines(str(app.query_one("#battery").content))
        # charge% and source are on SEPARATE lines now
        assert any("84%" in ln and "battery" not in ln for ln in batt)
        assert any("battery" in ln and "84%" not in ln for ln in batt)
        # drain and ETA on separate lines
        assert any("%/hr" in ln and "10%" not in ln for ln in batt)
        assert any("10%" in ln and "%/hr" not in ln for ln in batt)

        net = _lines(str(app.query_one("#network").content))
        assert any("wifi" in ln and "vpn" not in ln for ln in net)
        assert any("vpn" in ln and "wifi" not in ln for ln in net)
        # each port on its own line
        assert any("8080" in ln and "3000" not in ln for ln in net)
        assert any("3000" in ln and "8080" not in ln for ln in net)

        usage = _lines(str(app.query_one("#usage").content))
        assert any("output" in ln and "input" not in ln for ln in usage)
        assert any("input" in ln and "output" not in ln for ln in usage)
        assert any("cache r" in ln for ln in usage)
        assert any("cache w" in ln for ln in usage)


async def test_default_filter_labeled_open(tmp_path):
    _task(tmp_path / "Tasks", "Alpha.md", status="In Progress")
    app = TasksApp(config=_cfg(tmp_path), tmux_runner=lambda cmd: None)
    async with app.run_test() as pilot:
        header = str(app.query_one("#tasks-header").content)
        assert "Open" in header and "Active" not in header


def _task_jira(dirp, name, jira, status="In Progress"):
    dirp.mkdir(exist_ok=True)
    fm = [f"Status: {status}", "Priority: 1", f"Jira: {jira}"]
    (dirp / name).write_text("---\n" + "\n".join(fm) + "\n---\nbody\n")


async def test_J_opens_jira_url(tmp_path):
    url = "https://your-org.atlassian.net/browse/PROJ-4914"
    _task_jira(tmp_path / "Tasks", "Alpha.md", url)
    opened: list[str] = []
    app = TasksApp(config=_cfg(tmp_path), tmux_runner=lambda c: None,
                   opener=opened.append)
    async with app.run_test() as pilot:
        await pilot.press("J")
    assert opened == [url]


async def test_J_no_jira_does_nothing(tmp_path):
    _task(tmp_path / "Tasks", "Alpha.md")  # no Jira field
    opened: list[str] = []
    app = TasksApp(config=_cfg(tmp_path), tmux_runner=lambda c: None,
                   opener=opened.append)
    async with app.run_test() as pilot:
        await pilot.press("J")
    assert opened == []


async def test_do_or_die_badge_and_header_count(tmp_path):
    _task(tmp_path / "Tasks", "Stale.md", status="In Progress", progress="2026-06-01")
    _task(tmp_path / "Tasks", "Fresh.md", status="In Progress",
          progress=date.today().isoformat())
    app = TasksApp(config=_cfg(tmp_path), tmux_runner=lambda cmd: None)
    async with app.run_test() as pilot:
        header = str(app.query_one("#tasks-header").content)
        assert "DoD 1" in header  # one do-or-die task
        stale_card = next(p for p in _option_prompts(app) if "Stale" in p)
        fresh_card = next(p for p in _option_prompts(app) if "Fresh" in p)
        assert "☠" in stale_card
        assert "☠" not in fresh_card


async def test_notify_on_vpn_down(tmp_path):
    state = {"up": True}
    notes: list[tuple[str, str]] = []
    fetchers = _status_fetchers(
        network=lambda: _net(vpn=Status(state["up"], "Corp VPN" if state["up"] else "down")))
    app = StatusApp(config=_cfg(tmp_path), fetchers=fetchers, notifier=lambda t, m: notes.append((t, m)))
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        state["up"] = False
        app.query_one("#network").refresh_now()
        await pilot.pause(0.2)
    assert any("VPN" in t for t, _ in notes)


async def test_notify_on_redis_tunnel_down(tmp_path):
    state = {"tun": True}
    notes: list[tuple[str, str]] = []

    def net():
        tunnels = ([{"proc": "ssh", "pid": 3, "port": 36379, "addr": "127.0.0.1"}]
                   if state["tun"] else [])
        return _net(tunnels=tunnels)

    app = StatusApp(config=_cfg(tmp_path), fetchers=_status_fetchers(network=net),
                    notifier=lambda t, m: notes.append((t, m)))
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        state["tun"] = False
        app.query_one("#network").refresh_now()
        await pilot.pause(0.2)
    assert any("tunnel" in t.lower() or "36379" in m for t, m in notes)


async def test_notify_on_meeting_soon(tmp_path):
    from datetime import datetime, timedelta
    soon = (datetime.now() + timedelta(minutes=3)).strftime("%H:%M")
    notes: list[tuple[str, str]] = []
    app = StatusApp(config=_cfg(tmp_path),
                    fetchers=_status_fetchers(calendar=lambda: [f"{soon} standup"]),
                    notifier=lambda t, m: notes.append((t, m)))
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        app.query_one("#calendar").refresh_now()
        await pilot.pause(0.2)
    assert any("meeting" in t.lower() for t, _ in notes)


async def test_no_notify_when_stable(tmp_path):
    notes: list[tuple[str, str]] = []
    app = StatusApp(config=_cfg(tmp_path), fetchers=_status_fetchers(),
                    notifier=lambda t, m: notes.append((t, m)))
    async with app.run_test() as pilot:
        await pilot.pause(0.2)
        app.query_one("#network").refresh_now()
        await pilot.pause(0.2)
    assert notes == []  # vpn up, tunnel up, no meeting <5min -> silence


async def test_J_builds_url_from_bare_ticket_ids(tmp_path):
    _task_jira(tmp_path / "Tasks", "Multi.md", "PROJ-4927, PROJ-4937")
    opened: list[str] = []
    app = TasksApp(config=_cfg(tmp_path), tmux_runner=lambda c: None, opener=opened.append)
    async with app.run_test() as pilot:
        await pilot.press("J")
    assert opened == [
        "https://your-org.atlassian.net/browse/PROJ-4927",
        "https://your-org.atlassian.net/browse/PROJ-4937",
    ]


async def test_J_na_opens_nothing(tmp_path):
    _task_jira(tmp_path / "Tasks", "Na.md", "n/a")
    opened: list[str] = []
    app = TasksApp(config=_cfg(tmp_path), tmux_runner=lambda c: None, opener=opened.append)
    async with app.run_test() as pilot:
        await pilot.press("J")
    assert opened == []


# --- themes and animations ---

def _themed_cfg(tmp_path, name, animation=None, colors=None) -> Config:
    base = _cfg(tmp_path)
    return Config(**{**base.__dict__, "theme_name": name,
                     "theme_colors": colors or {}, "animation": animation or {}})


def _plain(widget) -> str:
    """Rendered text of a Static (Textual 8 exposes it as .content)."""
    c = widget.content
    return getattr(c, "plain", str(c))


async def test_status_app_activates_theme_and_css_variables(tmp_path):
    from griot import theme
    app = StatusApp(config=_themed_cfg(tmp_path, "dataterm"), fetchers=_status_fetchers())
    try:
        async with app.run_test() as pilot:
            await pilot.pause(0.1)
            assert theme.ACTIVE == "dataterm"
            assert app.get_css_variables()["accent"] == "#FFD07A"
            # stylesheet variables resolved: the screen background is the theme bg.
            # Dataterm is the one theme that is not on black — this is the lit
            # amber screen, and the khaki #877254 stays in the chrome.
            assert app.screen.styles.background.hex.upper() == "#140F08"
            v = app.get_css_variables()
            assert v["panel"] == "#1E1710"     # card fill, carries body text
            assert v["chrome"] == "#877254"    # khaki bars
            assert v["outline"] == "#877254"   # khaki card frames
            assert v["border"] == "#000000"    # black seams between panes
            assert v["select"] == "#877254"
            heart = app.query_one("#beads")
            assert heart.style_name == "glyphs"           # dataterm default
            assert heart.cfg["glyph_set"] == "hex"
            assert "NETWORK" in _plain(app.query_one("#network"))  # upper-cased title
    finally:
        theme.activate("vibranium-night")


async def test_user_animation_overrides_theme_default(tmp_path):
    from griot import theme
    cfg = _themed_cfg(tmp_path, "vaporwave-mono",
                      animation={"style": "bars", "height": 3, "speed": 0.05})
    app = StatusApp(config=cfg, fetchers=_status_fetchers())
    try:
        async with app.run_test() as pilot:
            await pilot.pause(0.2)
            heart = app.query_one("#beads")
            assert heart.style_name == "bars" and heart.cfg["height"] == 3
            plain = _plain(heart)
            assert plain.count("\n") == 2                      # three rows
            assert any(ch in "▁▂▃▄▅▆▇█" for ch in plain)
    finally:
        theme.activate("vibranium-night")


async def test_every_animation_style_renders_without_error(tmp_path):
    from griot import theme
    for style in ("beads", "scope", "bars", "glyphs"):
        app = StatusApp(config=_themed_cfg(tmp_path, "vibranium-night",
                                           animation={"style": style, "speed": 0.02}),
                        fetchers=_status_fetchers())
        try:
            async with app.run_test() as pilot:
                await pilot.pause(0.15)
                heart = app.query_one("#beads")
                assert heart.tick > 1, style
                assert _plain(heart).strip(), style
                heart.excite()
                assert heart.excited > 0
        finally:
            theme.activate("vibranium-night")


def test_tasks_app_exposes_css_variables(tmp_path):
    from griot import theme
    cfg = _themed_cfg(tmp_path, "vaporwave-mono", colors={"accent": "#123456"})
    app = TasksApp(config=cfg, tmux_runner=lambda cmd: None)
    try:
        assert app.get_css_variables()["accent"] == "#123456"
        assert theme.ACCENT == "#123456"
    finally:
        theme.activate("vibranium-night")


async def test_mounting_the_status_pane_never_starts_audio_by_itself(tmp_path):
    """Sound is opt-in. Dataterm asks for it; `[sound] enabled` still gates it."""
    from griot import sound, theme
    app = StatusApp(config=_themed_cfg(tmp_path, "dataterm"), fetchers=_status_fetchers())
    try:
        async with app.run_test() as pilot:
            await pilot.pause(0.1)
            assert app.sound_cfg["whir"] is True      # the theme wants the drive
            assert app.sound_cfg["enabled"] is False  # but nobody turned it on
            eng = sound.engine()
            assert eng is not None and eng.running is False
            app.query_one("#beads").excite()          # the seek hook, unarmed
            await pilot.press("m")                    # mute key must not explode
    finally:
        app.exit()
        sound.shutdown()
        theme.activate("vibranium-night")   # module-level palette is global
    assert sound.engine() is None


@pytest.mark.parametrize("app_factory", ["status", "tasks"])
async def test_css_driven_surfaces_follow_the_configured_theme(tmp_path, app_factory):
    """Regression: Textual freezes $bg/$panel/$border during App.__init__.

    Both apps used to call super().__init__() before theme.activate_from_config(),
    so every stylesheet colour rendered in whatever theme happened to be active —
    always the default. Imperative theme.ACCENT styling hid it.
    """
    from griot import theme
    cfg = _themed_cfg(tmp_path, "dataterm")
    app = StatusApp(config=cfg, fetchers=_status_fetchers()) if app_factory == "status" \
        else TasksApp(config=cfg, tmux_runner=lambda a: None, opener=lambda u: None)
    try:
        async with app.run_test() as pilot:
            await pilot.pause(0.1)
            assert app.screen.styles.background.hex.upper() == "#140F08", \
                "screen must be the amber phosphor, not the default theme's black"
            panels = app.query(".panel")
            if panels:
                first = panels.first()
                assert first.styles.background.hex.upper() == "#1E1710", \
                    "card fill must be the lifted brown, not vibranium navy"
                assert first.styles.border_top[1].hex.upper() == "#877254", \
                    "card frame must be the khaki case, not the black seam colour"
    finally:
        app.exit()
        theme.activate("vibranium-night")


async def test_vault_writes_and_reads_drive_the_disk_sounds(tmp_path, monkeypatch):
    """Writes burst, reads tap, and both go through the one-shot gain.

    The tasks pane is its own process in the real layout, so it installs its
    own engine in on_mount — this drives that path rather than pre-installing.
    """
    from griot import sound

    class Recorder:
        supports_loop = True

        def __init__(self):
            self.played = []

        def available(self):
            return True

        def play(self, path, volume, loop=False):
            self.played.append((path.name, round(volume, 3)))
            return type("H", (), {"poll": lambda s: 0, "stop": lambda s: None})()

        def kill(self, handle):
            pass

    rec = Recorder()
    monkeypatch.setattr(sound, "best_player", lambda: rec)
    monkeypatch.setattr(sound, "MUTE_FLAG", tmp_path / "muted")
    monkeypatch.setattr(sound, "ensure_assets", lambda *a, **k: {
        "whir": tmp_path / "w.wav", "seek": tmp_path / "s.wav",
        "clicks": [tmp_path / "click1.wav"],
        "writes": [tmp_path / "write1.wav"],
        "reads": [tmp_path / "read1.wav"]})

    cfg = _cfg(tmp_path)
    cfg = Config(**{**cfg.__dict__, "sound": {"enabled": True, "clicks": True,
                                              "volume": 0.15}})
    _task(tmp_path / "Tasks", "Alpha.md")
    app = TasksApp(config=cfg, tmux_runner=lambda cmd: None)
    try:
        async with app.run_test() as pilot:
            await pilot.pause(0.2)
            eng = sound.engine()
            assert eng is not None, "the tasks pane must install its own engine"
            assert eng.cfg["whir"] is False and eng.cfg["seek"] is False, \
                "ambient sound belongs to the status pane only"
            assert eng._ticks is False, "only one pane owns the idle ticker"

            # 0.15 * 1.8 = 0.27: transients ride above the whir, not under it
            assert eng.one_shot_volume == 0.27
            assert rec.played == [("read1.wav", 0.27)], \
                f"startup scan reads every note: {rec.played}"

            eng._last.clear()
            await pilot.press("t")
            assert rec.played[-1] == ("write1.wav", 0.27), rec.played
            eng._last.clear()
            await pilot.press("p")
            assert rec.played[-1] == ("write1.wav", 0.27), rec.played
            assert [n for n, _ in rec.played] == \
                ["read1.wav", "write1.wav", "write1.wav"], rec.played
    finally:
        app.exit()
        sound.shutdown()
    assert (tmp_path / "Tasks" / "Alpha.md").read_text().count("Last Progress") == 1


async def test_an_automatic_rescan_stays_silent(tmp_path, monkeypatch):
    """The 5s poll rescans on any signature change — often the user's own
    write, which already sounded. Only human-asked reads are audible."""
    from griot import sound

    played = []

    class Recorder:
        supports_loop = True

        def available(self):
            return True

        def play(self, path, volume, loop=False):
            played.append(path.name)
            return type("H", (), {"poll": lambda s: 0, "stop": lambda s: None})()

        def kill(self, handle):
            pass

    monkeypatch.setattr(sound, "best_player", Recorder)
    monkeypatch.setattr(sound, "MUTE_FLAG", tmp_path / "muted")
    monkeypatch.setattr(sound, "ensure_assets", lambda *a, **k: {
        "whir": tmp_path / "w.wav", "seek": tmp_path / "s.wav",
        "clicks": [tmp_path / "click1.wav"],
        "writes": [tmp_path / "write1.wav"],
        "reads": [tmp_path / "read1.wav"]})

    cfg = _cfg(tmp_path)
    cfg = Config(**{**cfg.__dict__, "sound": {"enabled": True, "clicks": True}})
    _task(tmp_path / "Tasks", "Alpha.md")
    app = TasksApp(config=cfg, tmux_runner=lambda cmd: None)
    try:
        async with app.run_test() as pilot:
            await pilot.pause(0.2)
            eng = sound.engine()
            played.clear()
            eng._last.clear()
            _task(tmp_path / "Tasks", "Beta.md")     # something else changed the dir
            app._poll()                              # what the 5s timer calls
            await pilot.pause(0.1)
            assert played == [], f"an automatic rescan must not chatter: {played}"
            assert len(app.notes) == 2, "but it must still have rescanned"
    finally:
        app.exit()
        sound.shutdown()


# ------------------------------------------------------------- drive footer ----

def test_hint_line_pads_the_state_to_the_right_edge():
    from griot.status.app import hint_line
    line = hint_line(28, enabled=True, muted=False)
    assert len(line) == 28
    assert line.startswith("m mute")
    assert line.endswith("DRIVE ON")
    assert "  " in line, "the gap between key and state is padding, not a tab"


def test_hint_line_names_all_three_states():
    from griot.status.app import hint_line
    assert hint_line(28, enabled=True, muted=False).endswith("DRIVE ON")
    assert hint_line(28, enabled=True, muted=True).endswith("DRIVE MUTED")
    off = hint_line(28, enabled=False, muted=False)
    assert off.endswith("SOUND OFF")
    assert "m mute" not in off, "no key hint for something that cannot be muted"


def test_hint_line_drops_the_key_before_it_truncates_the_state():
    from griot.status.app import hint_line
    wide = hint_line(20, enabled=True, muted=True)
    assert len(wide) == 20 and wide.endswith("DRIVE MUTED")
    tight = hint_line(14, enabled=True, muted=True)
    assert "m mute" not in tight, "state survives, key goes first"
    assert tight.endswith("DRIVE MUTED")
    assert hint_line(6, enabled=True, muted=True) == "DRIVE "   # hard truncation
    assert hint_line(0, enabled=True, muted=False) == ""


async def test_footer_is_docked_at_the_bottom_and_reports_sound_off(tmp_path):
    """Default config has no [sound], so the pane says so rather than lying."""
    from griot import theme
    from griot.status.app import DriveFooter
    app = StatusApp(config=_themed_cfg(tmp_path, "dataterm"), fetchers=_status_fetchers())
    try:
        async with app.run_test(size=(34, 40)) as pilot:
            await pilot.pause(0.1)
            footer = app.query_one("#drive-footer", DriveFooter)
            assert "SOUND OFF" in _plain(footer)
            assert footer.styles.dock == "bottom"
            assert footer.region.y == app.screen.size.height - 1, "not at the bottom"
            # chrome bar with chrome's own foreground, not the amber body text
            assert footer.styles.background.hex.upper() == "#877254"
            assert footer.styles.color.hex.upper() == "#000000"
            await pilot.press("m")
            assert "SOUND OFF" in _plain(footer), "m must be inert when sound is off"
    finally:
        app.exit()
        theme.activate("vibranium-night")


async def test_footer_flips_between_on_and_muted(tmp_path, monkeypatch):
    from griot import sound, theme
    from griot.status.app import DriveFooter
    monkeypatch.setattr(sound, "MUTE_FLAG", tmp_path / "muted")
    monkeypatch.setattr(sound, "best_player", lambda: _SilentPlayer())
    monkeypatch.setattr(sound, "ensure_assets", lambda *a, **k: {
        "whir": tmp_path / "w.wav", "seek": tmp_path / "s.wav",
        "clicks": [tmp_path / "c1.wav"]})
    cfg = _themed_cfg(tmp_path, "dataterm")
    cfg = Config(**{**cfg.__dict__, "sound": {"enabled": True, "clicks": False}})
    app = StatusApp(config=cfg, fetchers=_status_fetchers())
    try:
        async with app.run_test(size=(34, 40)) as pilot:
            await pilot.pause(0.1)
            footer = app.query_one("#drive-footer", DriveFooter)
            assert "DRIVE ON" in _plain(footer)
            await pilot.press("m")
            assert "DRIVE MUTED" in _plain(footer)
            assert (tmp_path / "muted").exists(), "mute must be on disk for both panes"
            await pilot.press("m")
            assert "DRIVE ON" in _plain(footer)
            assert not (tmp_path / "muted").exists()
    finally:
        app.exit()
        sound.shutdown()
        theme.activate("vibranium-night")


class _SilentPlayer:
    supports_loop = True

    def available(self):
        return True

    def play(self, path, volume, loop=False):
        return type("H", (), {"poll": lambda s: None, "stop": lambda s: None})()

    def kill(self, handle):
        pass


# --- thread map: needs view (behind [map].enabled) ---------------------------

def _map_cfg(tmp_path, enabled=True) -> Config:
    from dataclasses import replace
    return replace(_cfg(tmp_path), map={"enabled": enabled})


def _thread_note(dirp, name, *fm, status="In Progress", priority=3):
    dirp.mkdir(exist_ok=True)
    lines = [f"Status: {status}", f"Priority: {priority}", *fm]
    (dirp / name).write_text("---\n" + "\n".join(lines) + "\n---\nbody\n")


def _needs_vault(tmp_path):
    d = tmp_path / "Tasks"
    _thread_note(d, "OwedA.md", "Owed To: Corey", "Due: 2026-12-12", "Next: ship it", "Next Minutes: 20")
    _thread_note(d, "OwedB.md", "Owed To: Aric", "Due: 2026-12-15")
    _thread_note(d, "Changed.md", "Changed: 2000-01-01 08:00", priority=4)
    _thread_note(d, "Plain.md", priority=5,
                 *[f"Steps:\n  - {{name: a, done: true, done_at: {date.today()} 09:00}}"])


def _app(tmp_path, enabled=True, store=None):
    return TasksApp(config=_map_cfg(tmp_path, enabled), tmux_runner=lambda c: None,
                    opens_store=store or tmp_path / "opens.json")


async def test_needs_view_sections_in_order(tmp_path):
    _needs_vault(tmp_path)
    async with _app(tmp_path).run_test() as pilot:
        assert "NEEDS" in str(pilot.app.query_one("#tasks-header").content)
        prompts = _option_prompts(pilot.app)
        heads = [next(i for i, p in enumerate(prompts) if h in p and "──" in p)
                 for h in ("Two bites", "You owe", "Since yesterday", "Today")]
        assert heads == sorted(heads)
        assert any("▮" in p and "1" in p for p in prompts)          # today meter
        owedA = next(p for p in prompts if "OwedA" in p)
        assert "ship it" in owedA and "20 min" in owedA


async def test_needs_view_shows_each_thread_once(tmp_path):
    _needs_vault(tmp_path)
    async with _app(tmp_path).run_test() as pilot:
        prompts = _option_prompts(pilot.app)
        for name in ("OwedA", "OwedB", "Changed", "Plain"):
            assert sum(name in p for p in prompts) <= 1


async def test_f_cycles_needs_then_filters_and_wraps(tmp_path):
    _needs_vault(tmp_path)
    async with _app(tmp_path).run_test() as pilot:
        seen = []
        for _ in range(7):
            seen.append(str(pilot.app.query_one("#tasks-header").content))
            await pilot.press("f")
        assert "NEEDS" in seen[0] and "Open" in seen[1] and "All" in seen[5] and "NEEDS" in seen[6]


async def test_enter_records_open_and_still_opens_detail(tmp_path):
    from griot.tasks.detail import TaskDetailScreen
    from griot.threads import opens

    _needs_vault(tmp_path)
    store = tmp_path / "opens.json"
    async with _app(tmp_path, store=store).run_test() as pilot:
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(pilot.app.screen, TaskDetailScreen)
        assert opens.seen(pilot.app.screen.note.path, store) is not None


async def test_unwritable_opens_store_does_not_crash(tmp_path):
    from griot.tasks.detail import TaskDetailScreen

    _needs_vault(tmp_path)
    (tmp_path / "file").write_text("x")
    async with _app(tmp_path, store=tmp_path / "file" / "opens.json").run_test() as pilot:
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(pilot.app.screen, TaskDetailScreen)


async def test_map_disabled_keeps_old_behaviour(tmp_path):
    _needs_vault(tmp_path)
    store = tmp_path / "opens.json"
    async with _app(tmp_path, enabled=False, store=store).run_test() as pilot:
        assert "Open" in str(pilot.app.query_one("#tasks-header").content)
        await pilot.press("enter")
        await pilot.pause()
        assert not store.exists()


# --- thread map: resume card -------------------------------------------------

_SESSIONS = """
## Sessions
### 2026-12-10 09:32 · 32 min
- changed: partial keys pass on 3 sports
- need: stage access from Aric
- next: confirm on stage
- trail: seeded partial keys · cold-started poller · cache_helper.py:212
"""


def _resume_vault(tmp_path, sessions=True, fields=True):
    d = tmp_path / "Tasks"
    d.mkdir(exist_ok=True)
    fm = ["Status: In Progress", "Priority: 1"]
    if fields:
        fm += ["Next: confirm on stage", "Next Minutes: 25",
               "Steps:\n  - {name: seed keys, done: true}\n  - {name: assert rehydration, done: false}"]
    body = "body\n" + (_SESSIONS if sessions else "")
    (d / "Alpha.md").write_text("---\n" + "\n".join(fm) + "\n---\n" + body)


async def _detail_text(app, pilot) -> str:
    await pilot.press("enter")
    await pilot.pause()
    return str(app.screen.query_one("#detail-resume").content)


async def test_resume_card_shows_trail_steps_and_next(tmp_path):
    _resume_vault(tmp_path)
    async with _app(tmp_path).run_test() as pilot:
        card = await _detail_text(pilot.app, pilot)
        for s in ("Where you left off", "seeded partial keys", "cold-started poller",
                  "cache_helper.py:212", "seed keys", "assert rehydration",
                  "confirm on stage", "25 min"):
            assert s in card


async def test_resume_card_without_sessions_still_shows_steps(tmp_path):
    _resume_vault(tmp_path, sessions=False)
    async with _app(tmp_path).run_test() as pilot:
        card = await _detail_text(pilot.app, pilot)
        assert "Where you left off" not in card and "assert rehydration" in card


async def test_resume_card_for_bare_note_is_empty_and_mounts(tmp_path):
    _resume_vault(tmp_path, sessions=False, fields=False)
    async with _app(tmp_path).run_test() as pilot:
        assert (await _detail_text(pilot.app, pilot)) == ""


async def test_resume_card_absent_when_map_disabled(tmp_path):
    _resume_vault(tmp_path)
    async with _app(tmp_path, enabled=False).run_test() as pilot:
        assert (await _detail_text(pilot.app, pilot)) == ""


def _claude_cmd(calls) -> str:
    return " ".join(calls[-1])


async def test_c_seeds_claude_with_trail_when_enabled(tmp_path):
    _resume_vault(tmp_path)
    calls: list = []
    app = TasksApp(config=_map_cfg(tmp_path), tmux_runner=calls.append,
                   opens_store=tmp_path / "opens.json")
    async with app.run_test() as pilot:
        await pilot.press("c")
    assert "seeded partial keys" in _claude_cmd(calls)


async def test_c_prompt_unchanged_when_map_disabled(tmp_path):
    _resume_vault(tmp_path)
    calls: list = []
    app = TasksApp(config=_map_cfg(tmp_path, False), tmux_runner=calls.append,
                   opens_store=tmp_path / "opens.json")
    async with app.run_test() as pilot:
        await pilot.press("c")
    assert "seeded partial keys" not in _claude_cmd(calls)
    assert "proposing a plan" in _claude_cmd(calls)


def _circle(store, path, n=4):
    from datetime import timedelta
    from griot.threads import opens
    for d in range(n):
        opens.record(path, datetime.now() - timedelta(days=d), store)


async def test_circling_thread_offers_split_and_s_opens_claude(tmp_path):
    _resume_vault(tmp_path, fields=False)
    store = tmp_path / "opens.json"
    _circle(store, tmp_path / "Tasks" / "Alpha.md", n=3)   # the Enter below is the 4th
    calls: list = []
    app = TasksApp(config=_map_cfg(tmp_path), tmux_runner=calls.append, opens_store=store)
    async with app.run_test() as pilot:
        card = await _detail_text(app, pilot)
        assert "you keep coming back to this" in card
        await pilot.press("s")
    assert "smaller" in _claude_cmd(calls)


async def test_s_does_nothing_when_not_circling(tmp_path):
    _resume_vault(tmp_path)
    calls: list = []
    app = TasksApp(config=_map_cfg(tmp_path), tmux_runner=calls.append,
                   opens_store=tmp_path / "opens.json")
    async with app.run_test() as pilot:
        await pilot.press("enter")
        await pilot.pause()
        await pilot.press("s")
    assert calls == []


async def test_cursor_stays_near_when_opened_row_leaves_the_list(tmp_path):
    from datetime import timedelta
    from griot.threads import opens

    d = tmp_path / "Tasks"
    _thread_note(d, "Top.md", priority=1)
    _thread_note(d, "Fav.md", priority=5)           # higher interest score: takes the 2nd bite
    _thread_note(d, "ChangedB.md", "Changed: 2000-01-02 08:00", priority=4)
    _thread_note(d, "ChangedA.md", "Changed: 2000-01-01 08:00", priority=4)
    store = tmp_path / "opens.json"
    for days in (0, 1, 2):
        opens.record(d / "Fav.md", datetime.now() - timedelta(days=days), store)
    async with _app(tmp_path, store=store).run_test() as pilot:
        await pilot.press("j", "j")
        assert pilot.app._current().title == "ChangedB"
        await pilot.press("enter")      # opening marks it seen, so it leaves "Since yesterday"
        await pilot.pause()
        await pilot.press("escape")
        await pilot.pause()
        assert pilot.app._current().title == "ChangedA"


# --- thread map: your calls ---------------------------------------------------

_CALLS = ("Calls:\n  - question: Which store?\n    options: [Redis, Postgres]\n    suggest: Redis\n"
          "  - question: Ship Friday?\n    options: [yes, no]")


async def test_your_calls_section_between_changed_and_today(tmp_path):
    d = tmp_path / "Tasks"
    _thread_note(d, "Top.md", _CALLS, priority=1)
    _thread_note(d, "Chg.md", "Changed: 2000-01-01 08:00", priority=4)
    async with _app(tmp_path).run_test() as pilot:
        prompts = _option_prompts(pilot.app)
        heads = [next(i for i, p in enumerate(prompts) if h in p and "──" in p)
                 for h in ("Since yesterday", "Your calls", "Today")]
        assert heads == sorted(heads)
        q = next(p for p in prompts if "Which store?" in p)
        assert "Redis" in q and "Postgres" in q and "Top" in q
        assert any("Ship Friday?" in p for p in prompts)


async def test_call_row_opens_its_threads_detail(tmp_path):
    from griot.tasks.detail import TaskDetailScreen

    d = tmp_path / "Tasks"
    _thread_note(d, "Only.md", _CALLS, priority=1)
    async with _app(tmp_path).run_test() as pilot:
        lst = pilot.app.query_one("#task-list")
        idx = next(i for i in range(lst.option_count) if "Which store?" in str(lst.get_option_at_index(i).prompt))
        lst.highlighted = idx
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(pilot.app.screen, TaskDetailScreen)
        assert pilot.app.screen.note.title == "Only"
        assert "Which store?" in str(pilot.app.screen.query_one("#detail-resume").content)


# --- thread map: park (x) and automatic return -------------------------------

def _runner_app(tmp_path, enabled=True):
    calls: list = []
    return calls, TasksApp(config=_map_cfg(tmp_path, enabled), tmux_runner=calls.append,
                           opens_store=tmp_path / "opens.json")


async def test_x_opens_the_park_popup_for_the_selected_thread(tmp_path):
    _thread_note(tmp_path / "Tasks", "Alpha.md", priority=1)
    calls, app = _runner_app(tmp_path)
    async with app.run_test() as pilot:
        await pilot.press("x")
    assert calls[-1][:3] == ["tmux", "display-popup", "-E"]
    assert "griot-park" in calls[-1][-1] and "Alpha.md" in calls[-1][-1]


async def test_x_does_nothing_when_map_disabled(tmp_path):
    _thread_note(tmp_path / "Tasks", "Alpha.md", priority=1)
    calls, app = _runner_app(tmp_path, enabled=False)
    async with app.run_test() as pilot:
        await pilot.press("x")
    assert calls == []


async def test_p_still_cycles_priority_with_map_enabled(tmp_path):
    _thread_note(tmp_path / "Tasks", "Alpha.md", priority=1)
    _, app = _runner_app(tmp_path)
    async with app.run_test() as pilot:
        await pilot.press("p")
    assert "Priority: 2" in (tmp_path / "Tasks" / "Alpha.md").read_text()


async def test_x_in_detail_screen_opens_the_popup(tmp_path):
    _thread_note(tmp_path / "Tasks", "Alpha.md", priority=1)
    calls, app = _runner_app(tmp_path)
    async with app.run_test() as pilot:
        await pilot.press("enter")
        await pilot.pause()
        await pilot.press("x")
    assert "Alpha.md" in calls[-1][-1]


async def test_due_parked_thread_wakes_on_mount_and_shows_as_changed(tmp_path):
    d = tmp_path / "Tasks"
    _thread_note(d, "Sleeper.md", "State: Parked", f"Back When: {date.today()}", priority=4)
    _thread_note(d, "Top.md", priority=1)
    _, app = _runner_app(tmp_path)
    async with app.run_test() as pilot:
        text = (d / "Sleeper.md").read_text()
        assert "State: Moving" in text and "Changed:" in text
        prompts = _option_prompts(pilot.app)
        row = next(i for i, p in enumerate(prompts) if "Sleeper" in p)
        head = next(i for i, p in enumerate(prompts) if "Since yesterday" in p and "──" in p)
        assert head < row


async def test_nothing_is_written_when_map_disabled(tmp_path):
    d = tmp_path / "Tasks"
    _thread_note(d, "Sleeper.md", "State: Parked", f"Back When: {date.today()}")
    before = (d / "Sleeper.md").read_text()
    _, app = _runner_app(tmp_path, enabled=False)
    async with app.run_test():
        pass
    assert (d / "Sleeper.md").read_text() == before


async def test_f_keeps_the_selected_task_when_it_is_in_the_next_view(tmp_path):
    _task(tmp_path / "Tasks", "B.md", priority=1, status="In Progress")
    _task(tmp_path / "Tasks", "C.md", priority=2, status="In Progress")
    app = TasksApp(config=_cfg(tmp_path), tmux_runner=lambda c: None)
    async with app.run_test() as pilot:
        await pilot.press("j")
        assert app._current().title == "C"
        await pilot.press("f")          # Open -> In Progress: C is in both
        assert app._current().title == "C"


async def test_due_thread_wakes_when_the_day_rolls_over_with_no_vault_change(tmp_path):
    import os
    from datetime import timedelta

    d = tmp_path / "Tasks"
    _thread_note(d, "Sleeper.md", "State: Parked", f"Back When: {date.today()}")
    _, app = _runner_app(tmp_path)
    async with app.run_test():
        f = d / "Sleeper.md"
        st = f.stat()
        f.write_text(f.read_text().replace("State: Moving", "State: Parked"))
        os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))     # same signature: nothing "changed"
        app._poll()
        assert "State: Parked" in f.read_text()              # same day: no rescan
        app._day = date.today() - timedelta(days=1)          # the pane has been open overnight
        app._poll()
        assert "State: Moving" in f.read_text()


# --- thread map: shared selection ---------------------------------------------

def _sel_app(tmp_path, enabled=True):
    from griot.threads import selection  # noqa: F401
    return TasksApp(config=_map_cfg(tmp_path, enabled), tmux_runner=lambda c: None,
                    opens_store=tmp_path / "opens.json", selection_store=tmp_path / "sel")


async def test_cursor_on_a_thread_writes_the_selection(tmp_path):
    from griot.threads import selection
    d = (tmp_path / "Tasks").resolve()
    (tmp_path / "Tasks").mkdir(exist_ok=True)
    _thread_note(d, "Alpha.md", priority=1)
    _thread_note(d, "Bravo.md", "Owed To: Aric", priority=2)
    async with _sel_app(tmp_path).run_test() as pilot:
        await pilot.pause()
        lst = pilot.app.query_one("#task-list")
        idx = next(i for i in range(lst.option_count) if lst.get_option_at_index(i).id == str(d / "Bravo.md"))
        lst.highlighted = idx
        await pilot.pause()
        assert selection.read(tmp_path / "sel") == d / "Bravo.md"


async def test_selection_changed_elsewhere_moves_the_highlight(tmp_path):
    from griot.threads import selection
    d = (tmp_path / "Tasks").resolve()
    (tmp_path / "Tasks").mkdir(exist_ok=True)
    _thread_note(d, "Alpha.md", "Owed To: Corey", priority=1)
    _thread_note(d, "Bravo.md", "Owed To: Aric", priority=2)
    async with _sel_app(tmp_path).run_test() as pilot:
        await pilot.pause()
        lst = pilot.app.query_one("#task-list")
        assert lst.get_option_at_index(lst.highlighted).id != str(d / "Bravo.md")
        selection.write(d / "Bravo.md", tmp_path / "sel")
        pilot.app._sync_selection()
        assert lst.get_option_at_index(lst.highlighted).id == str(d / "Bravo.md")


async def test_unknown_selection_is_ignored(tmp_path):
    from griot.threads import selection
    d = (tmp_path / "Tasks").resolve()
    (tmp_path / "Tasks").mkdir(exist_ok=True)
    _thread_note(d, "Alpha.md", priority=1)
    async with _sel_app(tmp_path).run_test() as pilot:
        await pilot.pause()
        before = pilot.app.query_one("#task-list").highlighted
        selection.write(d / "gone.md", tmp_path / "sel")
        pilot.app._sync_selection()
        assert pilot.app.query_one("#task-list").highlighted == before


async def test_map_disabled_writes_no_selection(tmp_path):
    d = (tmp_path / "Tasks").resolve()
    (tmp_path / "Tasks").mkdir(exist_ok=True)
    _thread_note(d, "Alpha.md", priority=1)
    async with _sel_app(tmp_path, enabled=False).run_test() as pilot:
        await pilot.press("j")
        await pilot.pause()
    assert not (tmp_path / "sel").exists()


# --- thread map: focus mode ----------------------------------------------------

def _focus_app(tmp_path, enabled=True):
    return TasksApp(config=_map_cfg(tmp_path, enabled), tmux_runner=lambda c: None,
                    opens_store=tmp_path / "opens.json", selection_store=tmp_path / "sel",
                    focus_store=tmp_path / "focus.json")


def _focus_vault(tmp_path):
    d = tmp_path / "Tasks"
    _thread_note(d, "Alpha.md", "Owed To: Corey", "Next: seed keys", "Next Minutes: 20", priority=1)
    _thread_note(d, "Bravo.md", "Owed To: Aric", priority=2)
    _thread_note(d, "Charlie.md", "Changed: 2000-01-01 08:00", priority=4)
    return d.resolve()


async def test_c_starts_a_focus_with_the_padded_target(tmp_path):
    from griot.threads import focus
    d = _focus_vault(tmp_path)
    async with _focus_app(tmp_path).run_test() as pilot:
        await pilot.pause()
        lst = pilot.app.query_one("#task-list")
        lst.highlighted = next(i for i in range(lst.option_count) if lst.get_option_at_index(i).id == str(d / "Alpha.md"))
        await pilot.press("c")
    f = focus.read(datetime.now(), tmp_path / "focus.json")
    assert f.path == d / "Alpha.md" and f.minutes == 20


async def test_c_starts_no_focus_when_map_disabled(tmp_path):
    _focus_vault(tmp_path)
    async with _focus_app(tmp_path, enabled=False).run_test() as pilot:
        await pilot.press("c")
    assert not (tmp_path / "focus.json").exists()


async def test_focus_collapses_the_list_to_the_active_thread(tmp_path):
    from griot.threads import focus
    d = _focus_vault(tmp_path)
    focus.start(d / "Alpha.md", "Alpha", 20, datetime.now(), tmp_path / "focus.json")
    async with _focus_app(tmp_path).run_test() as pilot:
        await pilot.pause()
        prompts = _option_prompts(pilot.app)
        assert any("Alpha" in p for p in prompts)
        assert not any("Bravo" in p or "Charlie" in p for p in prompts)
        assert any("+2 threads · 1 changed" in p for p in prompts)


async def test_z_ends_focus_and_restores_the_needs_view(tmp_path):
    from griot.threads import focus
    d = _focus_vault(tmp_path)
    focus.start(d / "Alpha.md", "Alpha", 20, datetime.now(), tmp_path / "focus.json")
    async with _focus_app(tmp_path).run_test() as pilot:
        await pilot.pause()
        await pilot.press("z")
        await pilot.pause()
        assert any("Bravo" in p for p in _option_prompts(pilot.app))
    assert not (tmp_path / "focus.json").exists()


async def test_focus_on_a_vanished_or_parked_thread_ends_cleanly(tmp_path):
    from griot.threads import focus
    d = _focus_vault(tmp_path)
    _thread_note(d, "Parked.md", "State: Parked", priority=3)
    for name in ("gone.md", "Parked.md"):
        focus.start(d / name, name, 20, datetime.now(), tmp_path / "focus.json")
        async with _focus_app(tmp_path).run_test() as pilot:
            await pilot.pause()
            assert any("Bravo" in p for p in _option_prompts(pilot.app))
        assert not (tmp_path / "focus.json").exists()


@pytest.mark.parametrize("name", ["vibranium-night", "vaporwave-mono", "dataterm", "abyssal"])
async def test_every_app_mounts_under_every_theme(tmp_path, name):
    from dataclasses import replace

    from griot import theme
    from griot.threads.map_app import MapApp
    d = tmp_path / "Tasks"
    d.mkdir()
    (d / "Alpha.md").write_text("---\nStatus: In Progress\nPriority: 3\nChanged: 2026-12-10 08:00\n---\nb\n")
    cfg = replace(_cfg(tmp_path), theme_name=name, map={"enabled": True},
                  animation={"style": theme.THEMES[name]["animation"]["style"]})
    try:
        for app in (TasksApp(config=cfg), StatusApp(config=cfg, fetchers=_status_fetchers()),
                    MapApp(config=cfg, store=tmp_path / "sel", opens_store=tmp_path / "o.json")):
            async with app.run_test(size=(70, 30)) as pilot:
                await pilot.pause(0.3)
                assert theme.ACTIVE == name
    finally:
        theme.activate("vibranium-night")
