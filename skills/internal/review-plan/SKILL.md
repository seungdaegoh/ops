# Internal procedure: review-plan

Check a plan and return concrete changes. A judgment procedure.

## Input
The plan (or items) to review and the reason: new constraints, a result, a doubt.

## Records to read
`plan show`, item revisions, `depends_on`, linked work, constraints from the request and from attached stacks.

## Records to write
A new revision of each changed item (`plan upsert`; prior revisions stay); `plan view add` entries for each view that differs; nothing else.

## Commands
Review goal, `acceptance`, order, dependencies, risks, required evidence. Core's quiet check first, then the extension's review if attached, then merge: keep what both agree on; where they differ, keep both in `plan view add` and let the user decide. If the extension owns the plan file, `plan upsert` is refused: write only the views.

## Ask the user when
Two views differ in a way that changes scope, order or cost; an item needs `acceptance` that cannot be inferred.

## Extension rules first
An extension that brings the role `plan` has its SKILL printed after this text. Work by both: that SKILL is the method, how this is done in its field; this text is the frame, what is read and recorded, the limits, and when the user is asked. The program chose it; do not look for another one. Only when nothing is printed after this text, go on here.

An attached stack may define this procedure for its own stage. Run `ops --root <workspace> skill list`; if an attached skill covers it, read that `SKILL.md` completely first and follow it. The text below is Core's general fallback. An extension can deepen a stage; it cannot change limits, work records, or the need for user approval.
