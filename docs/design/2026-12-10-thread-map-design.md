# Griot Thread Map — Design Spec

**Date:** 2026-12-10
**Status:** Direction approved by Johnathan (2026-12-10); open questions resolved the same day
**Project:** `~/Documents/Personal/Griot`
**Mockups:** https://claude.ai/artifact/U3h4BqUZSwkbBmBenZaLGb (map, session flow, Abyssal theme)

## Purpose

Make every open thread visible at a glance and let Johnathan steer them without
reading. Today the left pane is a long sorted list, each task note averages
~600 words, and Claude sessions come back as dense text. The list is short
(13 open Swish tasks in the vault as of 2026-12-10) but every item opens onto a
wall of text, and dependencies and promises live in prose where nothing can
draw them.

The goal is not to hide work or hand it to Griot. It is:

1. **See** — every thread, its state, and what changed, without reading.
2. **Resume** — pick a thread up without rebuilding context in your head.
3. **Steer** — make the calls; Griot does the legwork and asks for choices, not essays.
4. **Feel progress** — every finished step is a visible, audible event.

## Principles

- **Glance first, read on demand.** Zoom levels: point on the map → 3-line status
  → step map → full note. The user decides how deep to go.
- **Nothing hidden without a watcher.** Parked threads stay on the map; Griot flags
  them when they change.
- **Choices, not questions.** Forks show 2–3 options with Griot's suggestion marked.
- **Only progress glows.** Moving threads and changes are bright; everything else is dim.
- **No streaks, no shame.** Count today's wins; reset overnight with no penalty.
  Parking or killing a thread is rewarded like finishing one.
