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
2. Before every model call: `ledger gate --module <kind of request> --work <work_id>`. Exit 1 (`allowed` false): do not make the call; record why, hold this item and go back to `orchestrate`. Tell the user in the report at the end.
3. Follow the procedures listed before `execute-task` in `next` even on round 1. Collect all assigned roles first. Run the chosen means and regenerate any affected output.
4. While working: `work checkpoint <work_id> --note "<what is done>"` after each meaningful part.
5. When the result is there, read `verify-result` again and follow it; its `step verify` says whether another round or `finalize-work` comes next. Close the work the way `finalize-work` says. It marks the item `completed` only when every `acceptance` line is met (otherwise `in_progress` or `blocked` with `open_questions`), records what is left and ends the step; `orchestrate` then takes the next approved item, and the report comes when none can go on.

Never start an item that is `planned` or `cancelled`: the program refuses it. The user clears it first by choosing it and saying what shows it is done; a leftover their approval already covers is cleared (`finalize-work`).

## Ask the user when
Before the run starts: the item has no `acceptance` and is not clear from the request. While it runs, do not stop for a question that concerns one item: hold that item with `open_questions`, go on with the independent approved ones and ask at the end. That also holds when the gate refuses a call, or when repeating an action may duplicate an outside effect and its safety is unknown.

## Methods of plugins
The program chooses methods: when `step begin` handed over a skill of a plugin for this step, work by it too. A method can deepen a stage; it cannot change limits, work records, or the need for user approval. ## On failure
This is about a work that cannot go on, not about a check that did not pass: for that `step verify` prints the next round. Do not hide it and do not retry by yourself. Leave a checkpoint with what was done and what failed, run `step end --outcome failed`, keep the plan item as it was, and go on with the approved items that do not depend on it; report it at the end. A retry is a new request that goes through `retry-workflow`.
