# Thread Map Phase 1 — Thread Model (step-level plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Read the new thread frontmatter fields, derive map state, pick the two bites, and track local opens — all pure, tested, and invisible until Phase 2 uses them.

**Architecture:** `TaskNote` gains a raw `meta` dict. A new `griot.threads` package builds frozen `Thread` values from notes. Opens live in a JSON cache, never the vault. Nothing in the UI changes.

**Tech Stack:** Python 3.13, uv, PyYAML (already a dependency). No new dependencies.

**Spec:** `docs/design/2026-12-10-thread-map-design.md` · **Parent plan:** `docs/design/2026-12-10-thread-map-plan.md` (Phase 1)

## Global Constraints

Inherits the parent plan's Global Constraints. Baseline before this phase: `uv run pytest` → 413 passed.

## Rulings made while expanding (Johnathan: veto any of these)

1. **`TaskNote.meta`** — add `meta: dict = field(default_factory=dict, compare=False, hash=False)` instead of ten new typed fields. `Thread` does the typing. Cost if wrong: one extra field to move later.
2. **`Failed` status → `Killed`.** The real vault has 2 notes with `Status: Failed`; the spec table doesn't map it. Unknown statuses → `Moving` (visible beats hidden).
3. **"Unblocked" (urgent bite tier 2)** — the spec's "unblocked since yesterday" needs a Waiting→Moving history we don't store until Phase 6. Phase 1 defines it as: a `Moving` thread whose `Waiting On` link resolves to a thread that is `Done`. Revisit in Phase 6.
4. **`bites.pick` stays pure** — it takes precomputed `scores` and `circling` instead of reading the opens file, so signature differs from the parent plan.
5. **Interesting bite needs score > 0.** No opens → no interesting bite (nothing to infer from).
6. **Rings:** pinned projects take slots first (in pin order, only if they have open threads), remaining slots by open-thread count desc then name, max 4. List order = outermost first is Phase 4's call; Phase 1 returns this order.
7. **No `workspace` key (Johnathan, 2026-12-10).** The workspace *is* `tasks_dir`; each machine's config already scopes it. Projects live in `projects_dir` (vault-relative, optional), defaulting to `Ongoing Projects` next to `tasks_dir` (`Swish Analytics/Tasks` → `Swish Analytics/Ongoing Projects`). ADS sets `projects_dir` explicitly.
8. **Steps carry `done_at` (Johnathan, 2026-12-10).** `Steps` items are `{name, done, done_at}`; `done_at` is optional. `is_circling(path, steps_done_since, now)` takes a *count*, computed by `model.steps_done_since(thread, days, now)` from `done_at`. A step with `done: true` and no `done_at` is *not* counted as recent.
9. **Project notes come in two layouts** in the real vault: `Ongoing Projects/X.md` and `Ongoing Projects/X/X.md`. `resolve_link` tries both.

## Review Focus

- `Steps` with a garbage or missing `done_at` never counts as recent and never crashes.
- `Steps` that is a string, a list of strings, or has non-bool `done` → `[]`/skipped items, never a crash.
- `Changed`/`Due`/`Back When` given as date, datetime, or garbage string → typed or `None`, never raises.
- `[[Name|alias]]` and `[[Name#heading]]` links resolve to `Name`.
- A corrupt or missing `opens.json` behaves as empty; a write never leaves a half-written file.
- Two threads in the same project/priority never produce the same thread as both bites.

## File Structure

| File | Responsibility |
|---|---|
| `src/griot/tasks/model.py` (modify) | expose raw frontmatter as `TaskNote.meta` |
| `src/griot/config.py` (modify) | carry `workspace`, `projects_dir`, `map` dict |
| `src/griot/threads/model.py` | `Thread`, `derive_state`, `resolve_link`, `rings`, `is_changed`, `resolve` |
| `src/griot/threads/opens.py` | local open log, interest, circling |
| `src/griot/threads/bites.py` | `pick` |
| `config.example.toml` (modify) | document the three keys |

---

### Task 1: Raw meta and config keys

**Files:** Modify `src/griot/tasks/model.py`, `src/griot/config.py`, `config.example.toml`; Test `tests/test_model.py`, `tests/test_config.py`.

**Interfaces:** Produces `TaskNote.meta: dict`; `Config.projects_dir: str`, `Config.map: dict`.

