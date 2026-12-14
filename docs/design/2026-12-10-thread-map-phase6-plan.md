# Thread Map Phase 6 — Reward loop (step-level plan)

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (inline). Steps use `- [ ]`.

**Goal:** Finishing a step, unblocking, finishing or setting down a thread is noticed: the map shows it, a toast says it, and (if sound is on) a sonar ping plays. A weekly constellation shows the week's progress. No streaks, no counters that outlive the day.

**Spec:** `docs/design/2026-12-10-thread-map-design.md` (Reward loop) · **Parent:** `...-plan.md` Phase 6 · baseline 616 passed (one known-flaky sound test).

## Rulings (veto any)

1. **Detect by diffing thread snapshots in the map app, not in `bin/griot-disk`.** The hook is plain `sh` that runs on every Claude tool call and cannot parse YAML to tell a step flip from any other write. The map app already reloads threads on a data change; comparing the previous load with the new one finds step flips and `State` changes, whoever made them (Claude, the park popup, a hand edit). The first load, a thread that appears, and a thread that disappears emit nothing, so a stale session is never replayed. Cost: no reward if the map window is closed when the change lands. The parent plan's edits to `bin/griot-disk` and `brain/events.py` are skipped.
2. **One reward per thread per change**, highest wins: `finish` (→ Done) > `unblock` (Waiting → Moving) > `settle` (Moving/Waiting → Parked or Killed) > `step` (more steps done than before). Parked and Killed play the same reward.
3. **Effects are a short burst, not a loop.** The map stays static; a ~12 fps timer runs for at most 1.5 s after a reward and is then removed, so idle cost is unchanged.
4. **Toasts are positive-only**: `Step done · <title>`, `Unblocked · <title>`, `Finished · <title>`, `Set down · <title>`.
5. **Pings play on any theme** when `[sound].enabled` and the new `pings` flag (default true) are on; sound stays opt-in. Abyssal's ambient hum is Phase 7. Four synthesized sonar assets: single (step), double (unblock), rising (finish), soft (settle).
6. **Weekly constellation (`w`)**: week starts Monday. Steps count on the day of their `done_at`. A finished thread counts on the day of its `Changed`, falling back to its latest step `done_at`; a Done thread with neither is not shown. Nothing is stored: it is read from the vault each time, so it cannot become a streak.
7. **Today meter = core brightness** (already built); this phase adds the test that it falls back to dim at midnight.

## Review Focus

- First load and a restart emit no rewards.
- A thread that vanishes (deleted) or appears (new note) emits nothing.
- Editing `Next`, the title, or any non-step field emits nothing.
- A step un-done (flipped back to false) emits nothing.
- Sound off, no sound engine, or a missing asset never raises in the map app.
- The effect timer stops itself; no timer is left running when no effect is live.

## Files

Create `src/griot/threads/rewards.py`, `tests/test_rewards.py`; modify `src/griot/threads/scene.py` (effects, constellation), `src/griot/threads/map_app.py` (diff, toast, timer, `w`), `src/griot/sound.py` (sonar assets, `pings` flag, one-shots), `tests/test_sound.py`, `tests/test_map_app.py`, `config.example.toml`.

### Task 1: Reward detection
**Produces** in `rewards.py`: `Reward(kind: str, path: Path, title: str)`; `diff(prev: list[Thread], cur: list[Thread]) -> list[Reward]`; `TOAST: dict[str, str]`.
- [ ] Tests: step flip → `step`; Waiting→Moving → `unblock`; →Done → `finish`; Moving→Parked and Moving→Killed → `settle`; Done+step flip → only `finish`; changed `Next`/title → nothing; step un-done → nothing; new and vanished threads → nothing; empty prev → nothing.
- [ ] RED → implement → full suite → commit `feat(threads): reward detection`.

### Task 2: Sonar sounds
**Produces** in `sound.py`: `ping_samples(kind, rate)`, assets `ping-<kind>-<version>.wav`, `SoundEngine.ping(kind)`, module `ping(kind)`, `pings` flag in `DEFAULTS`/`resolve`.
- [ ] Tests: each kind synthesizes a non-silent int16 buffer, `rising` has three rising tones, `double` is longer than `single`, `soft` is quieter than `single`; `pings=False` or sound disabled plays nothing; module `ping()` with no engine is a no-op; `resolve` rejects a non-bool-able value no differently from other flags.
- [ ] Commit `feat(sound): sonar pings`.

### Task 3: Effects and the weekly view in the scene
**Produces** in `scene.py`: `Effect(kind, path, x, y, born)`; `DURATION = 1.5`; `draw(..., effects=(), now=0.0)` (adds pulse / flash / fly-in / shimmer; core +1 level while a `step` lives); `constellation(threads, today, cols, rows) -> Canvas`; `week_start(today) -> date`.
- [ ] Tests: no effects → identical canvas to today's; each kind changes the canvas while live and not after `DURATION`; a `finish` effect for a thread no longer drawn still draws; `week_start` is Monday; constellation counts steps by day and puts a finished thread on its `Changed` day; today's column is marked; a step from last week is not shown; the core falls to dim the day after.
- [ ] Commit `feat(threads): reward effects and weekly constellation`.

### Task 4: Map app
- [ ] Tests (pilot): a step flipped on disk while the app runs gives a toast and an effect; first load gives none; the timer is gone after `DURATION`; `w` shows the constellation and Escape/`w` returns; with sound on and a fake engine the right ping fires; with `[map]` off nothing runs.
- [ ] Implement; commit `feat(threads): map rewards and weekly view`.

## Verification
- [ ] `uv run pytest` passes.
- [ ] Headless: render a reward frame and the constellation from the real vault; report what they look like.
