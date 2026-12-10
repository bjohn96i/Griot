import os
from pathlib import Path

import pytest

from griot.threads import selection


def test_round_trip(tmp_path):
    store = tmp_path / "sel"
    p = Path("/v/My Vault/Task: one.md")
    selection.write(p, store)
    assert selection.read(store) == p


def test_missing_or_empty_is_none(tmp_path):
    store = tmp_path / "sel"
    assert selection.read(store) is None
    selection.write(None, store)
    assert selection.read(store) is None


def test_write_creates_parent_dir(tmp_path):
    store = tmp_path / "a" / "b" / "sel"
    selection.write(Path("/x.md"), store)
    assert selection.read(store) == Path("/x.md")


def test_failed_replace_leaves_original_and_no_temp(tmp_path, monkeypatch):
    store = tmp_path / "sel"
    selection.write(Path("/old.md"), store)
    monkeypatch.setattr(os, "replace", lambda *a: (_ for _ in ()).throw(OSError("boom")))
    with pytest.raises(OSError):
        selection.write(Path("/new.md"), store)
    monkeypatch.undo()
    assert selection.read(store) == Path("/old.md")
    assert [f.name for f in tmp_path.iterdir()] == ["sel"]
