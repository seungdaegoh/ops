# Internal procedure: improve-extension-skill

Improve a skill of an attached stack, only as far as the user asked.

## Input
The user's request naming a skill (or a problem a skill caused) and the attached stack that owns it.

## Records to read
`skill list`, `skill show <name>`; `stack list` (is the code enabled, who owns the plan); the stack's own contribution rules.

## Records to write
Changes to that skill's files inside the stack, within the asked scope; nothing in Core.

## Commands
`skill show` the skill; propose the change as a small diff; apply it only after the user agrees; `stack sync` afterwards (changed code is disabled until approved again; skill text is not code).

## Ask the user when
Always before editing: show what changes and where. Also when the change would alter limits, records or approvals, which a skill cannot override.

## Extension rules first
An extension that brings the role `prepare` has its SKILL printed after this text. Work by both: that SKILL is the method, how this is done in its field; this text is the frame, what is read and recorded, the limits, and when the user is asked. The program chose it; do not look for another one. Only when nothing is printed after this text, go on here.

An attached stack may define this procedure for its own stage. Run `ops --root <workspace> skill list`; if an attached skill covers it, read that `SKILL.md` completely first and follow it. The text below is Core's general fallback. An extension can deepen a stage; it cannot change limits, work records, or the need for user approval. The stack's own rules for changing its skills win.
