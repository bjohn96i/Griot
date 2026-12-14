# Thread Map Phase 7 — Abyssal theme (step-level plan)

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (inline). Steps use `- [ ]`.

**Goal:** A fourth theme, Abyssal: deep water where only progress glows, with a `drift` heartbeat and an ambient hum.

**Spec:** `docs/design/2026-12-10-thread-map-design.md` (Abyssal theme) · **Parent:** `...-plan.md` Phase 7 · baseline 654 passed after Phase 6 (one known-flaky sound test).

## Rulings (veto any)

1. **A 17th token, `changed`.** The map draws "changed" in amber. Phase 4 used `accent` for that, which is amber in Vibranium Night but teal in Abyssal, where it would look the same as Moving. The spec gives Abyssal `secondary` as its amber, but in Vibranium Night `secondary` is green. A dedicated token is the only way to get amber in all four. In the three existing themes `changed` equals `accent` (no look changes); in Abyssal it equals `secondary` (`#FFB36B`). `scene.render` reads it instead of `accent`. This supersedes Phase 4 ruling 3. The spec's 16 Abyssal colours are used exactly as written.
2. **Contrast is tested, not asserted by eye.** Existing parametrized theme tests get `abyssal`; new tests pin `text` and `muted` ≥ 4.5:1 on `bg` and `panel`, and `chrome_text` on `chrome`.
3. **`drift` is pure frame math** like the other styles: braille plankton rising slowly, a gentle sway; on `excite()` for ~10 s it rises faster, swirls wider and brightens. Deterministic for a given tick and seed.
4. **The hum is the ambient bed, not a new engine.** A new `[sound] ambient = "whir" | "hum"` picks which loop plays under `whir = true`. The hum is a seamless 20 s loop (55 Hz and a fifth above, slow breathing). Abyssal's theme default is `{whir: True, seek: False, clicks: False, ambient: "hum"}`: the bed and the Phase 6 pings, no drive chatter. `enabled` stays false, so nothing plays until the user opts in.
5. **ANSI ramp stays derived.** Abyssal does not declare a `terminal` ramp (the spec doesn't give one); the derived mapping puts teal in the yellow slot and amber in the cyan slot. Noted as a known oddity, not fixed here.

## Review Focus

- Every token is a valid hex in every theme, including the new `changed`.
- Existing three themes look identical (their `changed` equals their `accent`).
- `drift` with width 1–5 or height 1 does not raise and never indexes out of range.
- `ambient = "hum"` with an unknown value is rejected; the default stays the drive whir.
- The hum loop wraps without a click (first and last samples agree).
- No hex literal appears outside `theme.py` (existing test).

## Files

Modify `src/griot/theme.py`, `src/griot/threads/scene.py`, `src/griot/status/animation.py`, `src/griot/sound.py`, `README.md`, `config.example.toml`, `tests/test_theme.py`, `tests/test_animation.py`, `tests/test_sound.py`, `tests/test_thread_scene.py`.

### Task 1: Theme and the `changed` token
- [ ] Tests: four themes; every theme has every token including `changed`; the three old themes have `changed == accent`; Abyssal values match the spec table; Abyssal `changed == secondary`; contrast pins; `scene.render` colours the changed level with `changed`.
- [ ] RED → implement → full suite → commit `feat(theme): abyssal theme and changed token`.

### Task 2: Drift animation
**Produces** `drift_frame(tick, width, height, excited=False, seed=0, **_) -> Frame`; `"drift"` in `STYLES`.
- [ ] Tests: dimensions; deterministic; moves with the tick; calm never uses level 3, excited does; tiny sizes; `resolve` accepts `drift`; the widget runs it; Abyssal's default is `drift`.
- [ ] Commit `feat(status): drift animation`.

### Task 3: Hum
**Produces** `hum_samples(seconds, rate) -> list[int]`; asset `hum-<version>.wav`; `ambient` option in `resolve`; engine plays `assets[cfg["ambient"]]`.
- [ ] Tests: non-silent, loop-snapped length, energy at 55 Hz far above 1 kHz, first and last samples agree, quieter than the whir; `resolve` default `whir` and rejects other values; engine plays the hum asset when `ambient = "hum"`; Abyssal theme sound default.
- [ ] Commit `feat(sound): abyssal hum`.

### Task 4: Docs
- [ ] README theme row, token row, animation list, sound section; `config.example.toml` theme list and `ambient`. Commit `docs: abyssal theme`.

## Verification
- [ ] `uv run pytest` passes.
- [ ] Headless render of a `drift` frame and of the status panels under Abyssal; `griot-theme --name abyssal --tmux` and `--warp` print sensible output.
