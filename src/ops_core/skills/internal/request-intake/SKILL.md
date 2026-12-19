# Internal procedure: request-intake

Turn what the user said into a goal, an expected result, completion criteria, constraints and open decisions. The first half of a `plan` intent.

## Input
The user's words, in the order they gave them; the current plan if any.

## Records to read
`plan show` (is the item new or a revision?); `skill list` and `cycle list` for what is attached.

## Records to write
None yet. The result goes to `plan` as proposed items; keep the user's own words where they define scope.

## Commands
Ask short, specific questions only where the answer cannot be inferred. Write the goal, result, `acceptance` lines (each checkable), constraints and unresolved decisions. If the criteria are not yet known, hand over `open_questions` instead of inventing criteria. A title is not a completion criterion: for an item that is to run, ask, and keep the answer in the user's own words. Save a user's answer as the whole sentence, endings included: copy it, do not shorten it into a note or change how it ends.

## Ask the user when
The goal, the completion criteria or a constraint is unclear; the request spans more than one item and the order matters.

## Extension rules first
An extension that brings the role `plan` has its SKILL printed after this text. Work by both: that SKILL is the method, how this is done in its field; this text is the frame, what is read and recorded, the limits, and when the user is asked. The program chose it; do not look for another one. Only when nothing is printed after this text, go on here.

An attached stack may define this procedure for its own stage. Run `ops --root <workspace> skill list`; if an attached skill covers it, read that `SKILL.md` completely first and follow it. The text below is Core's general fallback. An extension can deepen a stage; it cannot change limits, work records, or the need for user approval. Domain-specific intake fields belong to the attached extension.
