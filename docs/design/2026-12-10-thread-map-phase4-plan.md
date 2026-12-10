# Thread Map Phase 4 — Map tab (step-level plan)

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (inline). Steps use `- [ ]`.

**Goal:** A map of open threads drawn with the reactor's braille engine: one ring per project, one point per thread, fixed positions, click to select, shared selection with the left pane.

**Spec:** `docs/design/2026-12-10-thread-map-design.md` (Map tab) · **Parent:** `...-plan.md` Phase 4 · baseline 546 passed.

## Rulings (veto any)

1. **Reuse, don't extract.** `brain/reactor.py` keeps its own ring radii (the vault reactor must not change). `threads/scene.py` imports `angle_of`, the housing and disc helpers, and `LEVELS` from it. The parent plan's "extract ring geometry" refactor is skipped: nothing shared needs to move.
2. **Five rings, scaled to the canvas.** Four project rings (the `rings()` budget) plus the outermost Loose ring. Radii are fractions of the canvas, so the map fits any pane size.
3. **"Amber" is the theme's `accent` token** (amber in Vibranium Night, pink in Vaporwave). No hex outside `theme.py`.
4. **Enter shows the thread's card inside the map app** (the same resume card the left pane's detail screen uses). The panes are separate processes, so the map cannot push the tasks app's detail overlay.
5. **Selection is a one-line file** `~/.cache/griot/selection` (the thread's note path), written atomically. Each pane writes it when its own selection changes and adopts it when it changes under it. A pane never re-writes a value it just adopted, so the two cannot ping-pong.
6. **The map is static between data changes.** It redraws on a data change, a selection change or a resize, plus a 2 s poll. No animation loop: that is how it stays under the idle budget.
7. **It is a tmux window, not a Claude tab.** `bin/griot` adds a `map` window before Claude in the centre session when `[map].enabled`, and only once.
8. **Core brightness** steps with steps done today (0 → dim, 1, 2–3, 4+). Counted from `done_at`; resets at local midnight by construction.

## Review Focus

- A thread with no project, a project outside the ring budget, or a project note that no longer exists lands on the Loose ring.
- Two threads whose paths hash to near-identical angles still draw (one may cover the other; neither crashes).
- A pane 10×6 cells or smaller draws without raising.
- A click on empty space selects nothing and does not clear the selection.
- A selection file naming a thread that no longer exists is ignored.

## Files

Create `src/griot/threads/scene.py`, `src/griot/threads/selection.py`, `src/griot/threads/map_app.py`, `tests/test_thread_scene.py`, `tests/test_selection.py`, `tests/test_map_app.py`; modify `src/griot/tasks/app.py` (selection), `pyproject.toml` (`griot-map` script), `bin/griot` (window), `config.example.toml` (nothing new).

### Task 1: Scene geometry and drawing
**Produces** in `threads/scene.py`:
`Point(path: Path, ring: int, x: float, y: float, state: str, changed: bool)`;
`layout(threads, ring_projects, width, height, seen=None) -> list[Point]` (dot coordinates);
`today_steps(threads, today) -> int`;
`draw(threads, ring_projects, cols, rows, selected, today, seen=None) -> (Canvas, list[Point])`;
`render(canvas, points, threads, selected, palette) -> rich.Text` (adds labels);
`hit(points, col, row, reach=2) -> Path | None`.
- [ ] Tests: a thread's `(x, y)` is identical across calls and unchanged by other threads; ring index = position in `ring_projects`, otherwise the last (Loose) ring; Done/Killed threads are not points; a 10×6 canvas draws; `today_steps` counts only steps with `done_at` on that date; `hit` returns the nearest point within reach and `None` on empty space; labels appear only for Moving, Waiting and the selected thread, and never overwrite a drawn dot.
- [ ] RED → implement → full suite → commit `feat(threads): map scene`.

### Task 2: Selection file
**Produces** in `threads/selection.py`: `DEFAULT = ~/.cache/griot/selection`; `write(path: Path | None, store=DEFAULT)`; `read(store=DEFAULT) -> Path | None`.
- [ ] Tests: round trip; missing file → `None`; a path with a space survives; write is atomic (no partial file left on a failing replace).
- [ ] Commit `feat(threads): shared selection file`.

### Task 3: The map app
`threads/map_app.py`: `MapApp(config=None, store=selection.DEFAULT, opens_store=opens.DEFAULT_STORE)`, a Textual app with one `Static` for the map and one for the selected thread's card; `griot-map` script.
- [ ] Tests (headless pilot): enabled map mounts and shows threads; clicking a point writes the selection file; a selection written by another process is adopted on the next poll; Enter shows the card; `q` quits; disabled map shows a one-line "map is off" message.
- [ ] Commit `feat(threads): map app`.

### Task 4: Left pane shares selection
- [ ] Tests (`test_apps.py`): moving the cursor onto a thread row writes the selection file; a changed selection file moves the highlight on the next poll; the file naming an unknown thread is ignored; with the map disabled nothing is written.
- [ ] Commit `feat(tasks): share selection with the map`.

### Task 5: Launcher
- [ ] `bin/griot`: when `[map].enabled`, add the `map` window once (checked with `list-windows`). Verify on a throwaway tmux socket, not the live session.
- [ ] Commit `feat: map window in the centre session`.

## Verification
- [ ] `uv run pytest` passes; with the map disabled nothing new is written or launched.
- [ ] Headless render of the real vault's threads; report what it looks like.