- **Fixed positions.** A thread never moves on the map, so location becomes memory
  (the reactor's existing principle).
- **Workspaces never mix.** The ADS laptop shows ADS; the Swish machine shows Swish.

## Research basis

| Feature | Source |
|---|---|
| Where-you-left-off card | DeLine & Parnin, CHI 2010: automated resumption cues roughly doubled task success vs. note-taking alone. Parnin & Rugaber: developers often spend 15–30 min rebuilding context. |
| Park requires "back when" | Masicampo & Baumeister 2011: a specific plan for an unfinished goal removed intrusive thoughts and interference. |
| Next as when/then | Implementation intentions (Gollwitzer). Evidence in children with ADHD (Gawrilow et al.); used in adult ADHD CBT (Ramsay & Rostain). Not yet studied directly in adults. |
| Two bites | Dodson's interest-based nervous system (interest, challenge, novelty, urgency). Clinical framework, not research — treat as a hypothesis. |
| Time shown two ways | Time perception treated as a core ADHD symptom; dual-clock designs (current time beside a session timer). |
| No streaks, positive-only feedback | Gamification evidence is mixed and short-lived; broken streaks read as failure. Rotate reward visuals to keep novelty. |

Rejected for now: AI body-doubling / co-working check-ins (cost against Claude usage limits).

## Data model — vault fields

All Title Case, matching the vault convention (`Status`, `Priority`, `Last Progress`).
New fields are optional; a note without them renders with sensible defaults.

| Field | Type | Written by | Meaning |
|---|---|---|---|
| `State` | `Moving` \| `Waiting` \| `Parked` \| `Done` \| `Killed` | user (tap) or Griot | The map state. Derived from `Status` when absent (In Progress→Moving, To Do/Active→Moving, Backlog/Paused→Parked, Done/Cancelled→Done/Killed). |
| `Project` | `[[link]]` to a project note | Griot, user | Which ring. Rings follow projects (see Workspaces). No project → the outer "Loose" ring. |
| `Waiting On` | string or `[[link]]` | Griot, user | A person or another thread. A link draws a dashed edge on the map. |
| `Owed To` | string | Griot, user | Who is waiting on *you*. Non-empty puts the thread in YOU OWE. |
| `Due` | date | Griot, user | Deadline for an owed item. |
| `Next` | string | Griot | One step, ≤ 8 words, written as when/then where possible: `When standup ends, then seed partial keys`. |
| `Next Minutes` | int | Griot | Estimate for `Next`, after padding (see Estimates). |
| `Back When` | string or date | user (chip) | Required when parking. The re-entry trigger. A date (or a chip that resolves to one) returns the thread to Moving automatically on that day. |
| `Steps` | list of `{name, done, done_at}` | Griot | The step map. 3–8 items. `done_at` (datetime) is set when a step is marked done. |
| `Changed` | datetime | Griot | Last time Griot touched this thread for the user's attention. Drives the amber ring until seen. |
| `Calls` | list of `{question, options, suggest}` | Griot | Pending forks for the left pane's "Your calls". 2–3 `options`; `suggest` is one of them. Griot removes an entry once the user decides. Write it in **block style** (`- question: ...` on separate lines): a question ending in `?` breaks the compact `{...}` form and the whole note then fails to parse. |

The session card (`changed / need / next`) is appended to the note body under a
`## Sessions` heading, newest first, one block per session:

```markdown
## Sessions
### 2026-12-10 09:32 · 32 min
- changed: partial keys pass on 3 sports
- need: stage access from Aric
- next: confirm on stage
- trail: seeded partial keys · cold-started poller · asserted rehydration · cache_helper.py:212
```

The `trail` line is the raw material for the resume card.

### Local open log (not in the vault)

Opening a thread is tracked on the machine, in `~/.cache/griot/opens.json`, not in
frontmatter. Writing to notes on every open would flood obsidian-git's daily
commits, and workspaces are per machine anyway.

- `seen[path]` — last open. `Changed > seen` → amber ring.
- `opens[path]` — open timestamps, last 30 days.
- **Interest score** = opens in the last 14 days, halved every 4 days (the same
  half-life as heat). The interesting bite is the open, Moving thread with the
  highest interest score that isn't the urgent bite.
- **Circling** — 4+ opens in 7 days with no step done. These are probably stuck,
  not interesting: Griot shows them as "you keep coming back to this", offers to
  split the next step smaller, and excludes them from the interesting bite.

## Screens

Terminal layout keeps griot's three panes.

### Map tab (first center tab)

- The reactor engine (`brain/braille.py`, `brain/reactor.py`) re-pointed at threads:
  rings = active projects for the workspace, points = open threads.
- Point styles: Moving = bright filled + spoke to core; Waiting = dashed outline;
  Parked = dim small; Changed = amber ring; Selected = bright ring.
- `Waiting On` links draw dashed arcs between points.
- Labels only for Moving, Waiting and selected threads (cell budget).
- The core's brightness = today's completed steps; resets at local midnight.
- Mouse: click a point to select; Enter opens the step map.

### Left pane — "what needs you"

Replaces the long task list.

1. **Two bites** — one urgent (owed / due soonest / unblocked), one interesting
   (tagged or user-flagged, novelty/challenge). Each shows `Next` and minutes.
2. **You owe** — threads with `Owed To`, by `Due`.
3. **Since yesterday** — threads with `Changed > seen` (local open log), max 5, newest first.
4. **Your calls** — pending forks, each with Griot's suggestion.
5. **Today** — a small meter of steps done today (no cross-day count).

The old list remains reachable via `f` (view filter) for when it's wanted.

### Right pane — selected thread

1. Title, area, state.
2. **Where you left off** — the last session's `trail`, chronological, plus last
   file/line. Shown first when a thread was touched in a previous session.
3. Step map from `Steps`.
4. `Next` (when/then) with minutes.
5. Actions: **Resume here** (opens Claude scoped to the thread, seeded with the trail),
   **Steer**, **Open note**, **Park**.

When nothing is selected the right pane shows the existing status widgets.

### Focus mode (during a session)

- Left pane collapses to the active thread and `+N threads · M changed`.
- Right pane: dual time — real clock beside the bite countdown, a draining bar with
  start and target times, and "done when".
- Claude Code status line: `Now: <thread> · step 4/6 · 6 min left`.

### Park dialog

`p` on a selected thread (tmux `display-popup` with fzf, like ⌥x):
pick a `Back When` chip (`after <next calendar event>`, `next Monday`,
`when <Waiting On> replies`, `someone asks`, custom) and confirm the first step on
return. **Kill** sits next to **Park** with equal weight. Both play the reward.

### Session card

On Claude session end (SessionEnd/Stop hook → `/griot:wrap`), Griot writes the
session block and shows a popup: done / next / waiting, with **Another bite** and
**Done for now**.

## Reward loop

| Event | Visual | Sound (Abyssal) |
|---|---|---|
| Step done | point pulses, arc to core, core brightens, toast | single sonar ping |
| Thread unblocked | dashed ring snaps solid with a flash | double ping |
| Thread finished | point flies into the core, joins the weekly constellation | rising ping |
| Park / Kill | point dims and settles with a short shimmer | soft ping |

- Detection: the existing `bin/griot-disk` PostToolUse hook already spools vault
  writes. A write that flips a step `done: true` or changes `State` emits a
  reward event to the same spool; the map tab consumes it.
- Weekly constellation: a view (`w`) of threads and steps finished this week, by day.
- No streaks, no cross-day counters, no badges.

## Estimates

- Each finished step records estimated vs. actual minutes in the session block.
- Griot computes the median ratio over the last 10 bites and pads `Next Minutes`.
- Focus mode shows the ratio: "bites take about 1.3× your guess".

## Claude-side changes (MindVault)

1. Install **i-have-adhd** on both machines and enable always-on
   (`touch ~/.claude/.i-have-adhd-always`).
2. Charter (`Griot/_GRIOT - Charter.md`): defer to i-have-adhd for reply shape;
   every session ends with the `changed / need / next` block; details go to the
   note, not chat.
3. Schema (`Griot/_GRIOT - Schema.md`): add the fields above.
4. Skills: `/griot:meeting` and `/griot:capture` set `Changed`, `Waiting On`,
   `Owed To`, and refresh `Next`/`Steps` on every thread they touch. New
   `/griot:wrap` writes the session block.
5. Forks use Claude Code's multiple-choice prompt, with Griot's suggestion first.

## Workspaces

`workspace = "ads" | "swish"` in `~/.config/griot/config.toml`. `tasks_dir` and
the vault path stay per machine as today.

**Rings follow projects.** A ring is a project note; a thread joins it through
its `Project` link.

- Swish: project notes under `Swish Analytics/Ongoing Projects/` (e.g. SAPI
  Caching, QA Enterprise Roadmap, Suspension Chain Canary, SAPI DB Load).
- ADS: project notes under a `projects_dir` set in config (e.g. Alexander
  Digital, Lurk, Homelab, ALX).
- Ring budget: the four projects with the most open threads get rings, ordered
  by thread count (most → outermost). Everything else, plus threads with no
  project, shares the outer "Loose" ring. `[map].pin = [...]` can force a project
  onto a ring.
- A project going quiet drops off the map on its own; nothing to maintain.

## Abyssal theme

A fourth theme. Deep water; only progress glows.

| Token | Hex | Role |
|---|---|---|
| bg | `#020C10` | deep water |
| panel | `#05161D` | card fill |
| chrome | `#0E2A36` | title bars |
| chrome_text | `#BFE9E2` | text on bars |
| border | `#000000` | seams between panes |
| outline | `#12384A` | card frames, rings |
| select | `#103A47` | highlighted row |
| text | `#DDF3F0` | body |
| muted | `#86A9AE` | second tier |
| accent | `#45E6CC` | lume — moving |
| accent_bright | `#9BFFF0` | core, reward bloom |
| secondary | `#FFB36B` | changed (amber) |
| reactor | `#45E6CC` | map points |
| reactor_core | `#F2FFFD` | the core |
| ok | `#45E6CC` | done |
| err | `#FF8A9A` | you owe |

- Heartbeat animation: **drift** — braille plankton rising slowly; swirls and
  brightens ~10 s on `excite()`.
- Sound: a soft low hum plus synthesized sonar pings (single / double / rising),
  generated like the existing drive sounds in `sound.py`. Off by default.
- Rule: only `accent`/`accent_bright` and `secondary` may glow.

## Constraints

- Terminal-agnostic; macOS only, like the rest of griot.
- No hex literals outside `src/griot/theme.py`.
- House config pattern: raw dict on `Config`, `resolve()` in the owning module.
- The map is opt-in at first: `[map].enabled = false` by default until it replaces the list.
- Writes to notes stay atomic and byte-preserving (`tasks/writer.py`).
- Rendering budget: the map must stay under ~10% of one core when idle.

## Out of scope

- A web or phone view (the same fields can drive one later).
- Co-working / body-doubling check-ins.
- Cross-workspace promises ("1 owed on ADS").

## Decisions (2026-12-10)

1. **Interesting bite** — tracked from how often a thread is opened (interest
   score, above), with circling threads excluded and treated as stuck.
2. **Rings** — follow projects, not hand-picked areas or Jira epics.
3. **Back When** — a date-based trigger returns the thread to Moving
   automatically, with an amber "back" ring so the return is noticed.
   Non-date triggers (`someone asks`, `when X replies`) only flag in the brief.
