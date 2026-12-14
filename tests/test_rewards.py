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


# ----------------------------------------------------------------- the week --

MON = date(2026, 12, 14)


def at(day: int, hour=9) -> datetime:
    return datetime(2026, 12, day, hour)


def test_week_starts_on_monday():
    assert rewards.week_start(date(2026, 12, 14)) == MON           # a Monday
    assert rewards.week_start(date(2026, 12, 16)) == MON           # Wednesday
    assert rewards.week_start(date(2026, 12, 20)) == MON           # Sunday
    assert rewards.week_start(date(2026, 12, 13)) == date(2026, 12, 7)


def test_week_counts_steps_on_the_day_they_were_done():
    s = (Step("a", True, at(14)), Step("b", True, at(14, 15)), Step("c", True, at(16)),
         Step("d", False), Step("e", True, None))
    days = rewards.week([T("a", steps=s)], date(2026, 12, 16))
    assert [d.steps for d in days] == [2, 0, 1, 0, 0, 0, 0]
    assert [d.day for d in days] == [MON.replace(day=14 + i) for i in range(7)]


def test_last_weeks_steps_are_not_in_this_week():
    s = (Step("a", True, at(13)), Step("b", True, at(21)))
    assert [d.steps for d in rewards.week([T("a", steps=s)], date(2026, 12, 16))] == [0] * 7


def test_a_finished_thread_lands_on_its_changed_day_else_its_last_step():
    by_changed = T("a", "Done", changed=at(15))
    by_step = T("b", "Done", steps=(Step("s", True, at(17)),))
    neither = T("c", "Done")
    open_one = T("d", "Moving", changed=at(15))
    days = rewards.week([by_changed, by_step, neither, open_one], date(2026, 12, 18))
    assert [d.finished for d in days] == [[], ["a"], [], ["b"], [], [], []]
