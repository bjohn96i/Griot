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


# ------------------------------------------------------------------ rewards --

def snap(canvas):
    return ([list(r) for r in canvas._bits], [list(r) for r in canvas._level])


def _base(ts, effects=(), now=0.0, today=TODAY):
    return scene.draw(ts, [PROJ_A], 60, 24, None, today, effects=effects, now=now)


def _fx(kind, p, born=0.0):
    return scene.Effect(kind, p.path, p.x, p.y, born)


def test_no_effects_draws_exactly_as_before():
    ts = [T("a", project=PROJ_A), T("b", "Waiting")]
    plain, _ = scene.draw(ts, [PROJ_A], 60, 24, None, TODAY)
    assert snap(_base(ts)[0]) == snap(plain)


def test_each_effect_kind_changes_the_canvas_while_live_and_not_after():
    ts = [T("a", project=PROJ_A), T("b", "Waiting")]
    plain, pts = _base(ts)
    p = pts[0]
    for kind in ("step", "unblock", "finish", "settle"):
        live, _ = _base(ts, (_fx(kind, p),), now=0.4)
        assert snap(live) != snap(plain), kind
        gone, _ = _base(ts, (_fx(kind, p),), now=scene.DURATION + 0.01)
        assert snap(gone) == snap(plain), kind


def test_a_finish_effect_draws_for_a_thread_that_is_no_longer_a_point():
    ts = [T("a", project=PROJ_A)]
    plain, pts = _base(ts)
    done = [T("a", "Done", project=PROJ_A)]
    flying, _ = _base(done, (_fx("finish", pts[0]),), now=0.3)
    assert snap(flying) != snap(_base(done)[0])


def test_a_step_effect_lifts_the_core_one_level():
    ts = [T("a", project=PROJ_A)]
    plain, pts = _base(ts)
    live, _ = _base(ts, (_fx("step", pts[0]),), now=0.2)
    cx, cy = plain.width // 2, plain.height // 2
    col, row = cx // 2, cy // 4
    assert live._level[row][col] > plain._level[row][col]


def test_effects_never_raise_on_a_tiny_canvas():
    ts = [T("a"), T("b", "Waiting")]
    canvas, pts = scene.draw(ts, [], 10, 6, None, TODAY)
    for kind in ("step", "unblock", "finish", "settle"):
        scene.draw(ts, [], 10, 6, None, TODAY, effects=(_fx(kind, pts[0]),), now=0.7)


def test_the_core_is_dim_again_the_day_after():
    s = (Step("x", True, datetime(2026, 12, 10, 8)), Step("y", True, datetime(2026, 12, 10, 9)))
    ts = [T("a", steps=s)]
    lit = scene.core_level(scene.today_steps(ts, date(2026, 12, 10)))
    midnight = scene.core_level(scene.today_steps(ts, date(2026, 12, 11)))
    assert midnight == scene.core_level(0) < lit


def test_constellation_draws_labels_with_today_marked():
    s = (Step("x", True, datetime(2026, 12, 14, 8)),)
    ts = [T("a", steps=s), T("b", "Done", changed=datetime(2026, 12, 15, 9))]
    out = scene.constellation(ts, date(2026, 12, 14), 70, 14, theme.PALETTE).plain
    assert "MON" in out and "Tue" in out and "Sun" in out


def test_constellation_survives_a_tiny_pane_and_an_empty_week():
    scene.constellation([], date(2026, 12, 14), 10, 6, theme.PALETTE)
    scene.constellation([T("a", "Done", changed=datetime(2026, 12, 14, 9))],
                        date(2026, 12, 14), 1, 1, theme.PALETTE)


def test_the_changed_ring_takes_its_colour_from_the_changed_token():
    t = T("a", changed=datetime(2026, 12, 10, 8))
    canvas, pts = scene.draw([t], [], 60, 24, None, TODAY)
    palette = {**theme.PALETTE, "changed": "#123456", "accent": "#654321"}
    out = scene.render(canvas, pts, [t], None, palette)
    styles = " ".join(str(s.style) for s in out.spans)
    assert "#123456" in styles and "#654321" not in styles
