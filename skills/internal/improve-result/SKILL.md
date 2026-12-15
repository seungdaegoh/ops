# Internal procedure: improve-result

Repair the part of a result that `verify-result` found short, when the cause is clear, and say what changed and what must be checked again.

## Input
A verdict with a named shortfall and its evidence, the plan item, and the limits that remain.

## Records to read
The `verify-result` verdicts; the work record and its checkpoints; `plan show` (the item and its `acceptance`); earlier improvement attempts of the same item.

## Records to write
A checkpoint on the same work (`work checkpoint <work_id> --note "<what changed and which criteria to check again>"`). A new work only when the user chose a retry. The plan item is changed only through `plan upsert` and only by `finalize-work`.

## Commands
1. Change only what the shortfall names. Do not widen the scope or touch parts that met their criteria.
2. Before every AI call run `ledger gate --module <kind>`; if it refuses, stop and report.
3. When an attached extension owns the work, ask it to make a specialist fix and use its answer; do not fix in its place.
4. Record what changed and which criteria must be checked again, then hand back to `verify-result`.
5. If the same shortfall remains after two attempts, stop repeating it and return to `orchestrate` with the evidence.

## Ask the user when
The repair would change scope, criteria or a limit, or repeating it may duplicate an outside effect whose safety is unknown. Changing a skill's own text is a different request: `improve-extension-skill`.

## Extension rules first
An attached stack may define this procedure for its own stage. Run `ops --root <workspace> skill list`; if an attached skill covers it, read that `SKILL.md` completely first and follow it. The text below is Core's general fallback. An extension can deepen a stage; it cannot change limits, work records, or the need for user approval.
