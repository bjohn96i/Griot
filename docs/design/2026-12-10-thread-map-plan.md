# Griot Thread Map Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Each phase below is shippable on its own. Before starting a phase, expand it with superpowers:writing-plans into full step-level tasks (failing test → implement → pass → commit), the way `2026-09-09-reactor-plan.md` is written. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn griot's left pane and reactor into a glanceable thread map with resume cards, when/then next steps, parking with a re-entry trigger, two bites, dual time, and progress rewards — plus a fourth theme, Abyssal.

**Architecture:** Thread state lives in task-note frontmatter (vault is the source of truth). `tasks/model.py` reads it; a new `threads` module derives map state, bites, and resume cards; the reactor engine renders threads instead of notes; Claude-side skills keep the fields current.

**Tech Stack:** Python 3.13, uv, Textual, Rich, numpy. No new dependencies.

**Spec:** `docs/design/2026-12-10-thread-map-design.md`

## Global Constraints

- Python `>=3.13`; `uv` is the package manager; run tests with `uv run pytest` and report the plain invocation's result.
- macOS only, terminal-agnostic.
- No hex colour literals outside `src/griot/theme.py`.
- House config pattern: `Config` carries a raw dict, the owning module has `resolve()`. `src/griot/sound.py` is the reference.
- Opt-in: `[map].enabled` defaults to `false` until Phase 4 is accepted.
- All vault writes go through `tasks/writer.py` (atomic, byte-preserving). Never rewrite a note wholesale.
- New fields are optional; every reader must handle a note that has none of them.
- Branch: `feat/thread-map`. Do not merge to `main`; Johnathan reviews and merges.
- After edit-and-restore experiments, clear `__pycache__` before re-running (see reactor plan).
- Never `git checkout --` a file with uncommitted work; copy it aside.

## Phases at a glance

| Phase | Ships | Useful before the map? |
|---|---|---|
| 0 | Claude-side: i-have-adhd, charter + schema fields, `/griot:wrap` | Yes — shorter replies immediately |
| 1 | Thread model: new fields, derived state, bites | Yes — feeds the left pane |
| 2 | Left pane "what needs you" + right pane resume card | Yes — the biggest daily win |
| 3 | Park dialog + Back When | Yes |
| 4 | Map tab (reactor re-pointed at threads) | — |
| 5 | Focus mode, dual time, estimates | — |
| 6 | Reward loop | — |
| 7 | Abyssal theme | Independent; can ship any time |

---

## Phase 0 — Claude side (MindVault repo, not this repo)

**Files (MindVault):** `Griot/_GRIOT - Charter.md`, `Griot/_GRIOT - Schema.md`, `.claude/commands/griot/wrap.md` (new), `.claude/commands/griot/meeting.md`, `.claude/commands/griot/capture.md`.

- [ ] Install i-have-adhd on both machines; `touch ~/.claude/.i-have-adhd-always`; confirm it loads on session start.
- [ ] Charter: add a "Reply shape" rule that defers to i-have-adhd; require the `changed / need / next` block at the end of every task session; "details go to the note, not chat." Check Register A no longer contradicts it.
- [ ] Schema: add `State`, `Project`, `Waiting On`, `Owed To`, `Due`, `Next`, `Next Minutes`, `Back When`, `Steps` (with `done_at`), `Changed`, `Calls` with types from the spec. Note in the Schema that `Calls` must be block-style YAML.
- [ ] `/griot:wrap`: append a `## Sessions` block (changed / need / next / trail, estimated vs actual minutes) and refresh `Next`, `Steps`, `Changed`.
- [ ] `/griot:brief`: list parked threads whose `Back When` is a non-date trigger (`someone asks`, `when X replies`) so they get noticed; date triggers are handled by griot itself (Phase 3).
- [ ] `/griot:meeting` and `/griot:capture`: set `Changed` and refresh `Waiting On` / `Owed To` / `Next` on every thread touched.
- [ ] Backfill: one-off pass over open tasks in `Swish Analytics/Tasks/` setting `State`, `Project`, `Next`, `Steps` (Griot proposes, Johnathan approves in one batch).
- [ ] Verify: `/griot:lint` passes with the new schema.

## Phase 1 — Thread model

