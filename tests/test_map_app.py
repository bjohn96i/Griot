from dataclasses import replace
from datetime import date
from pathlib import Path

from griot.threads import scene, selection
from griot.threads.map_app import MapApp
from test_apps import _cfg


def _cfg_map(tmp_path, enabled=True):
    return replace(_cfg(tmp_path), map={"enabled": enabled})


def _note(tmp_path, name, extra=""):
    d = tmp_path / "Tasks"
    d.mkdir(exist_ok=True)
    (d / f"{name}.md").write_text(f"---\nStatus: In Progress\nPriority: 3\n{extra}---\nbody\n")
    return d / f"{name}.md"


def _app(tmp_path, enabled=True):
    return MapApp(config=_cfg_map(tmp_path, enabled), store=tmp_path / "sel",
                  opens_store=tmp_path / "opens.json")


async def test_disabled_map_says_so(tmp_path):
    _note(tmp_path, "Alpha")
    app = _app(tmp_path, enabled=False)
    async with app.run_test(size=(60, 30)):
        assert "off" in str(app.query_one("#map").render()).lower()


async def test_enabled_map_draws_threads(tmp_path):
    _note(tmp_path, "Alpha")
    _note(tmp_path, "Bravo")
    app = _app(tmp_path)
    async with app.run_test(size=(60, 30)) as pilot:
        await pilot.pause()
        assert len(app.points) == 2
        shown = app.query_one("#map").render().plain
        assert "Alpha" in shown or "Bravo" in shown   # a label can lose its spot to a dot


async def test_map_fills_the_pane(tmp_path):
    _note(tmp_path, "Alpha")
    app = _app(tmp_path)
    async with app.run_test(size=(60, 30)) as pilot:
        await pilot.pause()
        size = app.query_one("#map").size
        assert size.width == 60 and size.height >= 25