- [ ] **Step 1: Write failing tests.** In `test_model.py`: `test_meta_exposes_unknown_fields` — a note with `Next: When standup ends, then seed keys` gives `parse_task(p).meta["Next"]` equal to that string; `test_meta_empty_on_parse_error` — a note with no frontmatter gives `meta == {}`. In `test_config.py`: `test_map_keys_default` — `load_config(missing)` gives `projects_dir == ""`, `map == {}`; `test_map_keys_read` — a toml with `projects_dir = "Projects"`, `[map]\npin = ["Lurk"]` round-trips.
- [ ] **Step 2: Run** `uv run pytest tests/test_model.py tests/test_config.py -q`. Expected: the four new tests FAIL (AttributeError), the rest pass.
- [ ] **Step 3: Implement.** `TaskNote.meta` per ruling 1, filled in `parse_task`'s success return only (the error sentinel keeps `{}`). `Config` gains `projects_dir: str = ""`, `map: dict = field(default_factory=dict)`; add `projects_dir` to `DEFAULTS` as `""`; read `map = dict(raw.get("map", {}))`.
- [ ] **Step 4: Run** full `uv run pytest -q`. Expected: 417 passed.
- [ ] **Step 5: Document** the keys in `config.example.toml` (commented, with the `ads`/`swish` explanation). Commit: `feat(threads): expose raw frontmatter and map config keys`.

### Task 2: Thread model

**Files:** Create `src/griot/threads/__init__.py` (empty), `src/griot/threads/model.py`; Test `tests/test_threads_model.py`.

**Interfaces:**
- Consumes: `TaskNote.meta`, `heat.sort_key`.
- Produces:
  - `Thread` frozen dataclass: `note: TaskNote`, `state: str`, `project: Path | None`, `waiting_on: str | None`, `waiting_on_path: Path | None`, `owed_to: str | None`, `due: date | None`, `next: str | None`, `next_minutes: int | None`, `back_when: str | date | None`, `steps: tuple[Step, ...]`, `changed: datetime | None`.
  - `Step` frozen dataclass: `name: str`, `done: bool`, `done_at: datetime | None`.
  - `steps_done_since(t: Thread, days: int, now: datetime) -> int` — steps with `done` and `done_at >= now - days`.
  - `STATES = ("Moving","Waiting","Parked","Done","Killed")`
  - `derive_state(note: TaskNote) -> str`
  - `resolve_link(value: object, base: Path | None) -> Path | None` — `[[Name]]`/`[[Name|alias]]`/`[[Name#h]]` → `base/Name.md`, else `base/Name/Name.md`, else `None`.
  - `build(note, *, projects_path: Path | None, tasks_path: Path) -> Thread`
  - `is_open(t: Thread) -> bool` — state not in Done/Killed.
  - `is_changed(t: Thread, seen: datetime | None) -> bool`
  - `rings(threads, pin: list[str]) -> list[Path]`
  - `resolve(map_raw: dict, projects_dir: str, vault: Path, tasks_dir: str) -> dict` → `{"enabled": bool, "pin": list[str], "projects_path": Path}`; `projects_path = vault/projects_dir` if set, else `vault/tasks_dir/../Ongoing Projects`; raises `ValueError` for a non-list `pin`.

