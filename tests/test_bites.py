from datetime import date
from pathlib import Path

from griot.tasks.model import TaskNote
from griot.threads.bites import pick
from griot.threads.model import Thread

TODAY = date(2026, 12, 10)


def T(name, state="Moving", priority=3, **kw) -> Thread:
    n = TaskNote(Path(f"{name}.md"), name, "To Do", priority, TODAY)
    return Thread(n, state, **kw)


def P(name):
    return Path(f"{name}.md")


def test_empty():
    assert pick([], TODAY) == (None, None)


def test_urgent_owed_by_due_none_last():
    a = T("a", owed_to="Corey", due=date(2026, 12, 15))
    b = T("b", owed_to="Aric", due=date(2026, 12, 12))
    c = T("c", owed_to="Sam")
    hi = T("hi", priority=1)
    assert pick([hi, c, a, b], TODAY)[0] is b
    assert pick([hi, c, a], TODAY)[0] is a
    assert pick([hi, c], TODAY)[0] is c


def test_unblocked_beats_higher_priority_plain_moving():
    blocker = T("blocker", "Done")
    freed = T("freed", priority=4, waiting_on="blocker", waiting_on_path=P("blocker"))
    hi = T("hi", priority=1)
    assert pick([hi, blocker, freed], TODAY)[0] is freed


def test_still_waiting_on_open_thread_is_not_unblocked():
    blocker = T("blocker")
    stuck = T("stuck", priority=4, waiting_on_path=P("blocker"))
    hi = T("hi", priority=2)
    assert pick([stuck, blocker, hi], TODAY)[0] is hi


def test_plain_urgent_is_highest_priority_then_title():
    a, b, c = T("b", priority=2), T("a", priority=2), T("c", priority=1)
    assert pick([a, b, c], TODAY)[0] is c
    assert pick([a, b], TODAY)[0] is b


def test_closed_and_parked_never_picked():
    ts = [T("p", "Parked"), T("d", "Done"), T("k", "Killed"),
          T("p2", "Parked", owed_to="X")]
    assert pick(ts, TODAY, scores={P("p"): 5.0}) == (None, None)


def test_interesting_is_top_score_excluding_urgent_and_circling():
    urgent = T("urgent", priority=1)
    hot = T("hot", priority=4)
    circ = T("circ", priority=4)
    cool = T("cool", priority=4)
    scores = {P("urgent"): 9.0, P("hot"): 2.0, P("circ"): 8.0, P("cool"): 0.5}
    u, i = pick([urgent, hot, circ, cool], TODAY, scores, circling={P("circ")})
    assert (u, i) == (urgent, hot)


def test_no_scores_means_no_interesting():
    assert pick([T("a"), T("b")], TODAY)[1] is None
    assert pick([T("a"), T("b")], TODAY, scores={P("a"): 0.0})[1] is None


def test_never_the_same_thread_twice():
    only = T("only")
    assert pick([only], TODAY, scores={P("only"): 3.0}) == (only, None)


def test_lone_circling_thread_is_not_interesting():
    a, b = T("a", priority=1), T("b")
    assert pick([a, b], TODAY, {P("b"): 7.0}, circling={P("b")})[1] is None
