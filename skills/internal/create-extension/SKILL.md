# Internal procedure: create-extension

Make an extension of the user's own, or add something new to one, and join it to Core's workflow. Use it when the user asks to create or extend an extension (skill) and has no folder to attach. The user says only what they want: you run every command here yourself and never ask them to type one.

## Input
What the user wants done differently and when it happens, and the folder name when they give one.

## Records to read
`stack list`; `plugin list`; `skill list`; the files of the extension being extended.

## Records to write
`stack create` writes only a new folder in the workspace (`stack.json`, `README.md`, `RULES.md`, one skill; no code) and its entry in the local stack list; it never overwrites a folder and never takes the plan file. A plugin is written by you in a folder of its own, only as far as the user agreed, and takes part only after `plugin add` with the approved digest.

## Commands
Choose the smallest part that does what was asked. A concrete need comes first: when it is missing, ask one question and stop.

| The user wants | Make | Where it joins |
|---|---|---|
| a working rule, knowledge, or a procedure to follow when it fits | a file or skill in a stack | read when the request fits |
| their own way of doing one of Core's procedures | a plugin with a skill for that role | handed over by `step begin` |
| a check every result must pass, or a step at the start of a work | a plugin with a handler | run by `step begin` or `step verify` |

For a stack:
1. A new one: ask "The default folder is `ops-extension`. Create it there, or what folder name do you want?" in the user's language, then `stack create <folder>` (without a usable answer `stack create` waits 15 seconds and uses `ops-extension`). Verify with `stack list` and `skill list`.
2. Shape it, or one that exists, by its skill `extend-<folder>`, then `stack sync`. Before adding anything beyond a rule, settle with the user, and record in `<folder>/DESIGN.md`: the problem (a concrete case), the success measure with its target value, the baseline taken without the extension, whether each part is a constraint, a procedure or a tool (code that gives the AI information it would not otherwise have), what is tied to this workspace, and when the measure is taken again. An answer the user cannot give is recorded as open, not invented.

For a plugin:
0. Derive only the roles the request needs: finding a cause is `diagnose`; finding and fixing is `diagnose` and `solve`; do not add others. Look at `plugin list` first. For a plugin of skills only, start with `plugin draft <folder> --role <role> [--role <role>]`: it writes `plugin.json` and one `SKILL.md` per role, registers nothing and overwrites nothing. When it refuses (the folder exists, or another plugin already brings a role), tell the user and edit the existing one or agree another way. Replace every `TODO:` line, then continue at step 2.
1. Write the folder: `plugin.json`, an optional Python module for handlers (declare `role` for calculations requested via `--use-code`), and a `SKILL.md` for each role it brings. To add to a plugin that exists, edit its folder; it is then broken and its steps cannot be completed until step 3, so do not start while a work of those steps is open.

   ```json
   {"name": "quality", "version": "0.1.0", "api_version": 1,
    "module": {"name": "ext_quality", "path": "src"}, "code": ["src"],
    "skills": {"improve": "skills/improve-report"},
    "steps": ["work"], "points": ["verify"]}
   ```

   `steps` names the steps it takes part in (`["*"]` is every step). `skills` maps a role to a skill folder: `plan` (request-intake, plan, review-plan), `prepare` (improve-extension-skill), `diagnose`, `solve`, `improve` (improve-result), `report` (finalize-work), `retry`, `verify` (the review a check asks for). `points` names the handlers the module registers in `register(registry)` with `registry.add_stage_handler(point, handler)`:
   - `role(ctx, request)` returns a nonempty JSON object. It is called only with `step role --use-code`. Use it for bounded calculations, checks or repeat-safe automation. Send the output to the specialist only.
   - `begin(ctx, request)` returns None or `{"message", "instructions"}`; an error stops the start.
   - `verify(ctx, request)` returns `{"status": "pass"|"fail"|"need_agent", "score", "message", "instructions", "result_file"}`; only `status` is required. `request` has `step`, `work_id`, `tasks`, `target`, `artifacts` (rows with `path`), `criteria`, `round`, `previous`.
   - `improve(ctx, request, verdict)` returns text after its own fail: what to change in the means that made the result.

   Map each role to one folder with one entry SKILL.md. List supporting files by relative path, conditions and order. Gather one role result with evidence. When available, see the workspace guide PLUGIN_ROLE_SKILL_SPEC.md.
   For roles other than `verify`, write selection guidance in the SKILL. Choose 1 for a specialist result alone or 2 when an independent Core view adds value. Explain the choice using the current input. For a skill-only plugin omit `module`, `code`, `points` and `plan_source`.
   Keep a handler short and able to fail: a check that cannot judge returns `fail` or `need_agent`, never `pass`.
2. `plugin inspect <folder>` and fix every row of `warnings` (a drafted plugin is refused until they are fixed). Tell the user in plain words when it takes part, what it checks or changes, its files, and ask for approval of exactly that.
3. `plugin add <folder> --approve <sha256>` (`--approve-plan` only when the user agreed to that), then `plugin list`: it must be `active`.
4. Tell the user in one line that it is joined; from the next work of those steps Core hands over its skills and runs its handlers by itself.

## Ask the user when
The need is unclear, the folder name of a new stack, and before running any code. Never answer the approval question yourself or approve code the user has not agreed to.

## Methods of plugins
The program chooses methods: when `step begin` handed over a skill of a plugin for this step, work by it too. A method can deepen a stage; it cannot change limits, work records, or the need for user approval.
