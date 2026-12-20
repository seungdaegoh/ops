# Internal procedure: manage-stack

Attach a stack, or add a plugin. A **stack** is a folder of documents the agent may read (skills, knowledge, policy); code in it may only add commands. A **plugin** is a folder with `plugin.json`, optional code and skills that Core runs itself: checks of results, steps at the start of a work, the method of a procedure, optionally the plan file. A folder is one or the other. Never edit the folder or `ops.json` yourself.

## Input
The user's request to attach, add, list, sync, turn off or on, detach or remove, with the folder or the name.

## Records to read
`stack inspect <folder>` or, when it has a `plugin.json`, `plugin inspect <folder>` (both read-only: source, skills, files, digest); `stack list`; `plugin list`; `plan show`.

## Records to write
Only through the commands: `stack attach|sync|approve|disable|enable|detach` and `plugin add|remove` (they write Core's local lists and, with approval, the `plan` entry of `ops.json`). For a folder without `stack.json`, `stack attach` also writes one in the state folder (`stack list` shows its path); edit it only when the user asks for a different selection or a module, then run `stack sync`.

## Commands for a stack
1. `stack inspect <folder>`. Summarize it for the user.
2. When it has code, ask whether to run it; the user approves the shown `code_sha256`.
3. `stack attach <folder>`, adding `--approve-code <code_sha256>` only when the user agreed.
4. Verify with `stack list`, `skill list` and `checkup`; report anything pending or any warning.
5. Later: `stack sync` after the folder changed (changed code stays off until `stack approve <name> --sha <new digest>`), `stack disable <name>` and `stack enable <name>`, `stack detach <name>`.

## Commands for a plugin
1. `plugin inspect <folder>`. Show the user what it declares (`steps`, `points`, skills, `plan_source`), its files and the digest.
2. Ask for approval, separately for each that applies: running it (the shown `sha256`); handing the plan file to it (`plan_source`).
3. `plugin add <folder> --approve <sha256>`, adding `--approve-plan` only when the user agreed to that.
4. Verify with `plugin list` and `status`.
5. Later: any change in its files makes it `broken` and its steps cannot be completed. Show the change; the user approves it again (`plugin inspect`, then `plugin add`) or asks to remove it (`plugin remove <name>`, which gives the plan file back).

## Ask the user when
Always before running code or handing over the plan file, and whenever a command reports a conflict. Never pass `--approve-code`, `--approve` or `--approve-plan` without the user's approval of exactly what was shown.

## Methods of plugins
The program chooses methods: when `step begin` handed over a skill of a plugin for this step, work by it too. A method can deepen a stage; it cannot change limits, work records, or the need for user approval.