**Files:**
- Modify: `src/griot/tasks/model.py` (parse new fields onto `TaskNote`)
- Create: `src/griot/threads/__init__.py`, `src/griot/threads/model.py`, `src/griot/threads/bites.py`, `src/griot/threads/opens.py`
- Create: `tests/test_threads_model.py`, `tests/test_bites.py`, `tests/test_opens.py`
- Modify: `src/griot/config.py`, `config.example.toml` (`workspace`, `projects_dir`, `[map]` incl. `pin`)

**Interfaces:**
- `threads.model.Thread` — frozen dataclass: `note: TaskNote`, `state`, `project`, `waiting_on`, `owed_to`, `due`, `next`, `next_minutes`, `back_when`, `steps`, `changed`.
- `threads.opens.record(path)`, `seen(path)`, `interest(path, now)`, `is_circling(path, steps_done_since, now)` — backed by `~/.cache/griot/opens.json`, atomic writes, 30-day retention.
- `threads.model.rings(threads, pin) -> list[project]` — top four projects by open-thread count, pinned first; the rest → Loose.
- `threads.model.derive_state(note) -> str` — `State` if present, else mapped from `Status` (table in spec).
- `threads.model.is_changed(thread) -> bool` — `changed > seen`.
- `threads.bites.pick(threads, today) -> (urgent | None, interesting | None)`.

- [ ] Tests first for: missing fields default cleanly; `Status`→`State` mapping for every special status; `Waiting On` and `Project` `[[link]]`s resolve to paths; `Changed > seen` logic; interest decays with a 4-day half-life; circling = 4+ opens in 7 days with no step done; ring budget and pinning; `Next` truncation to 8 words is *not* done by the reader (display only).
- [ ] Bites: urgent = owed by `Due`, then unblocked-since-yesterday, then highest priority Moving; interesting = highest interest score among Moving threads, excluding circling threads and the urgent pick. Never return the same thread twice.
- [ ] Config: `workspace`, `projects_dir`, `[map].pin` validated in `threads.model.resolve()`.

## Phase 2 — Left pane and resume card

**Files:**
- Create: `src/griot/threads/resume.py`, `src/griot/tasks/needs.py` (left pane widget), `tests/test_resume.py`
- Modify: `src/griot/tasks/app.py`, `src/griot/tasks/detail.py`, `src/griot/griot.tcss`

**Interfaces:**
- `threads.resume.last_trail(note_text) -> Trail | None` — parses the newest `## Sessions` block: `when`, `minutes`, `changed`, `need`, `next`, `trail: list[str]`, `last_file`.

- [ ] Tests first: parses the canonical block from the spec; tolerates missing lines; returns `None` with no Sessions heading; never reads past the first block.
- [ ] Left pane sections in order: Two bites, You owe, Since yesterday (max 5), Your calls, Today. Old list stays behind `f`.
- [ ] Right pane: "Where you left off" first when a trail exists, then steps, then when/then `Next`, then actions.
- [ ] `Resume here` → existing `c` path, with the trail prepended to the Claude prompt.
- [ ] Opening a thread calls `threads.opens.record()` (local cache, never the vault).
- [ ] Circling threads show "you keep coming back to this" with an offer to split the next step.

## Phase 3 — Park with Back When

**Files:** Create `bin/griot-park` (fzf popup), `tests/test_park.py`; modify `src/griot/tasks/writer.py` (multi-field atomic write), `src/griot/tasks/app.py` (bind `p` to park; move priority cycle to `P`).

- [ ] Tests first: parking writes `State: Parked` and `Back When` in one atomic write; killing writes `State: Killed`; other bytes unchanged.
- [ ] Chips: `after <next calendar event>` (icalBuddy), `next Monday`, `when <Waiting On> replies`, `someone asks`, custom.
- [ ] Confirm first step on return (prefilled from `Next`).
- [ ] Date-based `Back When` (and chips that resolve to a date) → on that day the thread returns to `State: Moving` (one atomic write) with an amber "back" ring. Test with a frozen clock.
- [ ] Non-date triggers only flag in `/griot:brief`.

## Phase 4 — Map tab

