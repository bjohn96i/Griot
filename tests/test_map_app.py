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
