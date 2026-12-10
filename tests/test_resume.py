from datetime import datetime

from griot.threads.resume import Trail, last_trail, trail_prompt

CANON = """## Sessions
### 2026-12-10 09:32 · 32 min
- changed: partial keys pass on 3 sports
- need: stage access from Aric
- next: confirm on stage
- trail: seeded partial keys · cold-started poller · asserted rehydration · cache_helper.py:212
"""


def test_canonical_block():
    t = last_trail("# T\n\n" + CANON)
    assert t == Trail(
        when=datetime(2026, 12, 10, 9, 32), minutes=32,
        changed="partial keys pass on 3 sports", need="stage access from Aric",
        next="confirm on stage",
        trail=("seeded partial keys", "cold-started poller", "asserted rehydration",
               "cache_helper.py:212"),
        last_file="cache_helper.py:212",
    )


def test_only_newest_block_is_read():
    older = "### 2026-12-09 10:00 · 10 min\n- changed: OLD THING\n- next: old\n"
    t = last_trail(CANON + older)
    assert "OLD" not in repr(t) and t.next == "confirm on stage"


def test_no_heading_or_no_block_is_none():
    assert last_trail("# T\nbody") is None
    assert last_trail("## Sessions\n\nnothing yet\n") is None


def test_partial_block():
    t = last_trail("## Sessions\n### 2026-12-10 09:32 · 5 min\n- next: do it\n")
    assert (t.next, t.changed, t.need, t.trail, t.last_file) == ("do it", None, None, (), None)


def test_stops_at_next_section():
    t = last_trail(CANON + "\n## Notes\n- next: NOT MINE\n")
    assert t.next == "confirm on stage"


def test_blank_lines_inside_block_tolerated():
    t = last_trail("## Sessions\n### 2026-12-10 09:32 · 5 min\n\n- next: a\n\n- need: b\n")
    assert (t.next, t.need) == ("a", "b")


def test_last_file_only_when_it_looks_like_file_line():
    t = last_trail("## Sessions\n### 2026-12-10 09:32 · 5 min\n- trail: did a thing · and another\n")
    assert t.last_file is None


def test_frontmatter_text_parses_same():
    assert last_trail("---\nStatus: To Do\n---\n" + CANON).next == "confirm on stage"


def test_bad_header_keeps_block_without_when():
    t = last_trail("## Sessions\n### yesterday-ish\n- next: a\n")
    assert t.when is None and t.minutes is None and t.next == "a"


def test_trail_prompt_includes_fields_and_omits_missing():
    p = trail_prompt(last_trail(CANON))
    for s in ("2026-12-10", "seeded partial keys", "cache_helper.py:212", "confirm on stage"):
        assert s in p
    q = trail_prompt(last_trail("## Sessions\n### 2026-12-10 09:32 · 5 min\n- next: do it\n"))
    assert "do it" in q and "None" not in q


def test_impossible_date_in_header_does_not_raise():
    t = last_trail("## Sessions\n### 2026-13-45 99:99 · 5 min\n- next: a\n")
    assert t.when is None and t.next == "a"
