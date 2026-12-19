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
- Planning is a judgment step: Core's quiet check of the records, the extension's review if one is attached, merge, then save items and views. A review by an attached extension is saved before the reply, with one `plan view add` for each item it spoke about, also when it agrees with Core (`--differs` only when it differs); an unsaved review counts as not done.

## Ask the user when
A decision cannot be inferred from the request or from attached stack policy; the existing `todo.md` question above; two reviewers' views differ in scope, order or cost.

## Extension rules first
An extension that brings the role `plan` has its SKILL printed after this text. Work by both: that SKILL is the method, how this is done in its field; this text is the frame, what is read and recorded, the limits, and when the user is asked. The program chose it; do not look for another one. Only when nothing is printed after this text, go on here.

An attached stack may define this procedure for its own stage. Run `ops --root <workspace> skill list`; if an attached skill covers it, read that `SKILL.md` completely first and follow it. The text below is Core's general fallback. An extension can deepen a stage; it cannot change limits, work records, or the need for user approval.
