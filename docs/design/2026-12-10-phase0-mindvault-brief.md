# Brief for Griot: thread-map Phase 0 (MindVault side)

You are working in the MindVault repo. Do these items in order. Propose, show me the diff, and wait for my yes before writing anything marked **[approve]**. Keep every edit small and targeted: never rewrite a note wholesale, and leave all other bytes of a note as they are.

The griot app (a separate repo) already reads the fields below. Your job is to make the vault produce them. Formats here are exact: the app parses them.

## 0. Context you need

- Thread fields live in the task note's YAML frontmatter (`Swish Analytics/Tasks/*.md`). All fields are optional. A note with none of them still works.
- Dates and times: `Changed` and `done_at` are `YYYY-MM-DD HH:MM` (local time). `Due` and a date `Back When` are `YYYY-MM-DD`.
- Link values must be **quoted**: `Project: "[[Name]]"`, `Waiting On: "[[Other task]]"`. Unquoted `[[x]]` parses as a nested list.
- `Calls` must be **block-style YAML**. A question ending in `?` inside a `{...}` flow mapping makes the whole note fail to parse.
- Project notes live in `Swish Analytics/Ongoing Projects/` as `Name.md` or `Name/Name.md`. `Project: "[[Name]]"` resolves to either.

## 1. Install i-have-adhd on both machines

- Install the i-have-adhd skill/plugin on this machine and on the second one.
- `touch ~/.claude/.i-have-adhd-always` on each.
- Confirm it loads on session start and tell me what you saw. If a machine isn't reachable from here, give me the exact commands to run there.

## 2. Charter: `Griot/_GRIOT - Charter.md` **[approve]**

- Add a **Reply shape** rule: defer to i-have-adhd for how replies are shaped.
- Require that every task session ends with a three-line block: `changed / need / next`.
- Add: details go into the note, not into chat.
- Check that Register A (or any existing rule) does not contradict this. If it does, show me both lines and propose the fix.

## 3. Schema: `Griot/_GRIOT - Schema.md` **[approve]**

Add these fields, with exactly these types and meanings:

| Field | Type | Meaning |
|---|---|---|
| `State` | `Moving` / `Waiting` / `Parked` / `Done` / `Killed` | Map state. When absent it is derived from `Status` (In Progress, To Do, Active -> Moving; Backlog, Paused -> Parked; Done -> Done; Cancelled, Failed -> Killed). |
| `Project` | quoted `[[link]]` to a project note | Which ring the thread sits on. No project -> the outer "Loose" ring. |
| `Waiting On` | string or quoted `[[link]]` | A person or another thread. A link to a task draws an edge. |
| `Owed To` | string | Who is waiting on me. Non-empty puts the thread in "You owe". |
| `Due` | date | Deadline for an owed item. |
| `Next` | string | One step, 8 words or fewer, when/then where possible: `When standup ends, then seed partial keys`. |
| `Next Minutes` | int | Estimate for `Next`. |
| `Back When` | string or date | Re-entry trigger, required when parking. A date returns the thread to Moving on that day (griot does this itself). Non-date text (`someone asks`, `when X replies`) is only flagged by `/griot:brief`. |
| `Steps` | list of `{name, done, done_at}` | 3 to 8 items. Set `done_at` (`YYYY-MM-DD HH:MM`) when a step is marked done. |
| `Changed` | datetime | Last time Griot touched the thread for my attention. Drives the amber ring until I open it. |
| `Calls` | list of `{question, options, suggest}` | Pending forks. 2 to 3 `options`; `suggest` is one of them. Remove an entry once I decide. **Block style only.** |

Also document the `## Sessions` body block (below) and a `Calls` example:

```yaml
Calls:
  - question: Which store holds the partial keys?
    options:
      - Redis
      - Postgres
    suggest: Redis
```

## 4. New `/griot:wrap` command **[approve]**

Create `.claude/commands/griot/wrap.md`. When run at the end of a task session it must:

1. Append a block under `## Sessions` in the task note (create the heading if missing), **newest first**, exactly this shape:

   ```markdown
   ## Sessions
   ### 2026-12-10 09:32 · 32 min
   - changed: partial keys pass on 3 sports
   - need: stage access from Aric
   - next: confirm on stage
   - trail: seeded partial keys · cold-started poller · asserted rehydration · cache_helper.py:212
   ```

   When I gave an estimate for the step (`Next Minutes` at the start of the session), also write `- est: N min` as a line in the block (any position after the header). Griot's estimate padding reads it; without it the session simply doesn't count toward the ratio.

   Lowercase labels. Trail items are separated by ` · `, chronological, ending with the last file and line when there is one. The header is `### YYYY-MM-DD HH:MM · N min`.
2. Refresh `Next` (and `Next Minutes` if I gave an estimate), `Steps` (mark finished ones `done: true` with `done_at`), and set `Changed` to now.
3. Run `griot-focus stop` (in the Griot repo's `bin/`) so the focus ends. Ignore it if the command isn't found.
4. Reply in chat with only the three lines `changed / need / next`.

## 5. Update `/griot:brief` **[approve]**

Also list parked threads whose `Back When` is **not** a date (`someone asks`, `when X replies`), so they get noticed. Date triggers are handled by the griot app and need no listing.

## 6. Update `/griot:meeting` and `/griot:capture` **[approve]**

On every thread either command touches: set `Changed` to now, and refresh `Waiting On`, `Owed To`, and `Next` where the new information changes them. When a decision is needed from me, add an entry to `Calls` (block style) instead of asking in chat, with your suggestion in `suggest`.

## 7. Backfill: one pass over open tasks **[approve]**

For each open task in `Swish Analytics/Tasks/` (Status not Done/Cancelled/Failed), propose values for `State`, `Project`, `Next`, and `Steps`. Open threads number about 20 at the moment.

- Show the whole proposal as one table (task, State, Project, Next, step count), then wait for my yes or edits.
- `Project` must point at a note that exists in `Ongoing Projects/`. If no project fits, leave it off (the thread goes on the Loose ring). Do not invent project notes without asking.
- Only add or change those four fields. Do not touch `Status`, `Priority`, or the body.
- After writing, confirm every note still parses: for each file, load its frontmatter as YAML and report any failure.

## 8. Verify

- Run `/griot:lint` and report the result. If it flags the new fields, tell me what it expects instead.
- Re-parse every note you edited and report the count that parsed.
- Summarise what changed per file, and anything you could not do.
