from datetime import date, datetime
from pathlib import Path

from griot import theme
from griot.tasks.model import TaskNote
from griot.threads import scene
from griot.threads.model import Step, Thread

TODAY = date(2026, 12, 10)
NOW = datetime(2026, 12, 10, 9, 0)
PROJ_A, PROJ_B = Path("A.md"), Path("B.md")


def T(name, state="Moving", **kw) -> Thread:
    n = TaskNote(Path(f"/v/{name}.md"), name, "To Do", 3, TODAY)
    return Thread(n, state, **kw)


def test_position_is_stable_and_independent_of_other_threads():
    a = T("a", project=PROJ_A)
    one = scene.layout([a], [PROJ_A], 86, 88)
    two = scene.layout([T("zz", project=PROJ_A), a, T("yy")], [PROJ_A], 86, 88)
    pa = next(p for p in two if p.path == a.note.path)
    assert (one[0].x, one[0].y) == (pa.x, pa.y)


def test_ring_is_project_position_else_loose():
    ts = [T("a", project=PROJ_A), T("b", project=PROJ_B), T("c"), T("d", project=Path("gone.md"))]
    pts = {p.path.stem: p.ring for p in scene.layout(ts, [PROJ_A, PROJ_B], 86, 88)}
    assert pts["a"] == 0 and pts["b"] == 1
    assert pts["c"] == pts["d"] == scene.LOOSE


def test_loose_ring_is_outermost():
    import math
    ts = [T("a", project=PROJ_A), T("c")]
    pts = {p.path.stem: p for p in scene.layout(ts, [PROJ_A], 86, 88)}
    r = lambda p: math.hypot(p.x - 43, p.y - 44)
    assert r(pts["c"]) > r(pts["a"])


def test_done_and_killed_are_not_points():
    ts = [T("a"), T("b", "Done"), T("c", "Killed"), T("d", "Parked")]
    assert sorted(p.path.stem for p in scene.layout(ts, [], 86, 88)) == ["a", "d"]


def test_tiny_canvas_draws():
    canvas, pts = scene.draw([T("a"), T("b", "Waiting")], [], 10, 6, None, TODAY)
    assert canvas.cols == 10 and len(pts) == 2


def test_today_steps_counts_only_today():
    s = (Step("x", True, datetime(2026, 12, 10, 8)), Step("y", True, datetime(2026, 12, 9, 8)),
         Step("z", False), Step("w", True, None))
    assert scene.today_steps([T("a", steps=s)], TODAY) == 1


def test_hit_nearest_within_reach_else_none():
    pts = scene.layout([T("a"), T("b", project=PROJ_A)], [PROJ_A], 86, 88)
    a = next(p for p in pts if p.path.stem == "a")
    col, row = int(a.x) // 2, int(a.y) // 4
    assert scene.hit(pts, col, row) == a.path
    assert scene.hit(pts, col, row + 1) == a.path      # within reach
    assert scene.hit(pts, 0, 0) is None


def test_core_brightens_with_steps_done_today():
    assert scene.core_level(0) < scene.core_level(1) < scene.core_level(2) < scene.core_level(4)
    assert scene.core_level(9) == scene.core_level(4)


def _plain(text):
    return text.plain


def test_labels_only_for_moving_waiting_and_selected():
    ts = [T("Alpha", project=PROJ_A), T("Bravo", "Waiting", project=PROJ_A),
          T("Charlie", "Parked", project=PROJ_A), T("Delta", "Parked", project=PROJ_A)]
    canvas, pts = scene.draw(ts, [PROJ_A], 60, 24, None, TODAY)
    out = _plain(scene.render(canvas, pts, ts, None, theme.PALETTE))
    assert "Alpha" in out and "Bravo" in out
    assert "Charlie" not in out and "Delta" not in out
    canvas, pts = scene.draw(ts, [PROJ_A], 60, 24, ts[2].note.path, TODAY)
    out = _plain(scene.render(canvas, pts, ts, ts[2].note.path, theme.PALETTE))
    assert "Charlie" in out and "Delta" not in out


def test_labels_never_overwrite_a_drawn_dot():
    ts = [T(f"Thread{i}", project=PROJ_A) for i in range(12)]
    canvas, pts = scene.draw(ts, [PROJ_A], 60, 24, None, TODAY)
    base = scene.render(canvas, [], [], None, theme.PALETTE).plain
    full = scene.render(canvas, pts, ts, None, theme.PALETTE).plain
    for a, b in zip(base, full):
        if a != " ":
            assert a == b


def test_changed_thread_is_flagged_until_seen():
    t = T("a", changed=datetime(2026, 12, 10, 8))
    assert scene.layout([t], [], 86, 88)[0].changed is True
    assert scene.layout([t], [], 86, 88, seen=lambda p: datetime(2026, 12, 10, 9))[0].changed is False
