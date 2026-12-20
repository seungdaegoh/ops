# Internal procedure: improve-result

Change how the result is made, so that the shortfall `verify-result` found does not come back, and say what changed and what must be checked again.

## Input
A verdict with a named shortfall and its evidence, the plan item, and the limits that remain.

## Records to read
The `verify-result` verdicts; the work record and its checkpoints; `plan show` (the item and its `acceptance`); earlier improvement attempts of the same item.

## Records to write
A checkpoint on the same work (`work checkpoint <work_id> --note "<what changed and which criteria to check again>"`). A new work only when the user chose a retry. The plan item is changed only through `plan upsert` and only by `finalize-work`.

## Commands
1. Find what made the shortfall: the method, the input, a script, a writing skill. Change that, not the finished result by hand; a patched result leaves the fault where it was. `execute-task` then makes the affected part again.
2. Change only what the shortfall names. Do not widen the scope or touch parts that met their criteria.
3. Before every AI call run `ledger gate --module <kind>`; if it refuses, stop and report.
4. `step verify` may print `next.skills` and, for each check, `instructions`: read them completely and make the change their way.
5. Record what changed and which criteria must be checked again, then go on with `execute-task` and `verify-result`, as `next` says. The program counts the rounds.

## Ask the user when
The repair would change scope, criteria or a limit, or repeating it may duplicate an outside effect whose safety is unknown. What has to change belongs to an attached stack or lies outside the approved scope. A request to improve a skill itself is a different one: `improve-extension-skill`.

## Methods of plugins
The program chooses methods: `step begin` hands over the skills of this step's plugins and `next.skills` names the one for this procedure (role `improve`); read it and work by both. That skill is the method, how this is done in its field; this text is the frame. A method can deepen a stage; it cannot change limits, work records, or the need for user approval.
