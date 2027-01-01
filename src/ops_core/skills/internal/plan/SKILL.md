# Internal procedure: plan

Create or revise plan items. Check the owner first with `ops --root <workspace> plan show`.

## Input
Proposed items from `request-intake` or an edit the user asks for; for a review, the changes from `review-plan`.

## Records to read
`plan show` (owner, items, `edited_views`); `cycle list`; for a stack-owned plan, the plan file as a document.

## Records to write
Core owns the plan: structured items through `plan upsert` (prior revisions are kept; the read-only view is regenerated). A stack owns it: Core only reads; do not run `plan upsert`; change it by that stack's own rules. Views from a second reviewer: `plan view add` (stored separately, whoever owns the plan).

## Commands
- The first time a plan is made from an existing todo or task list, save every item it holds: finished ones as `completed` (their summary or title as `acceptance`), waiting ones as `blocked`, open ones as `ready` or `planned`. Keep their ids exactly as written, character for character (`A-1~A-4` stays `A-1~A-4`); the program refuses a changed copy.
- A title is not a completion criterion. When an item is to run and neither the source nor the user gives one, ask; save the answer as an `acceptance` line in the user's own words, without rewording or adding lines they did not say. Save a user's answer as the whole sentence, endings included: copy it, do not shorten it into a note or change how it ends.
- An item the user does not want is set `cancelled`; it is not removed and not run.
- A request that holds more than one piece of work is broken down: one plan item for each piece, in the order the work has to happen, with `depends_on` for what must come first. For an item you make from a request, leave `id` out: Core gives it `<project code>-T-<number>` (for example `RU-T-01`) and prints the item, so read the id back from the output before you use it in `depends_on` or in your reply. Keep an id that a source list already writes (see above).
- Every item has `title`, `status` and, for an item that exists already or comes from a source list, `id`. `acceptance` (the completion criteria) is required when the status is `ready`, `in_progress` or `completed`. A `planned` or `blocked` item that is not yet clear may carry `open_questions` (things still to ask) instead. Do not invent criteria to fill the gap; ask, then replace the questions with criteria.
- `plan show` also lists `edited_views` when someone changed the generated view by hand and Core kept that copy aside (`todo.edited*.md` in the state folder's `plan/`). Tell the user at once, ask what they changed, save it with `plan upsert`, and only then remove the kept copy.
- An existing `todo.md` is never overwritten. While Core owns the plan, make the generated view in another file (`setup --view todo.core.md`) and leave `todo.md` as it is. If the user says that `todo.md` is the real source of the plan, hand it over as a stack-owned plan file: show the path and what will change, get approval, and only then use `--approve-plan` (or `stack approve --plan`).
- Where the plan file is: `plan.file` in `ops.json` (relative to the workspace root or absolute, also outside it). It wins over the file a plug-in declares; without it the file is `todo.md` in the workspace root. When the user asks to keep the plan somewhere else, set `plan.file` there and show the result of `plan show`. Use the configured file directly when its folder is already open in the agent, including when it is outside the Ops work folder. If the agent lacks access, tell the user to add the file's folder (Claude Code: `/add-dir <folder>`) and keep the plan at its configured path.
- Planning is a judgment step: follow the entry skill's role workflow, compare only for option 2, then save items and views. A review made that way is saved before the reply, with one `plan view add` for each item it spoke about, also when it agrees with Core (`--differs` only when it differs); an unsaved review counts as not done.

- Project phases are optional and live in `plan.md` (`ops.json` `project.plan_file`). `project show` reads it. When the user asks to split work into phases, show a draft and write the file only after their yes (`## Project CODE — name`, `- Goal:`, `- Status:`, `- Current Phase:`, `### Phase N — name`, `- Done when:`). Give an item its `project` and `phase`; only the current phase of an active project starts. To move on, run `project set <code> --phase N`, show the change and the open items, and only on the user's yes run it again with `--approve "<their words>" --seen <sha256>`. Phase, goal, criteria and status are the user's to decide; no answer is not a yes.

## Ask the user when
A decision cannot be inferred from the request or from attached stack policy; the existing `todo.md` question above; two reviewers' views differ in scope, order or cost.

## Methods of plugins
The program chooses methods: `step begin` hands over the skills of this step's plugins and `next.skills` names the one for this procedure (role `plan`); read it and work by both. That skill is the method, how this is done in its field; this text is the frame. A method can deepen a stage; it cannot change limits, work records, or the need for user approval.
