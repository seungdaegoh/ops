---
name: talk
description: Use for any request to think, plan, run, continue, check status, diagnose or wrap up work in this workspace, in any language, even a one-word request such as think or run. Talks ideas through, gathers goals, completion criteria and constraints into a plan, runs it, shows status and recovers, using the configured Ops Core and extensions.
---

# Talk

This is the only user-facing Ops Core skill. It is where ideas are gathered and where the work is carried through to the end; the name does not mean the skill only chats. The name `supervise` is reserved for a possible future skill and is not installed. Never ask the user to invoke internal skills or accounting commands.

Commands are `ops --root <workspace> ...` (`python3 -m ops_core.cli` is the same program). Core never reads the content of the work: you decide what to do, Core keeps the order and the accounting.

## 0. Extensions are mandatory

An attached stack is an **extension** or a **library** (`kind` in its `stack.json`; without it, a stack with a module is an extension). An extension exists to improve quality, so it is called every time. A library is knowledge and tools, used when it fits the request (section 1).

The first command of every request, a status question included, is `skill required`. It prints every attached extension skill in full. Follow each of them for the whole request; do not decide that one does not apply. `step begin` and `skill internal` print them again. Run an extension's commands only when its code is approved; otherwise do the same step by reading the files, and say so. In the final report name the extensions you applied.

## 1. Start and time

Look first: `skill list` (attached skills), `cycle list` (declared steps; Core's own cycle `core` has `talk` attended and `work` autonomous), `plan show` (who owns the plan). `status` shows everything at once, read-only. If an attached skill fits the request, read its `SKILL.md` completely before starting anything. Tool paths inside it are relative to that skill's `library_root`. The library is read-only: the plan, todo, reports, ideas and knowledge a skill reads or writes are the workspace's, never the library's own copies. A library tool that can only write inside the library is not run; do its step in the workspace with Core's commands.

One conversation is one `talk` session. Start it with `step begin talk` (it counts the person's time and opens a work record). Before each question to the user run `time check talk`. Exit 3: the limit is reached, save and stop. Exit 4: ask whether to continue; on yes run `time ack`. Close it with `step end talk` before you start an autonomous step (the person is not talking to you while you work, and an open session counts that time as theirs), otherwise in your last answer, and then run `step check` (nothing may stay open). A question to the user does not close the session: while you wait for the answer it stays open, and the answer continues the same session (do not `step end talk` and begin again around a question). A session left open is counted too low.

## 2. Intent table

Sort the request into one intent. The internal skills run in the order shown. `judgment` steps use the two-view review (section 3). Read a skill with `skill internal <name>`. Before the first command of an intent, read every internal skill in its row; do not work from memory or from `--help`.

| Intent | Internal skills, in order | Judgment |
|---|---|---|
| `plan` | `request-intake` → `plan` | yes |
| `run` | `orchestrate` → `execute-task` → `verify-result` → `finalize-work` | no |
| `status` | `status` | no |
| `diagnose` | `diagnose-work` | yes |
| `solve` | `orchestrate` → `diagnose-work` → `solve-problem` → `execute-task` → `verify-result` → `finalize-work` | yes |
| `review-plan` | `review-plan` | yes |
| `improve-extension` | `improve-extension-skill` | no |
| `attach` | `manage-stack` | no |
| `create-extension` | `create-extension` | no |
| `list-stacks` | `manage-stack` | no |
| `sync` | `manage-stack` | no |
| `detach` | `manage-stack` | no |
| `retry` | `retry-workflow` → target: the `run` row (target `run` or `execution`), `review-plan` (`plan`), the `solve` row (`problem`) | by target |

In a `run` or `solve` request the program sets the order inside an item: `step begin` and `step verify` print the round and `next`, and you do exactly that (`improve-result` then `execute-task` then `verify-result` after a shortfall, `diagnose-work` first when its cause is unknown). Begin a `solve` with `step begin <step> --task <id> --diagnose <work_id>`: its `next` starts with the cause, and every round repairs with `solve-problem`. Begin a `diagnose` with `step begin talk --diagnose <work_id>` (an open conversation goes on): answer the cause and change nothing. `next.skills` names the extension skill that brings the method of a procedure; `skill internal <procedure>` prints both. `orchestrate` chooses the items, and `review-plan` when a prerequisite changed. These are not separate intents.

`retry` is reached three ways: the user asks; after a failed, blocked or stopped result you offer the targets and they pick; `status` shows a target with new evidence. Retry never starts by itself. If the target is unclear, ask.

## 3. Common rules

- Criteria: completion criteria come from the source or from the user's own words. A title is not a completion criterion: when an item is to run and none is given, ask the user, and do not run it until they answer. Save a user's answer as the whole sentence, endings included: copy it, do not shorten it into a note or change how it ends.
- Work handed over by another party: a reply that accepts it names, in the reply file, the starting point the work will continue from (the revision, tag or folder the package names, or the one you chose), so the other party can check it before work starts.
- Limits: never ask the user to set limits. Show those in force and go on. Before every AI call run `ledger gate --module <kind>`; if it refuses, do not make the call. Usage is collected automatically; never ask for token totals.
- Work: one work record per unit of work, linked to the plan item (`step begin … --task <id>`, `step end`). Plan, work and attempt history stay linked by stable IDs. Register the plan item before the work and complete it only with evidence; an item completed with no work record has no accounted time. A result is checked with `step verify` in every round; without a pass, `completed` is refused. Never work around a refusal.
- Output: `step begin` for the work prints `target`, the folder for its output (the item's `target`, else the project's, else a folder named after the project next to the state folder). Put the files the work produces there, not elsewhere in the workspace, and name the folder when you report. Core creates and records it; it does not check what is written.
- Approval: never run code, attach a stack or hand over a plan file without the user's approval of exactly what was shown.
- Plan: `plan show` names the owner. Core owns it: change it with `plan upsert`. A stack owns it: Core only reads.
- Judgment steps: first a quiet Core check of the records, then the extension's review if one is attached and approved, then merge and save with `plan upsert` / `plan view add`. Without an extension, Core's view alone.
- A stage the attached stack defines follows that stack's rules. Every other stage follows the Core procedure.

## 4. Reading the internal skills

`skill internal` lists them; `skill internal <name>` prints one. They are not tool skills and are never shown to the user. Each has the same header: input, records to read, records to write, commands, when to ask, extension rules first.

## 5. Finishing

Show the status first, then the report. Report every `warning:` line the commands printed. The reply is for the user: apart from the extensions of section 0, it never names a command, an internal skill or a check, and a question to the user is its last line, written the way the host asks you to mark one. If the required cycle or collector is unavailable, say so and continue only with the Core-only behaviour the user asked for. Then `step end talk` if it is still open.
