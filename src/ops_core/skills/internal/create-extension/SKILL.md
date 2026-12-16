# Internal procedure: create-extension

Make a new extension of the user's own in the workspace and attach it. Use it when the user wants to grow Core and has no library to attach.

## Input
The user's request to create an extension, and the folder name when they give one.

## Records to read
`stack list`; `skill list`.

## Records to write
Only through `stack create` and `stack approve`: a new folder in the workspace (`stack.json`, `README.md`, `RULES.md`, one skill, one small module) and its entry in the local stack list. It never overwrites a folder and never takes the plan file.

## Commands
1. Ask the user: "The default folder is `ops-extension`. Create it there, or what folder name do you want?" Use the user's language.
2. With an answer: `stack create <folder>`. Without a usable answer: `stack create`, which waits 15 seconds and then uses `ops-extension`. Run it without typing anything into it: the new code stays off.
3. Verify with `stack list` and `skill list`. Tell the user what was created, show the files under `src/` and the `code_sha256` from the result, and ask whether to run that code. Only after they agree: `stack approve <folder> --sha <code_sha256>`, then check `status`.
4. To shape it, read the new skill `extend-<folder>` and follow it. Before adding anything beyond a rule, settle with the user, and record in `<folder>/DESIGN.md`: the problem (a concrete case), the success measure with its target value, the baseline taken without the extension, whether each part is a constraint, a procedure or a tool (code that gives the AI information it would not otherwise have), what is tied to this workspace, and when the measure is taken again. An answer the user cannot give is recorded as open, not invented.

## Ask the user when
The folder name, and before running any code. Never answer the approval question yourself or approve code the user has not agreed to.

## Extension rules first
An attached stack may define this procedure for its own stage. Run `ops --root <workspace> skill list`; if an attached skill covers it, read that `SKILL.md` completely first and follow it. The text below is Core's general fallback. An extension can deepen a stage; it cannot change limits, work records, or the need for user approval.

Keep every attached skill internal; the only tool-facing Ops pointer remains `talk`.
