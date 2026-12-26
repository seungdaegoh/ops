# Internal procedure: status

Show where things stand, read-only: budget, time, open work, the plan, stacks, collection state and the plugins.

## Input
The user's question ("where are we?", "how much budget is left?"), or a finished run whose completed state must be shown before its report.

## Records to read
One command: `status` (JSON). It holds the weekly and daily usage with limits, AI time A and B, person time, open and recent work, the plan owner and counts, attached stacks, plugins (a `broken` one with its reason), the collection state, each status section by name, and the knowledge folders. `step check` lists anything left open; `checkup` is for settings and attachment problems, not for status.

## Records to write
None. A status request changes no state, and `status` writes no file.

## Commands
1. Run `status` and show the parts that answer the question; do not dump it all.
2. A collection gap (`collection.sources[].ok` false, or `collected` false) is shown as a gap, never as zero usage; `ledger sync` collects again.
3. A section with an `error` is reported by name with its message; the other sections are still shown.
4. `knowledge` is a list of folders for you to read when the question needs them.
5. A finished run shows its completed state first, then the report.
6. `phases` holds the projects of `plan.md`: show each one's status, current phase of how many, and open items; show its `errors` with the line.

## Ask the user when
Never for a read. Offer a next step only if something is open (`open_items`), a limit is near, an `edited_views` file is waiting, or a retryable target exists (a `failed`, `blocked` or stopped work).

## Methods of plugins
The program chooses methods: when `step begin` handed over a skill of a plugin for this step, work by it too. A method can deepen a stage; it cannot change limits, work records, or the need for user approval. Status sections of plugins are shown as they are.
