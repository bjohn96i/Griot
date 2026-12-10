from datetime import datetime

from griot.threads import estimates
from griot.threads.estimates import Bite


def block(when, actual, est=None):
    est_line = f"- est: {est} min\n" if est is not None else ""
    return f"### {when} · {actual} min\n- changed: x\n{est_line}- next: y\n"


def note(*blocks):
    return "---\nStatus: To Do\n---\nbody\n\n## Sessions\n" + "".join(blocks)


def test_block_with_both_numbers_is_a_bite():
    out = estimates.bites(note(block("2026-12-10 09:32", 32, est=25)))
    assert out == [Bite(datetime(2026, 12, 10, 9, 32), 25, 32)]


def test_missing_either_number_is_not_a_bite():
    text = note(block("2026-12-10 09:32", 32), "### 2026-12-09 09:00\n- est: 20 min\n")
    assert estimates.bites(text) == []


def test_zero_estimate_or_actual_is_skipped():
    text = note(block("2026-12-10 09:32", 32, est=0), block("2026-12-09 09:00", 0, est=20))
    assert estimates.bites(text) == []


def test_no_sessions_heading_or_junk_is_empty():
    assert estimates.bites("no frontmatter at all") == []
    assert estimates.bites(note("### 2026-13-99 99:99 · 5 min\n- est: 5 min\n")) == [Bite(None, 5, 5)]


def test_newest_first_even_when_blocks_are_in_file_order():
    text = note(block("2026-12-10 09:00", 30, est=20), block("2026-12-08 09:00", 10, est=10))
    assert [b.when.day for b in estimates.bites(text)] == [10, 8]


def B(est, actual, day=1):
    return Bite(datetime(2026, 12, day), est, actual)


def test_ratio_is_median_actual_over_estimate():
    assert estimates.ratio([B(10, 10), B(10, 20), B(10, 13)]) == 1.3


def test_ratio_defaults_to_one_and_clamps():
    assert estimates.ratio([]) == 1.0
    assert estimates.ratio([B(10, 100)]) == 3.0
    assert estimates.ratio([B(100, 10)]) == 0.5


def test_ratio_uses_only_the_newest_ten():
    old = [B(10, 100, day=1)] * 10
    new = [B(10, 10, day=20)] * 10
    assert estimates.ratio(old + new) == 1.0


def test_target_pads_and_rounds_up_to_five():
    assert estimates.target(20, 1.3) == 30
    assert estimates.target(20, 1.0) == 20
    assert estimates.target(21, 1.0) == 25


def test_target_refuses_to_invent_or_overflow():
    assert estimates.target(None, 1.3) is None
    assert estimates.target(0, 1.3) is None
    assert estimates.target(-5, 1.3) is None
    assert estimates.target(9999, 1.3) == 240


def test_collect_reads_every_note(tmp_path):
    (tmp_path / "a.md").write_text(note(block("2026-12-10 09:00", 30, est=20)))
    (tmp_path / "b.md").write_text(note(block("2026-12-11 09:00", 12, est=10)))
    (tmp_path / "bad.md").write_bytes(b"\xff\xfe")
    assert [b.when.day for b in estimates.collect(tmp_path)] == [11, 10]
    assert estimates.collect(tmp_path / "missing") == []
