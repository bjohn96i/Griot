# Thread Map Phase 2 — Left Pane and Resume Card (step-level plan)

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (inline) or subagent-driven-development. Steps use `- [ ]`.

**Goal:** With `[map].enabled = true`, the left pane shows "what needs you" (two bites, you owe, since yesterday, today meter) and the task detail shows a "where you left off" resume card. With it `false`, nothing changes.

**Architecture:** Pure data builders (`threads/resume.py`, `tasks/needs.py`) feed the existing `TasksApp` option list and `TaskDetailScreen`. No new panes, no status-pane changes.

**Spec:** `docs/design/2026-12-10-thread-map-design.md` · **Parent:** `...-plan.md` Phase 2 · **Builds on:** `...-phase1-plan.md` (done; baseline 467 passed)

## Rulings made while expanding (veto any)

1. **The "right pane" resume card lives in `TaskDetailScreen`** (the Enter overlay) for now. The right pane is the status process, and cross-pane selection sharing is Phase 4. The card moves then.
2. **"Your calls" added (Johnathan, 2026-12-10)** from a new `Calls` frontmatter list of `{question, options, suggest}`, block-style YAML only. One row per call, shown even when its thread is already a bite; it sits between Since yesterday and Today.
3. **"Steer" action omitted** (undefined in the spec); `Park` is Phase 3. Actions shown: Resume here (`c`), Open note (`o`).
4. **Gate:** everything below is behind `[map].enabled`. Disabled ⇒ no needs view, no opens recorded, no trail in the Claude prompt.
5. **One row per thread.** Sections fill in order (bites → you owe → since yesterday); a thread already shown above is skipped below. OptionList ids must be unique, and one appearance is less noise.
6. **Since yesterday** = open threads (not Done/Killed) with `is_changed(t, opens.seen(path))`, newest `Changed` first, max 5. A never-opened thread with a `Changed` counts as changed.
7. **View cycle:** with the map enabled, `f` cycles Needs → Open → In Progress → To Do → Done → All → Needs. Starts on Needs.
8. **Circling** uses `steps_done_since(t, 7, now)` (Phase 1). The circling line offers `s` = open Claude with a "split the next step smaller" prompt.

## Review Focus

- A `## Sessions` block missing lines, with extra blank lines, or followed by other `##` headings never leaks lines from the next block or section.
- A note with no new fields renders in needs, detail and `c` without error.
- A thread that is both the urgent bite and owed appears once.
- `[map].enabled = false` leaves existing `test_apps.py` behaviour byte-identical.
- Opening a thread whose opens store is unwritable (read-only cache dir) does not crash the pane.

## Files

| File | Responsibility |
|---|---|
| `src/griot/threads/resume.py` (create) | `Trail`, `last_trail`, `trail_prompt` |
| `src/griot/tasks/needs.py` (create) | `Needs`, `build_needs`, `render_needs` → list of `(kind, id/label, Text)` rows |
| `src/griot/tasks/app.py` (modify) | needs view, `f` cycle, record opens, thread lookup, trail in `c` prompt, `s` split |
| `src/griot/tasks/detail.py` (modify) | resume card |
| `tests/test_resume.py`, `tests/test_needs.py` (create); `tests/test_apps.py` (modify) | |

---

### Task 1: Resume parser

**Interfaces:** Produces `Trail` frozen dataclass: `when: datetime | None`, `minutes: int | None`, `changed: str | None`, `need: str | None`, `next: str | None`, `trail: tuple[str, ...]`, `last_file: str | None`; `last_trail(note_text: str) -> Trail | None`; `trail_prompt(trail: Trail) -> str`.

- [ ] **Step 1: failing tests** (`tests/test_resume.py`): the canonical block from the spec (`### 2026-12-10 09:32 · 32 min`, four bullets) gives `when=datetime(2026,12,10,9,32)`, `minutes=32`, the three strings, `trail=("seeded partial keys","cold-started poller","asserted rehydration","cache_helper.py:212")`, `last_file="cache_helper.py:212"`; two blocks → only the newest (first) is read, second block's text never appears; no `## Sessions` heading → `None`; heading with no `###` block → `None`; block with only `- next:` → other fields `None`, trail `()`; heading followed by a later `## Other` section: block lines stop there; a `last_file` is only set when the final trail item matches `^\S+\.\w+:\d+$`; frontmatter-containing text (`---` fences first) parses the same; `trail_prompt` includes the `when`, each trail item and `next`, and omits `None` fields.
- [ ] **Step 2:** `uv run pytest tests/test_resume.py -q` → FAIL (module missing).
- [ ] **Step 3: implement** in `src/griot/threads/resume.py`. Line scan, not a markdown library; stop at the second `###` or any `## ` heading.
- [ ] **Step 4:** test + full suite green. **Step 5:** commit `feat(threads): parse the last session block into a resume trail`.

