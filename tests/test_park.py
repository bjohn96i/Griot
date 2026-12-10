from datetime import date, datetime
from pathlib import Path

import pytest

from griot.config import Config
from griot.tasks.model import parse_task
from griot.threads import park
from griot.threads.model import build

NOW = datetime(2026, 12, 10, 12, 0)        # a Thursday
TODAY = NOW.date()


def note(tmp_path, fm="Status: In Progress", name="t.md", body="body\n") -> Path:
    p = tmp_path / name
    p.write_text(f"---\n{fm}\n---\n{body}")
    return p


def fm_of(p: Path):
    n = parse_task(p)
    assert not n.parse_error, p.read_text()
    return n.meta


# --- chips -------------------------------------------------------------------

def test_chips_in_order_with_everything():
    cs = park.chips("Aric", ("Standup", date(2026, 12, 11)), TODAY)
    assert [(c.label, c.value) for c in cs] == [
        ("after Standup", date(2026, 12, 11)),
        ("next Monday", date(2026, 12, 14)),
        ("when Aric replies", "when Aric replies"),
        ("someone asks", "someone asks"),
    ]


def test_chips_without_event_or_waiting_on():
    assert [c.label for c in park.chips(None, None, TODAY)] == ["next Monday", "someone asks"]


def test_next_monday_is_strictly_after_today():
    assert park.chips(None, None, date(2026, 12, 14))[0].value == date(2026, 12, 21)
    assert park.chips(None, None, date(2026, 12, 13))[0].value == date(2026, 12, 14)   # Sunday


def test_parse_custom():
    assert park.parse_custom(" 2026-12-14 ") == date(2026, 12, 14)
    assert park.parse_custom("after the offsite") == "after the offsite"


# --- calendar ----------------------------------------------------------------

def test_next_event_skips_started_and_takes_first_upcoming():
    text = ("2026-12-10 at 09:00 - 09:30 ~ Standup\n"
            "2026-12-10 at 15:00 - 16:00 ~ Review\n"
            "2026-12-11 ~ Holiday\n")
    assert park.parse_next_event(text, NOW) == ("Review", date(2026, 12, 10))


def test_next_event_all_day_today_is_skipped_but_tomorrow_counts():
    assert park.parse_next_event("2026-12-10 ~ Offsite\n2026-12-11 ~ Holiday\n", NOW) == ("Holiday", date(2026, 12, 11))


@pytest.mark.parametrize("text", ["", "junk\nmore junk", "2026-12-10 at 09:00 ~ "])
def test_next_event_junk_is_none(text):
    assert park.parse_next_event(text, NOW) is None


def test_next_event_survives_missing_or_failing_icalbuddy():
    def missing(*a, **k):
        raise FileNotFoundError
    class Bad:
        returncode, stdout = 1, "error: No calendars."
    assert park.next_event(NOW, run=missing) is None
    assert park.next_event(NOW, run=lambda *a, **k: Bad()) is None


# --- park / kill -------------------------------------------------------------

def test_park_writes_state_back_when_and_next_in_one_go(tmp_path):
    p = note(tmp_path)
    park.park(p, date(2026, 12, 14), "When Monday starts, then rerun it")
    m = fm_of(p)
    assert (m["State"], m["Back When"], m["Next"]) == ("Parked", date(2026, 12, 14), "When Monday starts, then rerun it")


def test_park_requires_a_trigger(tmp_path):
    p = note(tmp_path)
    before = p.read_text()
    with pytest.raises(ValueError):
        park.park(p, "  ", None)
    assert p.read_text() == before


def test_tricky_text_round_trips(tmp_path):
    p = note(tmp_path)
    tricky = 'when Zoë says: "go" # now'
    park.park(p, tricky, tricky)
    m = fm_of(p)
    assert m["Back When"] == tricky and m["Next"] == tricky and m["State"] == "Parked"


def test_park_keeps_every_other_byte(tmp_path):
    p = note(tmp_path, "Status: In Progress\nPriority: 2", body="\n# T\n\ntext  \n")
    park.park(p, "someone asks", None)
    assert p.read_text().endswith("---\n\n# T\n\ntext  \n")


def test_kill(tmp_path):
    p = note(tmp_path)
    park.kill(p)
    assert fm_of(p)["State"] == "Killed"


def test_park_on_missing_or_frontmatterless_note_fails_cleanly(tmp_path):
    with pytest.raises(OSError):
        park.park(tmp_path / "gone.md", "someone asks", None)
    q = tmp_path / "q.md"
    q.write_text("plain\n")
    with pytest.raises(ValueError):
        park.kill(q)
    assert q.read_text() == "plain\n"


