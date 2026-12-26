# Internal procedure: request-intake

Turn what the user said into a goal, an expected result, completion criteria, constraints and open decisions. The first half of a `plan` intent.

## Input
The user's words, in the order they gave them; the current plan if any.

## Records to read
`plan show` (is the item new or a revision?); `project show` (is there a `plan.md`, and which phase is current: an item of a project names its `project` and `phase`; work to be split into stages gets a `plan.md` only after the user approves the draft); `skill list` and `cycle list` for what is attached.

## Records to write
None yet. The result goes to `plan` as proposed items; keep the user's own words where they define scope.

## Commands
Ask short, specific questions only where the answer cannot be inferred. Write the goal, result, `acceptance` lines (each checkable), constraints and unresolved decisions. If the criteria are not yet known, hand over `open_questions` instead of inventing criteria. A title is not a completion criterion: for an item that is to run, ask, and keep the answer in the user's own words. Save a user's answer as the whole sentence, endings included: copy it, do not shorten it into a note or change how it ends.

## Ask the user when
The goal, the completion criteria or a constraint is unclear; the request spans more than one item and the order matters.

## Methods of plugins
The program chooses methods: `step begin` hands over the skills of this step's plugins and `next.skills` names the one for this procedure (role `plan`); read it and work by both. That skill is the method, how this is done in its field; this text is the frame. A method can deepen a stage; it cannot change limits, work records, or the need for user approval. Domain-specific intake fields belong to the plugin's method.
