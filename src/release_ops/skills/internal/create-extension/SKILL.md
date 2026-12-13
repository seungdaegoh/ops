# Internal procedure: create-extension

Make a new extension of the user's own in the workspace and attach it. Use it when the user wants to grow Core and has no library to attach.

## Input
The user's request to create an extension, and the folder name when they give one.

## Records to read
`stack list`; `skill list`.

## Records to write
Only through `stack create`: a new folder in the workspace (`stack.json`, `README.md`, `RULES.md`, one skill, one small module) and its entry in the local stack list. It never overwrites a folder and never takes the plan file.

## Commands
1. Ask the user: "The default folder is `ops-extension`. Create it there, or what folder name do you want?" Use the user's language.
2. With an answer: `stack create <folder>`. Without a usable answer: `stack create`, which waits 15 seconds and then uses `ops-extension`.
3. Verify with `stack list`, `skill list` and `status`. Tell the user what was created, that its template code was approved as written, and that later changes need their approval.
4. To shape it, read the new skill `extend-<folder>` and follow it.

## Ask the user when
The folder name, and before any change after creation. Never pass an approval for code the user has not seen except through `stack create`.

## Extension rules first
An attached stack may define this procedure for its own stage. Run `release-ops --root <workspace> skill list`; if an attached skill covers it, read that `SKILL.md` completely first and follow it. The text below is Core's general fallback. An extension can deepen a stage; it cannot change limits, work records, or the need for user approval.

Keep every attached skill internal; the only tool-facing Ops pointer remains `talk`.