# --- wake --------------------------------------------------------------------

def _wake(tmp_path, today=TODAY):
    notes = [parse_task(p) for p in sorted(tmp_path.glob("*.md"))]
    return park.wake(notes, today, NOW)


def test_wake_returns_due_date_triggers_to_moving_once(tmp_path):
    p = note(tmp_path, "State: Parked\nBack When: 2026-12-10", "due.md")
    assert _wake(tmp_path) == [p]
    m = fm_of(p)
    assert m["State"] == "Moving" and m["Changed"] == "2026-12-10 12:00"
    assert _wake(tmp_path) == []


def test_wake_leaves_everything_else_alone(tmp_path):
    files = {
        "future.md": "State: Parked\nBack When: 2026-12-11",
        "text.md": "State: Parked\nBack When: someone asks",
        "moving.md": "State: Moving\nBack When: 2026-12-01",
        "done.md": "State: Done\nBack When: 2026-12-01",
        "killed.md": "State: Killed\nBack When: 2026-12-01",
    }
    before = {}
    for name, fm in files.items():
        p = note(tmp_path, fm, name)
        before[name] = p.read_text()
    assert _wake(tmp_path) == []
    assert {n: (tmp_path / n).read_text() for n in files} == before


def test_wake_overdue_date_and_status_derived_park(tmp_path):
    p = note(tmp_path, "Status: Paused\nBack When: 2026-12-01", "old.md")
    assert _wake(tmp_path) == [p]


def test_wake_skips_a_note_it_cannot_write(tmp_path, monkeypatch):
    note(tmp_path, "State: Parked\nBack When: 2026-12-10", "a.md")
    monkeypatch.setattr(park, "set_fields", lambda *a: (_ for _ in ()).throw(OSError("ro")))
    assert _wake(tmp_path) == []


# --- CLI ---------------------------------------------------------------------

def _cfg(tmp_path) -> Config:
    return Config(vault_path=tmp_path, tasks_dir=".", claude_default_dir=tmp_path,
                  redis_tunnel_port=1, latitude=0.0, longitude=0.0, left_percent=20,
                  right_percent=16, repos_dir=tmp_path, startup_prompt="", commands={},
                  jira_base_url="")


def test_cli_chips_lines(tmp_path, capsys):
    p = note(tmp_path, "Waiting On: Aric")
    assert park.main(["chips", str(p)], cfg=_cfg(tmp_path), now=NOW, run=lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError)) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "next Monday\t2026-12-14"
    assert "when Aric replies\twhen Aric replies" in lines


def test_cli_park_and_kill(tmp_path):
    p = note(tmp_path)
    assert park.main(["park", str(p), "2026-12-14", "first step"], cfg=_cfg(tmp_path)) == 0
    assert fm_of(p)["State"] == "Parked" and fm_of(p)["Next"] == "first step"
    assert park.main(["kill", str(p)], cfg=_cfg(tmp_path)) == 0
    assert fm_of(p)["State"] == "Killed"


def test_cli_errors_exit_nonzero_without_traceback(tmp_path, capsys):
    assert park.main(["kill", str(tmp_path / "gone.md")], cfg=_cfg(tmp_path)) == 1
    assert "gone.md" in capsys.readouterr().err


def test_cli_next_prints_the_current_step(tmp_path, capsys):
    p = note(tmp_path, "Next: When standup ends, then seed keys")
    assert park.main(["next", str(p)], cfg=_cfg(tmp_path)) == 0
    assert capsys.readouterr().out == "When standup ends, then seed keys\n"
    q = note(tmp_path, "Status: To Do", name="q.md")
    assert park.main(["next", str(q)], cfg=_cfg(tmp_path)) == 0
    assert capsys.readouterr().out == "\n"


def test_popup_script_dump_lists_chips_custom_and_kill(tmp_path):
    import shutil
    import subprocess

    from griot import theme

    if not shutil.which("uv"):
        pytest.skip("uv not installed")
    p = note(tmp_path, "Waiting On: Aric")
    out = subprocess.run([str(theme.REPO_ROOT / "bin" / "griot-park"), "--dump", str(p)],
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    lines = out.stdout.splitlines()
    assert any(l.startswith("next Monday\t") for l in lines)
    assert "when Aric replies\twhen Aric replies" in lines
    assert "someone asks\tsomeone asks" in lines
    assert lines[-2:] == ["custom…\t__custom__", "✕ Kill\t__kill__"]
