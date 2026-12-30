"""Atomic, byte-preserving frontmatter edits. The one module that writes to the vault."""
import os
import stat
import tempfile
from datetime import date
from pathlib import Path

from griot.tasks.model import split_frontmatter


def set_field(path: Path, field: str, value: str) -> None:
    set_fields(path, {field: value})


def _sep(value: str) -> str:
    """No space after the colon when the value starts on the next line (a block list)."""
    return "" if value.startswith(("\n", "\r\n")) else " "


def set_fields(path: Path, fields: dict[str, str]) -> None:
    """Set several frontmatter fields in ONE atomic write; nothing else changes."""
    # Read with newline="" to preserve CRLF
    with open(path, newline="") as f:
        text = f.read()
    split = split_frontmatter(text)
    if split is None:
        raise ValueError(f"{path} has no frontmatter")
    lines = text.splitlines(keepends=True)
    close = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    eol = "\r\n" if lines[0].endswith("\r\n") else "\n"   # new lines match the file
    for field, value in fields.items():
        prefix = f"{field}:"
        for i in range(1, close):
            if lines[i].startswith(prefix):    # top-level keys only: an indented one is inside a value
                # Preserve the original line terminator (\r\n, \n, or none)
                if lines[i].endswith("\r\n"):
                    terminator = "\r\n"
                elif lines[i].endswith("\n"):
                    terminator = "\n"
                else:
                    terminator = ""
                # The old value may span lines (block scalar, or a list under an empty key):
                # drop those too, or they are left dangling under the new value.
                empty = not lines[i][len(prefix):].strip()
                j = i + 1
                while j < close and (lines[j][:1] in (" ", "\t") or (empty and lines[j].startswith("- "))):
                    j += 1
                del lines[i + 1:j]
                close -= j - i - 1
                lines[i] = f"{field}:{_sep(value)}{value}{terminator}"
                break
        else:
            lines.insert(close, f"{field}:{_sep(value)}{value}{eol}")
            close += 1
    _atomic_write(path, "".join(lines))


def touch(path: Path, today: date) -> None:
    set_field(path, "Last Progress", today.isoformat())


def cycle_priority(path: Path, current: int) -> int:
    new = (current % 5) + 1
    set_field(path, "Priority", str(new))
    return new


def _atomic_write(path: Path, content: str) -> None:
    # Get original file mode
    original_mode = stat.S_IMODE(os.stat(path).st_mode)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".griot-")
    try:
        # Use newline="" to preserve CRLF
        with os.fdopen(fd, "w", newline="") as f:
            f.write(content)
        # Copy original file mode to temp file
        os.chmod(tmp, original_mode)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
