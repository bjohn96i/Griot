from datetime import date, datetime
from pathlib import Path

import pytest

from griot.tasks.model import TaskNote, parse_task
from griot.threads.model import (
    Call,
    Step,
    Thread,
    build,
    derive_state,
    is_changed,
    is_open,
    resolve,
    resolve_link,
    rings,
    steps_done_since,
)


def note(tmp_path, fm: str, name="t.md") -> TaskNote:
    p = tmp_path / name
    p.write_text(f"---\n{fm}\n---\n\nbody\n")
    return parse_task(p)


def thread(tmp_path, fm="Status: To Do", **kw) -> Thread:
    return build(note(tmp_path, fm), projects_path=kw.get("projects_path"),
                 tasks_path=kw.get("tasks_path", tmp_path))


@pytest.mark.parametrize("status,state", [
    ("In Progress", "Moving"), ("To Do", "Moving"), ("Active", "Moving"),
    ("Backlog", "Parked"), ("Paused", "Parked"), ("Done", "Done"),
    ("Cancelled", "Killed"), ("Failed", "Killed"), ("Wibble", "Moving"),
])
def test_status_maps_to_state(tmp_path, status, state):
    assert derive_state(note(tmp_path, f"Status: {status}")) == state


def test_explicit_state_wins(tmp_path):
    assert derive_state(note(tmp_path, "Status: In Progress\nState: Waiting")) == "Waiting"


def test_invalid_state_falls_back_to_status(tmp_path):
    assert derive_state(note(tmp_path, "Status: Paused\nState: Bogus")) == "Parked"


def test_parse_error_note_is_moving(tmp_path):
    p = tmp_path / "x.md"
    p.write_text("nothing")
    assert derive_state(parse_task(p)) == "Moving"


def test_note_without_new_fields_has_clean_defaults(tmp_path):
    t = thread(tmp_path)
    assert (t.project, t.waiting_on, t.waiting_on_path, t.owed_to, t.due, t.next,
            t.next_minutes, t.back_when, t.changed) == (None,) * 9
    assert t.steps == ()


def test_steps_parse_with_done_at(tmp_path):
    t = thread(tmp_path, "Steps:\n  - {name: a, done: true, done_at: 2026-12-10 09:32}\n"
                         "  - {name: b}\n  - {name: c, done: true, done_at: junk}")
    assert t.steps == (Step("a", True, datetime(2026, 12, 10, 9, 32)),
                       Step("b", False, None), Step("c", True, None))


@pytest.mark.parametrize("raw", ['"oops"', "[1, x]", "5"])
def test_bad_steps_are_empty(tmp_path, raw):
    assert thread(tmp_path, f"Steps: {raw}").steps == ()


def test_steps_done_since_counts_only_dated_in_window(tmp_path):
    t = thread(tmp_path, "Steps:\n"
               "  - {name: a, done: true, done_at: 2026-12-09 10:00}\n"
               "  - {name: b, done: true, done_at: 2026-12-01 10:00}\n"
               "  - {name: c, done: true}\n"
               "  - {name: d, done: false, done_at: 2026-12-09 10:00}")
    assert steps_done_since(t, 7, datetime(2026, 12, 10, 12, 0)) == 1


def test_changed_parses_datetime_date_and_garbage(tmp_path):
    assert thread(tmp_path, "Changed: 2026-12-10 09:32").changed == datetime(2026, 12, 10, 9, 32)
    assert thread(tmp_path, "Changed: 2026-12-10").changed == datetime(2026, 12, 10)
    assert thread(tmp_path, "Changed: garbage").changed is None


def test_due_and_back_when(tmp_path):
    t = thread(tmp_path, "Due: 2026-12-12\nBack When: 2026-12-14")
    assert t.due == date(2026, 12, 12) and t.back_when == date(2026, 12, 14)
    assert thread(tmp_path, "Back When: someone asks").back_when == "someone asks"


def test_next_not_truncated_and_minutes_int(tmp_path):
    long = "When the standup ends then seed the partial keys for all sports today"
    t = thread(tmp_path, f"Next: {long}\nNext Minutes: 25")
    assert t.next == long and t.next_minutes == 25
    assert thread(tmp_path, "Next Minutes: soon").next_minutes is None


