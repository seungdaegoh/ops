# Internal procedure: execute-task

Carry one plan item through its autonomous step: choose it, apply the time rule, check the budget gate, do the work, record it.

## Input
A plan item the user chose (or the next `ready` item whose `depends_on` are `completed`), and the step that the cycle declares for running it (`cycle list`; in Core's own cycle it is `work`).

## Records to read
`plan show` (item, `acceptance`, `depends_on`); `work list` for an open work of the same item; its newest `work checkpoint`; `cycle list` for the step's kind.

## Records to write
One work record linked to the item (`step begin` starts or reuses it, `step end` finishes and accounts it); checkpoints while working; the item's status through `plan upsert` (or through the owning stack's rules); a report path named in `step end --report`.

## Commands
Close an open attended step (`step end talk`) before you start an autonomous step. A time the user names for the run (tonight, overnight) is not a new question: their request is the permission, and Core has no scheduler, so run the step now unless your host can schedule it.

1. `step begin <step> --task <item id>` prints `work_id`, `target` (the folder for the output of this work: write the files you produce there), the `round` and `next`. Exit 3: the time limit is reached; save, tell the user when it reopens (the message says), and stop. Exit 4: ask the user to continue or stop; on continue run `time ack` and `step begin` again.
2. Before every model call: `ledger gate --module <kind of request>`. Exit 1 (`allowed` false): do not make the call; record why, tell the user, stop this item.
3. In a later round (`improve-result` came before) make again what the change affects, with the changed method.
4. While working: `work checkpoint <work_id> --note "<what is done>"` after each meaningful part.
5. When the result is there, read `verify-result` again and follow it; its `step verify` says whether another round or `finalize-work` comes next. Close the work the way `finalize-work` says. It marks the item `completed` only when every `acceptance` line is met (otherwise `in_progress` or `blocked` with `open_questions`), records what is left, ends the step and writes the report.

Never start an item that is `planned` or `cancelled`: the program refuses it. The user clears it first by choosing it and saying what shows it is done.

## Ask the user when
The item has no `acceptance` and is not clear from the request; a call is refused by the gate and a smaller step could still help; repeating an action may duplicate an outside effect and its safety is unknown.

## Extension rules first
An attached stack may define this procedure for its own stage. Run `ops --root <workspace> skill list`; if an attached skill covers it, read that `SKILL.md` completely first and follow it. The text below is Core's general fallback. An extension can deepen a stage; it cannot change limits, work records, or the need for user approval.

## On failure
This is about a work that cannot go on, not about a check that did not pass: for that `step verify` prints the next round. Do not hide it and do not retry by yourself. Leave a checkpoint with what was done and what failed, run `step end --outcome failed`, keep the plan item as it was, and report. A retry is a new request that goes through `retry-workflow`.