### Task 2: Needs builder

**Interfaces:** Consumes Phase 1 `Thread`, `bites.pick`, `opens.*`, `steps_done_since`, `is_changed`, `is_open`. Produces `Needs` frozen dataclass: `urgent: Thread | None`, `interesting: Thread | None`, `owed: tuple[Thread, ...]`, `changed: tuple[Thread, ...]`, `today_steps: int`, `circling: frozenset[Path]`; `build_needs(threads, today: date, now: datetime, store: Path = opens.DEFAULT_STORE) -> Needs`.

- [ ] **Step 1: failing tests** (`tests/test_needs.py`, `store=tmp_path/...`): owed threads sorted by due (None last), open only; `changed` = open threads with `Changed` newer than `seen`, newest first, capped at 5; `seen` newer than `Changed` excludes; dedupe — urgent bite owed ⇒ absent from `owed`, an interesting bite that is also changed ⇒ absent from `changed`; `today_steps` counts steps with `done_at.date() == today` across threads (yesterday's excluded, undated excluded); `circling` contains a thread with 4 opens in 7 days and no recent steps; interesting bite uses recorded opens; empty input → all empty/`None`/0.
- [ ] **Step 2:** FAIL. **Step 3: implement** in `src/griot/tasks/needs.py` (load scores/circling via `opens`, then `bites.pick`). **Step 4:** green. **Step 5:** commit `feat(tasks): build the what-needs-you sections`.

### Task 3: Needs view in the left pane

**Interfaces:** Consumes `Needs`, `threads.model.build/resolve`, `opens.record`. Produces in `needs.py`: `rows(needs: Needs, today: date) -> list[tuple[str, str | None, Text]]` — `("hdr", label, Text)` or `("row", path_str, Text)`; in `TasksApp`: `self.map_cfg: dict`, `thread_for(note) -> Thread`.

- [ ] **Step 1: failing tests** (`tests/test_apps.py`, async Textual style like the existing ones; config `[map] enabled=true`): mounts on the needs view with header text containing `NEEDS`; rows appear in section order (bites, you owe, since yesterday) with disabled header options and a `Today` meter row; a thread is one option only; `f` steps Needs → Open and onward and wraps back to Needs; Enter on a row calls `opens.record` (store patched to `tmp_path`) and still pushes `TaskDetailScreen`; unwritable opens store does not raise; with `enabled=false` the first view is `Open` and no opens file is written (existing tests stay green untouched).
- [ ] **Step 2:** FAIL. **Step 3: implement.** `filter_idx = -1` means Needs; `_rescan` branches on it; `self.notes` = notes of the threads shown; card text for a thread row reuses `_card` (title + P/heat) with `Next` and minutes as a third line when present. Wrap the `opens.record` call in `try/except OSError`.
- [ ] **Step 4:** green incl. full suite. **Step 5:** commit `feat(tasks): needs view behind [map].enabled`.

### Task 4: Resume card, trail-seeded Claude, circling split

**Interfaces:** Consumes `last_trail`, `trail_prompt`, `Thread`, `opens.is_circling`. Produces `TaskDetailScreen` card `#detail-resume`; `TasksApp.open_note_in_claude(note, extra: str = "")`; binding `s` on the detail screen.

- [ ] **Step 1: failing tests:** with map enabled and a note having a Sessions block, the detail screen's `#detail-resume` text contains "Where you left off", each trail item and the `Next` line with its minutes; with no Sessions block, no "Where you left off" but steps/`Next` still render if present; a note with none of the new fields mounts without error; `c` from the list passes a tmux command whose prompt contains the trail when a block exists and is byte-identical to today's when `enabled=false`; circling thread shows "you keep coming back to this", and `s` issues a tmux command whose prompt mentions splitting the next step; `s` on a non-circling thread does nothing.
- [ ] **Step 2:** FAIL. **Step 3: implement** (card order: trail → steps as `✓/·` list → `Next`). **Step 4:** green. **Step 5:** commit `feat(tasks): resume card and trail-seeded Claude`.

## Verification checklist

- [ ] `uv run pytest` passes; baseline tests unchanged.
- [ ] `[map].enabled = false` (default): `git diff main -- tests/test_apps.py` only adds tests.
- [ ] Manual: `uv run griot-tasks` against the real vault with `[map] enabled = true` shows Needs, then Enter shows the card.
