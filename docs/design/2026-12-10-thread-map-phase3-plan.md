# Thread Map Phase 3 — Park with Back When (step-level plan)

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (inline). Steps use `- [ ]`.

**Goal:** `x` on a thread opens a popup to Park it (with a required re-entry trigger) or Kill it. A date trigger brings the thread back to Moving by itself.

**Spec:** `docs/design/2026-12-10-thread-map-design.md` (Park dialog, `Back When`, Decision 3) · **Parent:** `...-plan.md` Phase 3 · baseline 506 passed.

## Rulings (veto any)

1. **Key is `x`, not `p`** (Johnathan). `p` keeps cycling priority; nothing existing moves. `x` does nothing unless `[map].enabled`.
2. **Park/Kill/return write `State` only.** `Status` is left alone (it is a vault convention other tooling reads), so with the map on, a parked or killed thread can still show under its old `Status` in the `f` list views. Phase 0 skills can sync `Status`.
3. **Return writes `State: Moving` and `Changed: <now>`** (so it surfaces under Since yesterday: the "amber back" marker until Phase 4 draws the ring). `Back When` is left as written.
4. **Free-text values are written as quoted YAML strings** (`json.dumps`), so a colon or `#` in a custom trigger can't break the note's frontmatter.
5. **`after <next calendar event>` uses `icalBuddy`** and is simply omitted when it is missing, errors, or finds nothing. I cannot test it against real output here: `icalBuddy` reports "No calendars" on this machine. The parser is tolerant and unit-tested on sample strings only.
6. **Non-date triggers are flagged by `/griot:brief`** — that is a MindVault (Phase 0) change; added to the parent plan's Phase 0 list.
7. **Wake also runs when the date changes** (`_poll` rescans on a new day), so a pane left open overnight still returns due threads.
8. **Writer** replaces a key's whole multi-line value and matches only top-level keys (found in review).
9. **Rewards** ("both play the reward") are Phase 6.

## Review Focus

- A custom trigger containing `: `, `#`, quotes or non-ASCII leaves the note parseable.
- Writes leave every other byte (CRLF, other fields, body) untouched; a note without a trailing newline still works.
- Parking a note that has no frontmatter, or has been deleted since the popup opened, fails cleanly (no traceback in the popup, no partial write).
- A parked thread whose `Back When` is today wakes exactly once, not on every rescan.
- Waking never touches Done/Killed threads or non-date triggers.

## Files

`src/griot/tasks/writer.py` (add `set_fields`), `src/griot/threads/park.py` (create), `src/griot/tasks/app.py` + `detail.py` (modify), `bin/griot-park` (create), `bin/griot` (nothing to bind: the popup is opened by the app), tests: `tests/test_writer.py`, `tests/test_park.py` (create), `tests/test_apps.py`.

### Task 1: Multi-field atomic write
**Produces:** `writer.set_fields(path: Path, fields: dict[str, str]) -> None` — all fields in one atomic write; `set_field` becomes a one-line call to it.
- [ ] Tests (`test_writer.py`): two fields (one existing, one new) land in one write and every other byte is unchanged; CRLF preserved; a failing write (path in an unwritable dir) leaves the original intact; a note with no frontmatter raises `ValueError` and writes nothing; existing `set_field` tests still pass.
- [ ] RED → implement → full suite → commit `feat(tasks): atomic multi-field frontmatter write`.

### Task 2: Park logic
**Produces** in `threads/park.py`: `Chip(label: str, value: date | str)`; `chips(waiting_on: str | None, event: tuple[str, date] | None, today: date) -> list[Chip]`; `parse_next_event(text: str, now: datetime) -> tuple[str, date] | None`; `next_event(now, run=subprocess.run) -> tuple[str, date] | None`; `parse_custom(text: str) -> date | str`; `park(path, back_when: date | str, next_step: str | None) -> None`; `kill(path) -> None`; `wake(tasks_path: Path, projects_path: Path | None, today: date, now: datetime) -> list[Path]`; `main(argv)` CLI with `chips PATH`, `park PATH VALUE [STEP]`, `kill PATH`.
- [ ] Tests (`test_park.py`): chips in order `after <event>` (only with an event), `next Monday` (strictly after today; a Monday today → +7), `when <X> replies` (only with `waiting_on`), `someone asks`; `parse_custom("2026-12-14")` → date, anything else → string; `parse_next_event` on sample icalBuddy lines (event later today, tomorrow, all-day tomorrow, an earlier-today event skipped, junk/empty → `None`); `next_event` with a fake runner that raises `FileNotFoundError` / returns non-zero → `None`; `park` writes `State: Parked`, `Back When` (ISO date unquoted, text quoted), `Next` when given, in one write; a trigger with `: #"` and `é` re-parses to the same string; `kill` writes `State: Killed`; `wake` with a frozen clock: parked + date today → `State: Moving`, `Changed` set, returns the path; parked + future date, parked + text trigger, Moving, Done, Killed → untouched; a second `wake` returns `[]`; `main chips` prints `label<TAB>value` lines.
- [ ] RED → implement → full suite → commit `feat(threads): park, kill and wake threads`.

### Task 3: App wiring
- [ ] Tests (`test_apps.py`): with the map enabled `x` on a row issues `tmux display-popup ... griot-park <path>` through the injected runner; with it disabled `x` does nothing; `p` still cycles priority; detail screen `x` does the same; a parked thread with `Back When` = today is Moving after mount (file rewritten) and appears under Since yesterday; with the map disabled the file is untouched.
- [ ] Implement: `x` binding + `park_note`, `wake` at the top of `_rescan` (map enabled only, `sound.disk_write()` if anything woke), footer hint shows `x park` in the needs view. Commit `feat(tasks): park popup and automatic return`.

### Task 4: The popup script
- [ ] `bin/griot-park PATH` (bash, fzf, mirrors `griot-capture`/`griot-palette`): list = park chips + `custom…` + `✕ Kill`; custom prompts for a date or text; park asks to confirm the first step (`read -e -i "$next"`); `--dump PATH` prints the list headless. Test: `bin/griot-park --dump <note>` prints `next Monday` and `someone asks` and `Kill` (skip if `uv` is missing). Commit `feat: griot-park popup`.

## Verification
- [ ] `uv run pytest` passes; `git diff main -- tests/test_apps.py` only adds tests.
- [ ] Manual: `x` on a real thread in tmux; park to `next Monday`; check the note's frontmatter, then kill another.
