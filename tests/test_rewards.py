from datetime import date, datetime
from pathlib import Path

from griot.tasks.model import TaskNote
from griot.threads import rewards
from griot.threads.model import Step, Thread

TODAY = date(2026, 12, 14)


def T(name, state="Moving", **kw) -> Thread:
    return Thread(TaskNote(Path(f"/v/{name}.md"), name, "To Do", 3, TODAY), state, **kw)


def steps(*done) -> tuple[Step, ...]:
    return tuple(Step(f"s{i}", d, datetime(2026, 12, 14, 9) if d else None) for i, d in enumerate(done))


def kinds(prev, cur):
    return [r.kind for r in rewards.diff(prev, cur)]


def test_step_flipped_done_rewards_a_step():
    assert kinds([T("a", steps=steps(True, False))], [T("a", steps=steps(True, True))]) == ["step"]


def test_waiting_to_moving_is_an_unblock():
    assert kinds([T("a", "Waiting")], [T("a", "Moving")]) == ["unblock"]


def test_done_is_a_finish():
    assert kinds([T("a")], [T("a", "Done")]) == ["finish"]


def test_parked_and_killed_both_settle():
    assert kinds([T("a")], [T("a", "Parked")]) == ["settle"]
    assert kinds([T("a", "Waiting")], [T("a", "Killed")]) == ["settle"]


def test_finish_outranks_the_step_that_finished_it():
    prev, cur = [T("a", steps=steps(True, False))], [T("a", "Done", steps=steps(True, True))]
    assert kinds(prev, cur) == ["finish"]


def test_one_reward_per_thread_and_the_reward_names_it():
    prev = [T("a", "Waiting", steps=steps(False)), T("b")]
    cur = [T("a", "Moving", steps=steps(True)), T("b", "Done")]
    got = {r.title: r.kind for r in rewards.diff(prev, cur)}
    assert got == {"a": "unblock", "b": "finish"}


def test_unrelated_edits_reward_nothing():
    prev = [T("a", next="one")]
    assert kinds(prev, [T("a", next="two", waiting_on="Aric", due=TODAY)]) == []


def test_a_step_un_done_rewards_nothing():
    assert kinds([T("a", steps=steps(True))], [T("a", steps=steps(False))]) == []


def test_parked_waking_to_moving_is_not_an_unblock():
    assert kinds([T("a", "Parked")], [T("a", "Moving")]) == []


def test_new_and_vanished_threads_reward_nothing():
    assert kinds([T("a")], [T("b", "Done")]) == []
    assert kinds([T("a")], []) == []


def test_empty_previous_load_rewards_nothing():
    assert kinds([], [T("a", "Done", steps=steps(True))]) == []


def test_every_kind_has_a_toast():
    assert set(rewards.TOAST) == {"step", "unblock", "finish", "settle"}
