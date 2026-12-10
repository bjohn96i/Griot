import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from griot.threads import opens

NOW = datetime(2026, 12, 10, 12, 0)
P = Path("/vault/Tasks/a.md")


@pytest.fixture
def store(tmp_path):
    return tmp_path / "cache" / "opens.json"


def days_ago(n):
    return NOW - timedelta(days=n)


def test_record_then_seen(store):
    opens.record(P, NOW, store)
    assert opens.seen(P, store) == NOW
    assert opens.seen(Path("/other.md"), store) is None


def test_interest_half_life_and_window(store):
    opens.record(P, days_ago(15), store)
    assert opens.interest(P, NOW, store) == 0.0
    opens.record(P, days_ago(4), store)
    assert opens.interest(P, NOW, store) == pytest.approx(0.5)
    opens.record(P, NOW, store)
    assert opens.interest(P, NOW, store) == pytest.approx(1.5)


def test_circling_needs_four_opens_in_seven_days_and_no_steps(store):
    for d in (0, 1, 2, 3):
        opens.record(P, days_ago(d), store)
    assert opens.is_circling(P, 0, NOW, store)
    assert not opens.is_circling(P, 1, NOW, store)


def test_not_circling_with_three_opens_or_old_ones(store):
    for d in (0, 1, 2, 8):
        opens.record(P, days_ago(d), store)
    assert opens.opens_in(P, 7, NOW, store) == 3
    assert not opens.is_circling(P, 0, NOW, store)


def test_record_prunes_past_thirty_days(store):
    opens.record(P, days_ago(31), store)
    opens.record(P, NOW, store)
    assert len(json.loads(store.read_text())["opens"][str(P)]) == 1


def test_corrupt_store_reads_empty_and_is_repaired(store):
    store.parent.mkdir(parents=True)
    store.write_text("{not json")
    assert opens.seen(P, store) is None
    opens.record(P, NOW, store)
    assert opens.seen(P, store) == NOW


def test_wrong_shape_store_reads_empty(store):
    store.parent.mkdir(parents=True)
    store.write_text('["list"]')
    assert opens.interest(P, NOW, store) == 0.0


def test_write_is_atomic_no_temp_left(store):
    opens.record(P, NOW, store)
    assert [f.name for f in store.parent.iterdir()] == ["opens.json"]
