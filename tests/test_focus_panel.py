from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

from griot.status.app import StatusApp
from griot.status.focus_panel import focus_card
from griot.threads import focus
from test_apps import _cfg, _status_fetchers

START = datetime(2026, 12, 10, 10, 0)


def F(minutes=30):
    return focus.Focus(Path("/v/A.md"), "Settle the load-testing position", START, minutes)


def card(now_min=18, minutes=30, nxt="seed keys", ratio=1.0):
    return focus_card(F(minutes), nxt, ratio, START + timedelta(minutes=now_min)).plain


def test_shows_real_clock_elapsed_and_countdown():
    out = card()
    assert "10:18" in out and "18 min in" in out and "12 min left" in out


def test_shows_start_and_target_times_and_done_when():
    out = card()
    assert "10:00" in out and "10:30" in out and "done when: seed keys" in out


def test_bar_drains():
    full, half = card(now_min=0), card(now_min=15)
    assert full.count("█") > half.count("█") > 0
    assert card(now_min=45).count("█") == 0


def test_over_target_is_quiet_not_alarming():
    out = card(now_min=33)
    assert "over by 3 min" in out and "left" not in out


def test_no_minutes_means_elapsed_only():
    out = card(minutes=None)
    assert "18 min in" in out and "left" not in out and "█" not in out and "→" not in out


def test_ratio_shown_only_when_it_is_not_one():
    assert "bites take about 1.3× your guess" in card(ratio=1.3)
    assert "your guess" not in card(ratio=1.0)


def test_no_next_no_done_when():
    assert "done when" not in card(nxt=None)


def _app(tmp_path, enabled=True):
    cfg = replace(_cfg(tmp_path), map={"enabled": enabled})
    return StatusApp(config=cfg, fetchers=_status_fetchers(), focus_store=tmp_path / "focus.json")


async def test_panel_hidden_without_focus_and_shown_with_it(tmp_path):
    (tmp_path / "Tasks").mkdir()
    app = _app(tmp_path)
    async with app.run_test() as pilot:
        panel = app.query_one("#focus")
        assert panel.display is False
        focus.start(tmp_path / "Tasks" / "A.md", "A", 30, datetime.now(), tmp_path / "focus.json")
        panel.refresh_now()
        await pilot.pause()
        assert panel.display is True
        assert "A" in panel.render().plain


async def test_no_panel_when_map_disabled(tmp_path):
    app = _app(tmp_path, enabled=False)
    async with app.run_test() as pilot:
        assert not app.query("#focus")
