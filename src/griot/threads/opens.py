"""Local open log: which threads you open, and when. Lives on this machine, not in the vault."""
import json
import os
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

DEFAULT_STORE = Path.home() / ".cache" / "griot" / "opens.json"
RETENTION_DAYS = 30
INTEREST_DAYS = 14
HALF_LIFE_DAYS = 4.0         # same as heat
CIRCLING_OPENS = 4
CIRCLING_DAYS = 7


def _load(store: Path) -> dict[str, list[datetime]]:
    try:
        raw = json.loads(store.read_text())["opens"]
        return {k: [datetime.fromisoformat(t) for t in v] for k, v in raw.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def _opens(path: Path, store: Path) -> list[datetime]:
    return _load(store).get(str(path), [])


def record(path: Path, now: datetime, store: Path = DEFAULT_STORE) -> None:
    data = _load(store)
    cutoff = now - timedelta(days=RETENTION_DAYS)
    data = {k: [t for t in v if t >= cutoff] for k, v in data.items()}
    data = {k: v for k, v in data.items() if v}
    data.setdefault(str(path), []).append(now)
    payload = {"opens": {k: [t.isoformat() for t in v] for k, v in data.items()}}
    store.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=store.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(payload, f)
        os.replace(tmp, store)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def seen(path: Path, store: Path = DEFAULT_STORE) -> datetime | None:
    ts = _opens(path, store)
    return max(ts) if ts else None


def opens_in(path: Path, days: int, now: datetime, store: Path = DEFAULT_STORE) -> int:
    cutoff = now - timedelta(days=days)
    return sum(1 for t in _opens(path, store) if t >= cutoff)


def interest(path: Path, now: datetime, store: Path = DEFAULT_STORE) -> float:
    cutoff = now - timedelta(days=INTEREST_DAYS)
    return sum(
        0.5 ** (max((now - t).total_seconds(), 0) / 86400 / HALF_LIFE_DAYS)
        for t in _opens(path, store) if t >= cutoff
    )


def is_circling(path: Path, steps_done_since: int, now: datetime,
                store: Path = DEFAULT_STORE) -> bool:
    return steps_done_since == 0 and opens_in(path, CIRCLING_DAYS, now, store) >= CIRCLING_OPENS
