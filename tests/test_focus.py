import json
import os
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from griot.tasks.model import TaskNote
from griot.threads import focus
from griot.threads.model import Step, Thread

NOW = datetime(2026, 12, 10, 10, 0)


def thread(title="Settle load test", steps=()):
    n = TaskNote(Path(f"/v/{title}.md"), title, "To Do", 3, None)
    return Thread(n, "Moving", steps=steps)


def test_round_trip(tmp_path):
    s = tmp_path / "f.json"
    focus.start(Path("/v/A.md"), "A", 30, NOW, s)
    f = focus.read(NOW + timedelta(minutes=5), s)
    assert (f.path, f.title, f.minutes, f.started) == (Path("/v/A.md"), "A", 30, NOW)


def test_no_minutes_round_trips_as_none(tmp_path):
    s = tmp_path / "f.json"
    focus.start(Path("/v/A.md"), "A", None, NOW, s)
    assert focus.read(NOW, s).minutes is None


@pytest.mark.parametrize("content", [None, "", "{", "[]", '{"path": 3}', '{"path": "/a", "title": "t", "started": "nope"}'])
def test_corrupt_or_missing_is_no_focus(tmp_path, content):
    s = tmp_path / "f.json"
    if content is not None:
        s.write_text(content)
    assert focus.read(NOW, s) is None


def test_stale_focus_is_ignored_and_removed(tmp_path):
    s = tmp_path / "f.json"
    focus.start(Path("/v/A.md"), "A", 30, NOW, s)
    assert focus.read(NOW + timedelta(hours=4, minutes=1), s) is None
    assert not s.exists()


def test_stop_removes_and_tolerates_missing(tmp_path):
    s = tmp_path / "f.json"
    focus.start(Path("/v/A.md"), "A", 30, NOW, s)
    focus.stop(s)
    focus.stop(s)
    assert focus.read(NOW, s) is None


def f(minutes=30):
    return focus.Focus(Path("/v/A.md"), "A", NOW, minutes)


def test_remaining_and_over_by():
    assert focus.remaining(f(), NOW + timedelta(minutes=18)) == 12
    assert focus.remaining(f(), NOW + timedelta(minutes=45)) == -15
    assert focus.remaining(f(None), NOW) is None
    assert focus.elapsed(f(), NOW + timedelta(minutes=18, seconds=40)) == 18


def test_status_line_full():
    steps = (Step("a", True), Step("b", True), Step("c", False), Step("d", False), Step("e", False))
    out = focus.status_line(f(), thread(steps=steps), NOW + timedelta(minutes=18))
    assert out == "Now: Settle load test · step 3/5 · 12 min left"


def test_status_line_without_steps_or_minutes():
    assert focus.status_line(f(None), thread(), NOW) == "Now: Settle load test"


def test_status_line_over_target_and_all_steps_done():
    steps = (Step("a", True), Step("b", True))
    out = focus.status_line(f(), thread(steps=steps), NOW + timedelta(minutes=33))
    assert out == "Now: Settle load test · step 2/2 · over by 3 min"


def test_status_line_with_no_thread_uses_the_focus_title():
    assert focus.status_line(f(), None, NOW + timedelta(minutes=10)).startswith("Now: A · 20 min left")


def test_main_status_line_prints_one_line_or_nothing(tmp_path, capsys, monkeypatch):
    s = tmp_path / "f.json"
    tasks = tmp_path / "Tasks"
    tasks.mkdir()
    (tasks / "A.md").write_text("---\nStatus: To Do\nSteps:\n  - name: a\n    done: true\n  - name: b\n    done: false\n---\n")
    focus.start(tasks / "A.md", "A", 30, NOW, s)
    assert focus.main(["status-line"], store=s, now=NOW + timedelta(minutes=10)) == 0
    assert capsys.readouterr().out == "Now: A · step 2/2 · 20 min left\n"
    focus.main(["stop"], store=s)
    focus.main(["status-line"], store=s, now=NOW)
    assert capsys.readouterr().out == ""


def test_main_status_line_survives_a_deleted_thread(tmp_path, capsys):
    s = tmp_path / "f.json"
    focus.start(tmp_path / "gone.md", "Gone", 30, NOW, s)
    focus.main(["status-line"], store=s, now=NOW + timedelta(minutes=5))
    assert capsys.readouterr().out == "Now: Gone · 25 min left\n"


def test_zero_or_negative_minutes_read_as_no_target(tmp_path):
    s = tmp_path / "f.json"
    for bad in (0, -5):
        focus.start(Path("/v/A.md"), "A", bad, NOW, s)
        assert focus.read(NOW, s).minutes is None
