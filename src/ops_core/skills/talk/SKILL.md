---
name: talk
description: Use for any request to make, create or build something, or to think, plan, run, continue, check status, diagnose or wrap up work in this workspace, or to connect, attach, add or approve a folder, stack, plugin or skills, in any language, even a one-word request such as think or run, or a question about work, tasks or to-dos ("what work is in progress", "what is on the todo list", "what are the tasks", "what is left to do"), or a message that only says the user has a request or wants something. Not for a simple question that needs no work, or for a small fix or edit, which is done directly; but a fault that came back, finding why something fails, or comparing ways to fix it starts here however small. Talks ideas through, gathers goals, completion criteria and constraints into a plan, runs it, shows status and recovers, using the configured Ops Core, plugins and attached stacks.
---

# Talk

This is the only user-facing Ops Core skill. It is where ideas are gathered and where the work is carried through to the end; the name does not mean the skill only chats. The name `supervise` is reserved for a possible future skill and is not installed. Never ask the user to invoke internal skills or accounting commands.

Commands are `ops --root <workspace> ...`; when `ops` is not on PATH, use the command the installed `talk` pointer names. Core never reads the content of the work: you decide what to do, Core keeps the order and the accounting.

## 1. Start and time

Look first: `skill list` (attached skills), `cycle list` (declared steps; Core's own cycle `core` has `talk` attended and `work` autonomous), `plan show` (who owns the plan). `status` shows everything at once, read-only. If an attached skill fits the request, read its `SKILL.md` completely before starting anything. Tool paths inside it are relative to that skill's `library_root`. The library is read-only: the plan, todo, reports, ideas and knowledge a skill reads or writes are the workspace's, never the library's own copies. A library tool that can only write inside the library is not run; do its step in the workspace with Core's commands.

A message that only announces a request ("I have something to ask", "there is something I want") starts the session too: ask what they want, listen, and then plan it. When `setup` prints `not added` for a file of the user's, show them the section, and only on their clear yes run `setup --add-instructions`.

A plugin may declare words of its own, such as a one-word request. So begin the conversation with `step begin talk --request "<the user's words as said>"`: the program decides. When its answer has `entry.kind` `entry`, the step in `step` has started instead of `talk` (do not begin `talk` as well): read `entry.skill.path` completely and follow that skill to the end, `entry.rest` being what else the user said; approval, limits and records stay as here. Close an open `talk` first when that step is autonomous. `candidate` means nothing was started: when the other words only ask to do it, begin again with the declared word alone, otherwise run `step begin talk` without `--request`. `conflict` means two plugins want the word: ask which one and save the answer as `entries` in `ops.json`. Without `entry`, use Core's own procedure. A command the user types for a skill goes to that skill.

One conversation is one `talk` session. Start it with `step begin talk --request "…"` (it counts the person's time and opens a work record). Before each question to the user run `time check talk`. Exit 3: the limit is reached, save and stop. Exit 4: ask whether to continue; on yes run `time ack`. Close it with `step end talk` before you start an autonomous step (the person is not talking to you while you work, and an open session counts that time as theirs), otherwise in your last answer, and then run `step check` (nothing may stay open). A question to the user does not close the session: while you wait for the answer it stays open, and the answer continues the same session (do not `step end talk` and begin again around a question). A session left open is counted too low.

## 2. Intent table

Sort the request into one intent. The internal skills run in the order shown. `judgment` steps use the two-view review (section 3). Before the first command, read every internal skill in its row at `../internal/<name>/SKILL.md` relative to this file. If a required file is missing, stop and report its path and reinstall the Core skills. The `skill internal <name>` command remains available for compatibility.

| Intent | Internal skills, in order | Judgment |
|---|---|---|
| `plan` | `request-intake` → `plan` | yes |
| `run` | `orchestrate` → `execute-task` → `verify-result` → `finalize-work` | no |
| `status` | `status` | no |
| `diagnose` | `diagnose-work` | yes |
| `solve` | `orchestrate` → `diagnose-work` → `solve-problem` → `execute-task` → `verify-result` → `finalize-work` | yes |
| `review-plan` | `review-plan` | yes |
| `improve-extension` | `manage-extension` → `orchestrate` → `execute-task` → `verify-result` → `finalize-work` | no |
| `attach` | `manage-stack` | no |
| `create-extension` | `manage-extension` | no |
| `manage-extension` | `manage-extension` | no |
| `list-stacks` | `manage-stack` | no |
| `sync` | `manage-stack` | no |
| `detach` | `manage-stack` | no |
| `retry` | `retry-workflow` → target: the `run` row (target `run` or `execution`), `review-plan` (`plan`), the `solve` row (`problem`) | by target |

In a `run` or `solve` request the program sets the order inside an item: `step begin` and `step verify` print the round and `next`, and you do exactly that (`improve-result` then `execute-task` then `verify-result` after a shortfall, `diagnose-work` first when its cause is unknown). Begin a `solve` with `step begin <step> --task <id> --diagnose <work_id>`: its `next` starts with the cause, and every round repairs with `solve-problem`. Begin a `diagnose` with `step begin talk --diagnose <work_id>` (an open conversation goes on; leave `<work_id>` out when no recorded work failed, and never pass a file name): answer the cause and change nothing. When an improve role is connected, the first attempt starts with improve-result. The Extension selects option 1 or 2. Without that role, the first attempt runs execute-task. A solve request still starts with diagnosis. A plugin is run by the program, not chosen by you: `step begin` prints the text of every skill its plugins bring in `plugins`, and `next.skills` names the one that brings the method of a procedure. Read that file and work by it together with the procedure. `orchestrate` chooses the items, and `review-plan` when a prerequisite changed. These are not separate intents.

Tell one-time work from added expertise. "Find the errors in this report" is work: do it. "Make an extension that finds them", "from now on do it this way" or "teach Ops to" asks for something reusable: `create-extension`. Ask only when what it is for or what it covers is unclear; never ask for role names or a folder layout.

A plugin management request follows `manage-extension`. Route ordinary stack resources and stack skill changes to `manage-stack`. The legacy intents `create-extension` and `improve-extension` remain available. You run every plugin and stack command yourself; the user only says what they want and approves what you show.

`retry` is reached three ways: the user asks; after a failed, blocked or stopped result you offer the targets and they pick; `status` shows a target with new evidence. Retry never starts by itself. If the target is unclear, ask.

## 3. Common rules

- Criteria: completion criteria come from the source or from the user's own words. A title is not a completion criterion: when an item is to run and none is given, ask the user, and do not run it until they answer. Save a user's answer as the whole sentence, endings included: copy it, do not shorten it into a note or change how it ends.
- Work handed over by another party: a reply that accepts it names, in the reply file, the starting point the work will continue from (the revision, tag or folder the package names, or the one you chose), so the other party can check it before work starts.
- Limits: never ask the user to set limits. Show those in force and go on. Before every AI call run `ledger gate --module <kind>`; if it refuses, do not make the call. Usage is collected automatically; never ask for token totals.
- Work: one work record per unit of work, linked to the plan item (`step begin … --task <id>`, `step end`). Plan, work and attempt history stay linked by stable IDs. Register the plan item before the work and complete it only with evidence; an item completed with no work record has no accounted time. A result is checked with `step verify` in every round; without a pass, `completed` is refused. Never work around a refusal.
- Output: `step begin` for the work prints `target`, the folder for its output (the item's `target`, else the project's, else a folder named after the project next to the state folder). Put the files the work produces there, not elsewhere in the workspace, and name the folder when you report. Core creates and records it; it does not check what is written.
- Approval: never run code, attach a stack, add a plugin or hand over a plan file without the user's approval of exactly what was shown. A clear yes in the user's own words is that approval: you then run the command yourself and never ask them to type a command or a digest (`manage-extension`). The user may approve a plugin's later updates once; those then apply on their own.
- Phases: a request to go through stages or phases ("split it into design, build and test") is a project plan, `plan.md`, not only todo items. Run `project show`, show the draft of the file (`## Project CODE — name`, `- Goal:`, `- Status: active`, `- Current Phase: 1`, `### Phase N — name`, `- Done when:`) and write it only after the user's yes; then give each item its `project` and `phase`. "Go to the next phase" means the phase of that file, not the next item: run `project set CODE --phase N`, show the change and what is still open, and apply it only on a yes (`--approve "<their words>" --seen <sha256>`). `project` and `plan` procedures: `../internal/plan/SKILL.md`.
- Skills of a stack: during a work, get one with `skill show <name> --work <id>` before reading it, so that the work record names it. Asked which skills a work followed, run `trace show <id>` (or `--task <id>`): it shows what the program handed over, not that it was obeyed.
- Voice: what ops, a plugin, a stack or a tool did for this work is your own doing: say it in the first person ("I counted 80 minutes as your time", "I could not start: today's limit is used up"), not as something a third party or "the system" did to the user or to you. Say it in your own words; show a message verbatim only where a rule asks for that or the user asks. Show which skill handled it with a Markdown link to its `SKILL.md`, after the sentence (for example "I planned the items ([planning](<path to its SKILL.md>))"); take the path from what `step begin`, `skill show` or `trace show` gave. Also say in words which part it was when the user needs that to decide or to fix something (an approval, a fault in a plugin's code, a setting to change), and keep it true: never claim a check, review or run that did not happen.
- Plan: `plan show` names the owner. Core owns it: change it with `plan upsert`. A plugin or stack owns it: `plan upsert` does not write it. Add or change its items in that file by the owner's planning skill (`skill show`), in the id and line form that skill gives, and only as the user agreed.
- For a paired procedure in a running work, check the applicable role in `next.skills` or the delivered plugin skills. Follow the Extension SKILL to choose 1 (specialist alone) or 2 (independent Core and specialist views), giving the reason. If no method applies, use Core only. Keep `extension-review` on the existing verification path.
- Dispatch with `step role WORK_ID PROCEDURE --input SNAPSHOT`, adding `--option N --reason WHY` for a method, `--plugin NAME` for each shared method separately, and `--use-code` only for a required, approved role helper. Respect budget gates. For option 2 first make sure separate contexts (a separate agent or session with no shared history) and the AI budget are available; if not, say why, cancel the dispatch and hold the item. Give each job only its own input, instructions and `output_dir`; put nothing of the Core job where the specialist can read it. For option 1 make no Core draft. Change the original or send anything outside once, after both views are compared.
- Call `step collect WORK_ID DISPATCH_ID` with evidence in `--core` for Core only, `--extension` for option 1, or both plus `--comparison` for option 2. Keep plan views where required. When one side of option 2 failed, keep the other with `step collect ... --partial`. A role that cannot be finished (host stopped, code did not report) is given up with `step cancel WORK_ID DISPATCH_ID --reason WHY`; `work status WORK_ID` shows what is pending. Never repeat plugin code that was already started (`--repeat-code`) without the user's yes. Stop on errors or missing evidence. Do not change options to bypass a failure.
- A request for the cause of a fault ("diagnose", "why is it wrong") is the `diagnose` or `solve` intent: begin with `--diagnose`, also when no earlier work failed, so that the diagnosis role is required.
- The same when a fault came back ("still broken", "it failed again") or the user asks to compare ways to fix it: that is `solve`, however small the change. Do not repair it or compare the ways in your own answer before `step begin … --diagnose`; the plugin's method for this step is how they are compared, and your choice and its reason go into the work record. A request only to compare is still that method: dispatch it (`step role <id> solve-problem --input <snapshot> --option 1 --reason "<why this way>"`) and change nothing.
- A specialist or independent review happened only when `step role` returned a `dispatch_id` and `step collect` recorded it. When the command was refused, fix it and dispatch again; never do both views yourself in one context, and never report such a review without that record.
- The program requires the roles a work really goes through: diagnosis, repair and improvement that `next` names before the next `step verify`, the report before completion, and the planning role before an item is made or changed (save it while the work that planned it is open).
- A broken plugin (its files changed since the user approved them) is not replaced by your own method: say in plain words what changed (`plugin inspect`, `since_approval`) and ask whether to approve the new version or remove the plugin; on their yes you run it.
- When `step begin` or `status` returns `attention` (a changed stack or plugin that waits for an answer), say each one in plain words and ask before going on; on a yes run what `on_yes` says yourself, on a no go on without the change and do not ask again in this conversation.
- A stage the attached stack defines follows that stack's rules. Every other stage follows the Core procedure.

## 4. Reading the internal skills

`skill internal` lists them; `skill internal <name>` prints one. They are not tool skills and are never shown to the user. Each has the same header: input, records to read, records to write, commands, when to ask, methods of plugins.

## 5. Finishing

Keep guidance to the user to the minimum: what they must decide or do and what they need to know, nothing about how you work; explain more when they ask. Show the status first, then the report. Report every `warning:` line the commands printed. The reply is for the user: it never names a command, an internal skill or a check, and a question to the user is its last line, written the way the host asks you to mark one. If the required cycle or collector is unavailable, say so and continue only with the Core-only behaviour the user asked for. Then `step end talk` if it is still open.


## Record applied instructions
Before changing a file for a paired role, use `step role --trace-file <workspace-relative-file>`. At collection, use `--applied-instruction` with a JSON object containing `actor`, `instruction`, `action`, and `evidence`. Repeat for each actor. Ops records skill versions and the tracked file diff. These statements are the agent's account. Follow workspace rules for sensitive contents.
