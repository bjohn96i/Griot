"""The selected thread, shared between the panes (separate processes) through one file."""
import os
import tempfile
from pathlib import Path

DEFAULT = Path.home() / ".cache" / "griot" / "selection"


def read(store: Path = DEFAULT) -> Path | None:
    try:
        text = store.read_text().strip()
    except (OSError, UnicodeDecodeError):
        return None
    return Path(text) if text else None


def write(path: Path | None, store: Path = DEFAULT) -> None:
    store.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=store.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(str(path) if path else "")
        os.replace(tmp, store)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