def test_resolve_link_forms_and_layouts(tmp_path):
    (tmp_path / "Lurk.md").write_text("x")
    (tmp_path / "Dir").mkdir()
    (tmp_path / "Dir" / "Dir.md").write_text("x")
    assert resolve_link("[[Lurk]]", tmp_path) == tmp_path / "Lurk.md"
    assert resolve_link("[[Lurk|the project]]", tmp_path) == tmp_path / "Lurk.md"
    assert resolve_link("[[Lurk#Goals]]", tmp_path) == tmp_path / "Lurk.md"
    assert resolve_link("[[Dir]]", tmp_path) == tmp_path / "Dir" / "Dir.md"
    assert resolve_link("[[Missing]]", tmp_path) is None
    assert resolve_link("[[Lurk]]", None) is None
    assert resolve_link("plain text", tmp_path) is None
    assert resolve_link("[[../Lurk]]", tmp_path / "Dir") is None


def test_project_and_waiting_links_resolve(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "Lurk.md").write_text("x")
    (tmp_path / "Other task.md").write_text("x")
    t = thread(tmp_path, 'Project: "[[Lurk]]"\nWaiting On: "[[Other task]]"', projects_path=proj)
    assert t.project == proj / "Lurk.md"
    assert (t.waiting_on, t.waiting_on_path) == ("Other task", tmp_path / "Other task.md")


def test_unquoted_link_yaml_nested_list_still_resolves(tmp_path):
    (tmp_path / "Other task.md").write_text("x")
    t = thread(tmp_path, "Waiting On: [[Other task]]")
    assert t.waiting_on_path == tmp_path / "Other task.md"


def test_waiting_on_person_is_just_text(tmp_path):
    t = thread(tmp_path, "Waiting On: Aric")
    assert (t.waiting_on, t.waiting_on_path) == ("Aric", None)


def test_is_changed():
    n = TaskNote(Path("x.md"), "x", "To Do", 3, None)
    seen = datetime(2026, 12, 10, 9, 0)
    mk = lambda c: Thread(n, "Moving", changed=c)
    assert is_changed(mk(datetime(2026, 12, 10, 9, 1)), seen)
    assert not is_changed(mk(datetime(2026, 12, 10, 9, 0)), seen)
    assert is_changed(mk(seen), None)
    assert not is_changed(mk(None), seen)


def test_is_open():
    n = TaskNote(Path("x.md"), "x", "To Do", 3, None)
    assert [is_open(Thread(n, s)) for s in ("Moving", "Waiting", "Parked", "Done", "Killed")] \
        == [True, True, True, False, False]


def _t(project, state="Moving"):
    n = TaskNote(Path(f"{project}-{state}.md"), "x", "To Do", 3, None)
    return Thread(n, state, project=Path(f"{project}.md") if project else None)


def _many(**counts):
    return [_t(p) for p, c in counts.items() for _ in range(c)]


def test_rings_top_four_ties_by_name():
    ts = _many(A=5, B=4, C=3, E=2, D=2, F=1)
    assert rings(ts, []) == [Path(f"{p}.md") for p in "ABCD"]


def test_rings_pin_takes_slot_first_and_skips_missing():
    ts = _many(A=5, B=4, C=3, D=2, Tiny=1)
    assert rings(ts, ["tiny", "Ghost"]) == [Path(f"{p}.md") for p in ("Tiny", "A", "B", "C")]


def test_rings_ignore_closed_and_projectless():
    ts = _many(A=1) + [_t("B", "Done"), _t("C", "Killed"), _t(None)]
    assert rings(ts, []) == [Path("A.md")]


def test_resolve_defaults_and_validation(tmp_path):
    r = resolve({}, "", tmp_path, "Swish Analytics/Tasks")
    assert r == {"enabled": False, "pin": [], "projects_path": tmp_path / "Swish Analytics/Ongoing Projects"}
    r = resolve({"enabled": True, "pin": ["Lurk"]}, "Projects", tmp_path, "Swish Analytics/Tasks")
    assert r["enabled"] and r["pin"] == ["Lurk"] and r["projects_path"] == tmp_path / "Projects"
    with pytest.raises(ValueError):
        resolve({"pin": "Lurk"}, "", tmp_path, "T")


def test_calls_parse_with_suggestion(tmp_path):
    t = thread(tmp_path, "Calls:\n  - question: Which store?\n    options: [Redis, Postgres]\n    suggest: Redis")
    assert t.calls == (Call("Which store?", ("Redis", "Postgres"), "Redis"),)


def test_calls_tolerate_junk(tmp_path):
    t = thread(tmp_path, "Calls:\n  - options: [a, b]\n  - question: Q\n    options: oops\n"
                         "  - question: R\n    options: [a, '', 5]\n  - nope")
    assert t.calls == (Call("Q", (), None), Call("R", ("a", "5"), None))
    assert thread(tmp_path, "Calls: nope").calls == ()
    assert thread(tmp_path).calls == ()