- [ ] **Step 1: Write failing tests** (one function each, real `tmp_path` notes): every special `Status` → `State` (In Progress/To Do/Active→Moving, Backlog/Paused→Parked, Done→Done, Cancelled/Failed→Killed, `"?"`→Moving); explicit valid `State: Waiting` wins over `Status: In Progress`; invalid `State: Bogus` falls back to the Status mapping; a note with none of the new fields builds with all-`None`/empty defaults; `Steps` as `[{name: a, done: true, done_at: 2026-12-10 09:32}, {name: b}]` → `(Step("a", True, <dt>), Step("b", False, None))`, a garbage `done_at` → `None`, and `Steps: "oops"` or `[1, "x"]` → `()`; `steps_done_since` counts only done steps with `done_at` in the window (a done step with no `done_at` is not counted, one 8 days old isn't in a 7-day window); `Changed: 2026-12-10 09:32` → datetime, `Changed: 2026-12-10` → midnight datetime, `Changed: garbage` → `None`; `Due` and a date `Back When` parse to `date`, a non-date `Back When: someone asks` stays a string; `resolve_link("[[Lurk|the project]]", base)` and `"[[Lurk#Goals]]"` both → `base/Lurk.md` when it exists, `base/Lurk/Lurk.md` when only the folder layout exists, `None` when it doesn't or `base is None`; `Waiting On: Aric` (no link) → `waiting_on == "Aric"`, `waiting_on_path is None`; `Waiting On: "[[Other task]]"` sets both; `is_changed`: `changed > seen` true, `changed <= seen` false, `changed` set with `seen None` true, `changed None` false; `Next` longer than 8 words is returned untruncated; `rings`: 6 projects with counts 5,4,3,2,2,1 → top four (tie broken by name), pin `["Tiny"]` puts Tiny first and drops the 4th-by-count, a pin with no open threads is skipped, Done/Killed threads don't count, threads with `project None` never appear; `resolve`: defaults, non-list `pin` raises, `tasks_dir="Swish Analytics/Tasks"` with no `projects_dir` → `vault/"Swish Analytics/Ongoing Projects"`, explicit `projects_dir` wins.
- [ ] **Step 2: Run** `uv run pytest tests/test_threads_model.py -q`. Expected: collection error (module missing), then after stubbing, all FAIL.
- [ ] **Step 3: Implement** per the signatures. State and link parsing are the only non-obvious parts; `rings` follows ruling 6 and keys projects by `Path`, matching pins on `Path.stem` case-insensitively. Never raise from `build`.
- [ ] **Step 4: Run** `uv run pytest tests/test_threads_model.py -q`. Expected: all pass; then full suite green.
- [ ] **Step 5: Commit** `feat(threads): thread model, derived state, ring selection`.

### Task 3: Local opens log

**Files:** Create `src/griot/threads/opens.py`; Test `tests/test_opens.py`.

**Interfaces:** Produces (all take `store: Path = DEFAULT_STORE`, `DEFAULT_STORE = ~/.cache/griot/opens.json`):
- `record(path: Path, now: datetime, store=...) -> None`
- `seen(path: Path, store=...) -> datetime | None`
- `interest(path: Path, now: datetime, store=...) -> float`
- `opens_in(path: Path, days: int, now: datetime, store=...) -> int`
- `is_circling(path: Path, steps_done_since: int, now: datetime, store=...) -> bool`

- [ ] **Step 1: Write failing tests** (`store=tmp_path/"opens.json"`): `record` then `seen` returns that `now`; unknown path → `None`; `interest` = sum of `0.5 ** (age_days/4)` — one open today → `1.0`, one open exactly 4 days ago → `0.5`, one 15 days ago → `0.0`; `is_circling`: 4 opens within 7 days and `steps_done_since == 0` → True; same with `steps_done_since == 1` → False; 3 opens → False; 4 opens spread over 8 days (3 inside the window) → False; opens older than 30 days are dropped on the next `record`; corrupt JSON file reads as empty and the next `record` repairs it; `record` writes via temp file + `os.replace` (assert no `*.tmp` left behind and the target parses).
- [ ] **Step 2: Run** `uv run pytest tests/test_opens.py -q`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement.** JSON shape `{"opens": {"<abs path>": ["<iso>", ...]}}`; `seen` = last element. Retention 30 days pruned in `record`. Read tolerates missing/corrupt/non-dict. Create parent dir with `mkdir(parents=True, exist_ok=True)`.
- [ ] **Step 4: Run** `uv run pytest tests/test_opens.py -q` then the full suite. Expected: green.
- [ ] **Step 5: Commit** `feat(threads): local open log with interest and circling`.

### Task 4: Bites

**Files:** Create `src/griot/threads/bites.py`; Test `tests/test_bites.py`.

**Interfaces:** Consumes `Thread`, `is_open`, `heat.sort_key`. Produces `pick(threads: list[Thread], today: date, scores: dict[Path, float] | None = None, circling: set[Path] | frozenset[Path] = frozenset()) -> tuple[Thread | None, Thread | None]`, keyed by `thread.note.path`.

- [ ] **Step 1: Write failing tests** (build `Thread`s directly with a small helper): empty list → `(None, None)`; urgent tier 1 — owed threads (open, `owed_to` set) sorted by `due` asc, `None` due last; urgent tier 2 — a `Moving` thread whose `waiting_on_path` is a `Done` thread beats a higher-priority plain Moving thread; urgent tier 3 — highest priority (lowest number), ties by heat then title; Parked/Done/Killed never picked; interesting = highest score among Moving, excluding the urgent pick and anything in `circling`; all scores zero or `scores None` → interesting `None`; same thread never returned twice (single Moving thread with a score → `(it, None)`); a lone circling thread with a high score → interesting `None`.
- [ ] **Step 2: Run** `uv run pytest tests/test_bites.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** per rulings 3–5.
- [ ] **Step 4: Run** full `uv run pytest -q`. Expected: all green, baseline 413 + new tests, 0 failures.
- [ ] **Step 5: Commit** `feat(threads): pick urgent and interesting bites`.

## Verification checklist

- [ ] `uv run pytest` passes (plain invocation).
- [ ] `git diff main --stat` touches no UI file (`app.py`, `detail.py`, `griot.tcss`).
- [ ] `parse_task` on every note in the real Swish vault yields a `Thread` with no exception (one-off script, output not committed).
