# Internal procedure: manage-stack

Manage a stack containing documents the agent may read (skills, knowledge, policy); its code may only add commands. Plugin requests use `manage-extension`.

## Input
The user's request to create, attach, list, sync, turn off or on, detach a stack, or improve its skill, with the folder or name.

## Records to read
`stack inspect <folder>` (read-only: source, skills, files, digest); `stack list`; `skill list`; and the stack's own rules.

## Records to write
Use `stack create|attach|sync|approve|disable|enable|detach` for registration. For a folder without `stack.json`, `stack attach` also writes one in the state folder (`stack list` shows its path); edit it only when the user asks for a different selection or a module, then run `stack sync`. Skill edits are limited to the requested stack and its rules.

## Commands for a stack
1. A folder named without a path is looked for in the workspace root first; ask for a location only if it is not there. `stack inspect <folder>`. Summarize it for the user.
2. When it has code, ask whether to run it; the user approves the shown `code_sha256`. When `plugins` lists folders, attaching does not register them: run `plugin inspect` on each and put it in the same question, saying in plain words what it adds (steps, roles). A plugin with `plan_source` takes over the plan only when added with `--approve-plan`: ask about that as a separate choice and never say that adding the plugin moves the plan and, when it is published in a Git repository, offering that its later updates apply on their own.
3. `stack attach <folder>`, adding `--approve-code <code_sha256>` only when the user agreed. Then, only for the plugins the user agreed to, `plugin add <folder> --approve <sha256>` (see `manage-extension`, install).
4. Verify with `stack list`, `skill list` and `checkup`; report anything pending or any warning.
5. Later: `stack sync` after the folder changed (changed code stays off until `stack approve <name> --sha <new digest>`), `stack disable <name>` and `stack enable <name>`, `stack detach <name>`.

## Create or improve a stack skill
For a new stack use `stack create <folder>`, then check `stack list` and `skill list`. Follow its own `extend-<folder>` skill and `stack sync`. For an existing stack skill, identify its owner and contribution rules, agree on completion criteria and test input, make and verify a work copy, show the diff, apply approved changes and run `stack sync`.

## Ask the user when
Always before running code and whenever a command reports a conflict. Never pass `--approve-code` without the user's approval of exactly what was shown.

## Methods of plugins
The program chooses methods: when `step begin` handed over a skill of a plugin for this step, work by it too. A method can deepen a stage; it cannot change limits, work records, or the need for user approval.