**Files:** Create `src/griot/threads/scene.py`, `src/griot/threads/map_app.py`, `tests/test_thread_scene.py`; modify `bin/griot` (map as first center tab when `[map].enabled`), `src/griot/brain/reactor.py` (extract ring geometry so both scenes share it).

- [ ] Tests first: a thread's position is stable across runs (hash of path); ring = project from `threads.model.rings()`; no project or off-budget → outermost "Loose" ring; labels only for Moving/Waiting/selected.
- [ ] Styles: Moving bright + spoke, Waiting dashed, Parked dim, Changed amber ring, Selected bright ring; `Waiting On` links as dashed arcs.
- [ ] Core brightness from today's completed steps (resets at local midnight).
- [ ] Mouse click selects; selection is shared with the left/right panes through a small state file under `~/.cache/griot/` (panes are separate processes, like the mute flag).
- [ ] Budget: idle < 10% of one core.

## Phase 5 — Focus mode, dual time, estimates

**Files:** Create `src/griot/threads/estimates.py`, `tests/test_estimates.py`; modify right/left panes; add a Claude Code status line script `bin/griot-statusline`.

- [ ] Tests first: median actual/estimate ratio over the last 10 bites; padding applied to `Next Minutes`; no history → ratio 1.0.
- [ ] Focus layout on session start: left collapses to the active thread; right shows real clock + bite countdown + start/target + done-when + ratio.
- [ ] Status line: `Now: <thread> · step n/m · k min left`.

## Phase 6 — Reward loop

**Files:** Modify `bin/griot-disk` (emit `reward` events when a write flips a step or `State`), `src/griot/brain/events.py`, `src/griot/threads/map_app.py`, `src/griot/sound.py` (sonar samples); create `tests/test_rewards.py`.

- [ ] Tests first: step flip → `step` event; `Waiting`→`Moving` → `unblock`; `Done` → `finish`; `Parked`/`Killed` → `settle`; unrelated writes emit nothing.
- [ ] Visuals per the spec table; toast via Textual notifications.
- [ ] Weekly constellation view on `w`.
- [ ] Explicitly no streaks or cross-day counters (add a test that the Today meter resets at midnight).

## Phase 7 — Abyssal theme

**Files:** Modify `src/griot/theme.py`, `src/griot/status/animation.py` (`drift` style), `src/griot/sound.py` (hum + pings), `README.md`, `config.example.toml`.

- [ ] Add `abyssal` to `THEMES` with the 16 tokens from the spec; existing `tests/test_theme.py` covers it.
- [ ] Contrast test: `text`, `muted`, `chrome_text` ≥ 4.5:1 against their surfaces.
- [ ] `drift` animation: pure frame math like the other styles; excite = swirl + brighten ~10 s.
- [ ] Sonar samples synthesized in `sound.py` (single / double / rising / soft), cached like the drive assets; theme default `sound.enabled = false`.
- [ ] README theme table row.

## Verification checklist

- [ ] `uv run pytest` passes.
- [ ] With `[map].enabled = false`, griot behaves exactly as on `main`.
- [ ] A note with none of the new fields renders in every pane without errors.
- [ ] ADS workspace never shows Swish threads and vice versa.
- [ ] One full session on a real task: bite → resume → steer → step done (reward fires) → wrap card → map updates.

---

## Addendum (2026-12-30) — web view

Feedback after two weeks: Johnathan is a visual learner and wants something more
visual than the terminal can draw. Branch `feat/thread-map-web` adds `griot-web`:

- **Rule: Claude writes data, code draws pictures.** No diagrams are generated by
  Claude; the page renders the fields the phases above already maintain.
- `src/griot/web/state.py` — JSON views built from `threads/*` and `tasks/needs.py`
  (no Textual or Rich imports). Positions use the terminal map's rings and angle hash.
- `src/griot/web/actions.py` — tick/untick a step, park, kill, wake; all via `set_fields`.
- `src/griot/web/server.py` — stdlib HTTP server, `127.0.0.1` by default, `X-Griot`
  header required on POST, ids confined to `tasks_path`.
- `src/griot/web/static/` — vanilla JS + SVG; theme tokens injected from `theme.py`.
- `tasks/writer.py` — no space after `Field:` when the value is a block list.

Next: resume prompt straight into a Claude Code session, the focus timer in the page,
and running the ADS instance on the homelab for the phone.
