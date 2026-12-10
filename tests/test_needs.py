from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from griot.tasks.model import TaskNote
from griot.tasks.needs import build_needs
from griot.threads import opens
from griot.threads.model import Call, Step, Thread

NOW = datetime(2026, 12, 10, 12, 0)
TODAY = NOW.date()


@pytest.fixture
def store(tmp_path):
    return tmp_path / "opens.json"


def T(name, state="Moving", priority=3, **kw) -> Thread:
    return Thread(TaskNote(Path(f"{name}.md"), name, "To Do", priority, TODAY), state, **kw)


def names(ts):
    return [t.note.title for t in ts]


def test_empty(store):
    n = build_needs([], TODAY, NOW, store)
    assert (n.urgent, n.interesting, n.owed, n.changed, n.today_steps) == (None, None, (), (), 0)
    assert n.circling == frozenset()


def test_owed_sorted_by_due_open_only_and_includes_parked(store):
    a = T("a", owed_to="X", due=date(2026, 12, 20))
    b = T("b", owed_to="X", due=date(2026, 12, 12))
    c = T("c", "Parked", owed_to="X")
    d = T("d", "Done", owed_to="X")
    hi = T("hi", priority=1)
    n = build_needs([hi, a, b, c, d], TODAY, NOW, store)
    assert names(n.owed) == ["a", "c"]          # b is the urgent bite, deduped out
    assert n.urgent is b


def test_changed_newest_first_capped_at_five_and_seen_excludes(store):
    base = datetime(2026, 12, 10, 8, 0)
    ts = [T(f"t{i}", changed=base + timedelta(minutes=i)) for i in range(7)]
    ts.append(T("quiet", changed=base))
    opens.record(Path("quiet.md"), base + timedelta(hours=1), store)   # seen after change
    n = build_needs(ts, TODAY, NOW, store)
    assert names(n.changed) == ["t6", "t5", "t4", "t3", "t2"]


def test_changed_excludes_closed_and_bite_picks(store):
    when = datetime(2026, 12, 10, 8, 0)
    urgent = T("urgent", priority=1, changed=when)
    other = T("other", priority=3, changed=when)
    done = T("done", "Done", changed=when)
    n = build_needs([urgent, other, done], TODAY, NOW, store)
    assert n.urgent is urgent
    assert names(n.changed) == ["other"]


def test_never_opened_changed_thread_counts(store):
    assert names(build_needs([T("a", priority=1), T("b", changed=NOW)], TODAY, NOW, store).changed) == ["b"]


def test_today_steps_counts_only_today_and_dated(store):
    steps = (Step("a", True, datetime(2026, 12, 10, 9, 0)),
             Step("b", True, datetime(2026, 12, 9, 23, 59)),
             Step("c", True, None), Step("d", False, None))
    n = build_needs([T("x", steps=steps), T("y", steps=steps[:1])], TODAY, NOW, store)
    assert n.today_steps == 2


def test_circling_and_interesting_use_recorded_opens(store):
    for d in (0, 1, 2, 3):
        opens.record(Path("stuck.md"), NOW - timedelta(days=d), store)
    opens.record(Path("fav.md"), NOW, store)
    n = build_needs([T("top", priority=1), T("stuck"), T("fav")], TODAY, NOW, store)
    assert n.circling == {Path("stuck.md")}
    assert n.interesting.note.title == "fav"


def test_opens_store_is_read_once_per_build(store, monkeypatch):
    calls = []
    real = opens._load
    monkeypatch.setattr(opens, "_load", lambda s: calls.append(s) or real(s))
    opens.record(Path("t0.md"), NOW, store)
    calls.clear()
    build_needs([T(f"t{i}") for i in range(10)], TODAY, NOW, store)
    assert len(calls) == 1


def test_calls_listed_for_live_threads_and_not_deduped(store):
    c1, c2 = Call("Which store?", ("Redis", "PG"), "Redis"), Call("Ship Friday?", ("yes", "no"), None)
    urgent = T("urgent", priority=1, calls=(c1, c2))
    parked = T("parked", "Parked", calls=(c1,))
    done = T("done", "Done", calls=(c1,))
    n = build_needs([urgent, parked, done], TODAY, NOW, store)
    assert n.urgent is urgent                       # also shown as a bite
    assert [(t.note.title, c.question) for t, c in n.calls] == [
        ("urgent", "Which store?"), ("urgent", "Ship Friday?")]