async def test_click_on_a_point_writes_the_selection(tmp_path):
    a = _note(tmp_path, "Alpha")
    app = _app(tmp_path)
    async with app.run_test(size=(60, 30)) as pilot:
        await pilot.pause()
        p = app.points[0]
        await pilot.click("#map", offset=(int(p.x) // 2, int(p.y) // 4))
        assert selection.read(tmp_path / "sel") == a
        assert app.selected == a


async def test_click_on_empty_space_keeps_the_selection(tmp_path):
    a = _note(tmp_path, "Alpha")
    selection.write(a, tmp_path / "sel")
    app = _app(tmp_path)
    async with app.run_test(size=(60, 30)) as pilot:
        await pilot.click("#map", offset=(0, 0))
        assert app.selected == a
        assert selection.read(tmp_path / "sel") == a


async def test_selection_from_another_process_is_adopted(tmp_path):
    _note(tmp_path, "Alpha")
    b = _note(tmp_path, "Bravo")
    app = _app(tmp_path)
    async with app.run_test(size=(60, 30)) as pilot:
        selection.write(b, tmp_path / "sel")
        app._poll()
        assert app.selected == b


async def test_selection_naming_an_unknown_thread_is_ignored(tmp_path):
    _note(tmp_path, "Alpha")
    selection.write(tmp_path / "Tasks" / "gone.md", tmp_path / "sel")
    app = _app(tmp_path)
    async with app.run_test(size=(60, 30)):
        assert app.selected is None


async def test_enter_shows_the_card_and_q_quits(tmp_path):
    a = _note(tmp_path, "Alpha", "Next: do the thing\n")
    selection.write(a, tmp_path / "sel")
    app = _app(tmp_path)
    async with app.run_test(size=(60, 30)) as pilot:
        await pilot.press("enter")
        assert "do the thing" in app.query_one("#map-card").render().plain
        await pilot.press("q")


# ------------------------------------------------------------------ rewards --

STEPS_OPEN = "Steps:\n  - name: one\n    done: false\n  - name: two\n    done: false\n"
STEPS_ONE = "Steps:\n  - name: one\n    done: true\n    done_at: 2026-12-14 09:00\n  - name: two\n    done: false\n"


def _watch(app, monkeypatch):
    from griot.threads import map_app
    toasts, pings = [], []
    monkeypatch.setattr(app, "notify", lambda msg, **k: toasts.append(msg))
    monkeypatch.setattr(map_app.sound, "ping", pings.append)
    return toasts, pings


async def test_first_load_rewards_nothing(tmp_path, monkeypatch):
    _note(tmp_path, "Alpha", STEPS_ONE)
    app = _app(tmp_path)
    toasts, pings = _watch(app, monkeypatch)
    async with app.run_test(size=(60, 30)) as pilot:
        await pilot.pause()
        assert toasts == [] and pings == [] and app.effects == []


async def test_a_step_done_on_disk_gives_a_toast_a_ping_and_an_effect(tmp_path, monkeypatch):
    note = _note(tmp_path, "Alpha", STEPS_OPEN)
    app = _app(tmp_path)
    toasts, pings = _watch(app, monkeypatch)
    async with app.run_test(size=(60, 30)) as pilot:
        await pilot.pause()
        note.write_text(note.read_text().replace(STEPS_OPEN, STEPS_ONE))
        app._poll()
        await pilot.pause()
        assert toasts == ["Step done · Alpha"]
        assert pings == ["single"]
        assert [e.kind for e in app.effects] == ["step"]


async def test_the_effect_timer_stops_itself(tmp_path, monkeypatch):
    note = _note(tmp_path, "Alpha", STEPS_OPEN)
    app = _app(tmp_path)
    _watch(app, monkeypatch)
    clock = [100.0]
    app._clock = lambda: clock[0]
    async with app.run_test(size=(60, 30)) as pilot:
        await pilot.pause()
        note.write_text(note.read_text().replace(STEPS_OPEN, STEPS_ONE))
        app._poll()
        await pilot.pause()
        assert app._fx_timer is not None
        clock[0] += scene.DURATION + 0.1
        app._tick_fx()
        assert app.effects == [] and app._fx_timer is None


async def test_finishing_a_thread_rises(tmp_path, monkeypatch):
    note = _note(tmp_path, "Alpha")
    app = _app(tmp_path)
    toasts, pings = _watch(app, monkeypatch)
    async with app.run_test(size=(60, 30)) as pilot:
        await pilot.pause()
        note.write_text(note.read_text().replace("In Progress", "Done"))
        app._poll()
        await pilot.pause()
        assert toasts == ["Finished · Alpha"] and pings == ["rising"]


async def test_editing_a_thread_without_progress_rewards_nothing(tmp_path, monkeypatch):
    note = _note(tmp_path, "Alpha", "Next: first\n")
    app = _app(tmp_path)
    toasts, pings = _watch(app, monkeypatch)
    async with app.run_test(size=(60, 30)) as pilot:
        await pilot.pause()
        note.write_text(note.read_text().replace("first", "second thing"))
        app._poll()
        await pilot.pause()
        assert toasts == [] and pings == [] and app.effects == []


async def test_w_shows_the_week_and_escape_returns(tmp_path):
    _note(tmp_path, "Alpha", STEPS_ONE)
    app = _app(tmp_path)
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        await pilot.press("w")
        await pilot.pause()
        shown = app.query_one("#map").render().plain
        assert app.view == "week"
        assert "Sun" in shown or "SUN" in shown
        await pilot.press("escape")
        await pilot.pause()
        assert app.view == "map"


async def test_sound_engine_only_exists_when_sound_is_enabled(tmp_path):
    from griot import sound
    _note(tmp_path, "Alpha")
    sound.shutdown()
    app = _app(tmp_path)
    async with app.run_test(size=(60, 30)) as pilot:
        await pilot.pause()
        assert sound.engine() is None      # nothing installed, nothing written for the hook
