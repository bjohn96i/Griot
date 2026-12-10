# Thread Map Phase 5 — Focus mode, dual time, estimates (step-level plan)

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (inline). Steps use `- [ ]`.

**Goal:** Starting a Claude session on a thread begins a timed "focus": the left pane collapses to that thread, the right pane shows the real clock beside the bite countdown, and Claude Code's status line says where you are. Estimates are padded by how long your bites actually take.

**Spec:** `docs/design/2026-12-10-thread-map-design.md` (Focus mode, Estimates) · **Parent:** `...-plan.md` Phase 5 · baseline 573 passed (one known-flaky sound test).

## Rulings (veto any)

1. **Focus starts when you press `c`** on a thread (the existing "Claude on this task" path), only when `[map].enabled`. The app cannot see a Claude session start any other way, and `c` is the path that already seeds the trail.
2. **Focus is a file**, `~/.cache/griot/focus.json` (`path, title, started, minutes`), because the panes and the status line are separate processes. It ends on `z` in the tasks pane, on `griot-focus stop` (for `/griot:wrap` to call), or on its own 4 hours after it started.
3. **Target minutes** = `Next Minutes` × the padding ratio, rounded up to 5. A thread with no `Next Minutes` has no countdown, only elapsed time. We never invent an estimate.
4. **Estimate history lives in the session block**: an optional `- est: N min` line beside the header's `N min` actual. A bite counts only when it has both. The brief for Phase 0 needs one added line for `/griot:wrap` (see the addendum).
5. **Ratio** = median of actual ÷ estimate over the newest 10 counted bites across all threads; 1.0 with no history. Clamped to 0.5–3.0 so one wild session cannot make every estimate silly.
6. **"Done when"** shows the thread's `Next` (the schema has no separate done-when field).
7. **Status line** is a script, `bin/griot-statusline`; you point Claude Code's `statusLine` setting at it. I will not edit your Claude settings.
8. **Time shown two ways** means the real clock and the bite countdown side by side. The countdown never goes negative: past the target it shows `over by N min` in the muted colour, not an alarm.

## Review Focus

- A corrupt, empty or missing `focus.json` means "no focus", never a crash, in all three readers.
- A focus whose thread was deleted, parked or finished still ends cleanly.
- A stale focus (started over 4 hours ago) is ignored and cleaned up.
- `Next Minutes: 0`, negative, or absurd (9999) does not produce a zero or negative target.
- Estimates with `est: 0` or an actual of 0 are skipped, not divided by.

## Files

Create `src/griot/threads/estimates.py`, `src/griot/threads/focus.py`, `bin/griot-statusline`, `bin/griot-focus`, `tests/test_estimates.py`, `tests/test_focus.py`; modify `src/griot/tasks/app.py` (start/end focus, collapsed view), `src/griot/status/app.py` plus a `FocusPanel` widget, `docs/design/2026-12-10-phase0-mindvault-brief.md` (addendum).

### Task 1: Estimates
**Produces** in `estimates.py`: `Bite(when: datetime | None, estimate: int, actual: int)`; `bites(note_text: str) -> list[Bite]` (every Sessions block with both numbers, newest first); `ratio(history: list[Bite], n=10) -> float`; `target(next_minutes: int | None, ratio: float) -> int | None`; `collect(tasks_dir: Path) -> list[Bite]`.
- [ ] Tests: block with `- est: 25 min` and header `32 min` → one bite; missing either → none; `est: 0` skipped; ratio is the median over the newest 10 and 1.0 on empty; clamp; `target(20, 1.3)` → 30 (rounded up to 5), `target(None, …)`, `target(0, …)`, `target(-5, …)`, `target(9999, …)` → `None` or a sane cap (cap 240).
- [ ] RED → implement → full suite → commit `feat(threads): estimates from session history`.

### Task 2: Focus state and status line
**Produces** in `focus.py`: `Focus(path, title, started, minutes)`; `start(path, title, minutes, now, store=DEFAULT)`; `read(now, store=DEFAULT) -> Focus | None`; `stop(store=DEFAULT)`; `remaining(f, now) -> int | None`; `elapsed(f, now) -> int`; `status_line(f, thread, now) -> str`; `main(argv)` with `status-line`, `stop`.
- [ ] Tests: round trip; corrupt/empty/missing → `None`; older than 4 h → `None` and file removed; `remaining` never negative (use `over_by`); `status_line` → `Now: <title> · step 2/5 · 12 min left`, no countdown when no minutes, no step part when no steps, `over by 3 min` past target; `main status-line` prints one line and prints nothing with no focus.
- [ ] `bin/griot-statusline` and `bin/griot-focus` thin wrappers. Commit `feat(threads): focus state and status line`.

### Task 3: Tasks pane
- [ ] Tests: `c` with the map on writes a focus (target from `Next Minutes` and history); with it off, nothing; `z` ends it; with a focus active the list shows the active thread card and `+N threads · M changed` and nothing else; ending focus restores the needs view; a vanished thread ends the focus.
- [ ] Implement; commit `feat(tasks): focus mode`.

### Task 4: Right pane
- [ ] Tests: `FocusPanel` shows nothing with no focus; with one shows real time, elapsed, target, start→target times, a draining bar, `Next`, and "bites take about 1.3× your guess" when the ratio is not 1.0.
- [ ] Implement in the status app; commit `feat(status): focus panel`.

## Verification
- [ ] `uv run pytest` passes; with the map disabled nothing is written.
- [ ] Headless render of the panel and the status line with a sample focus.
