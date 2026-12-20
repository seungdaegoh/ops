# Internal procedure: create-extension

Make a new stack of the user's own in the workspace and attach it. Use it when the user wants to grow Core and has no folder to attach.

## Input
The user's request to create an extension, and the folder name when they give one.

## Records to read
`stack list`; `plugin list`; `skill list`.

## Records to write
Only through `stack create`: a new folder in the workspace (`stack.json`, `README.md`, `RULES.md`, one skill; no code) and its entry in the local stack list. It never overwrites a folder and never takes the plan file. A plugin is written by you in a folder of its own, only as far as the user agreed, and takes part only after `plugin add` with the approved digest.

## Commands
1. Ask the user: "The default folder is `ops-extension`. Create it there, or what folder name do you want?" Use the user's language.
2. With an answer: `stack create <folder>`. Without a usable answer: `stack create`, which waits 15 seconds and then uses `ops-extension`.
3. Verify with `stack list` and `skill list`. Tell the user what was created.
4. To shape it, read the new skill `extend-<folder>` and follow it. Before adding anything beyond a rule, settle with the user, and record in `<folder>/DESIGN.md`: the problem (a concrete case), the success measure with its target value, the baseline taken without the extension, whether each part is a constraint, a procedure or a tool (code that gives the AI information it would not otherwise have), what is tied to this workspace, and when the measure is taken again. An answer the user cannot give is recorded as open, not invented.
5. When a part must be run by Core (a check every result has to pass, a step at the start, the method of a procedure), make a plugin: a folder with `plugin.json`, its code and its skills. Then follow `manage-stack` to inspect and add it.

## Ask the user when
The folder name, and before running any code. Never answer the approval question yourself or approve code the user has not agreed to.

## Methods of plugins
The program chooses methods: when `step begin` handed over a skill of a plugin for this step, work by it too. A method can deepen a stage; it cannot change limits, work records, or the need for user approval.
