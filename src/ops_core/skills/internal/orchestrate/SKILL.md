# Internal procedure: orchestrate

Choose the next item of a run request, whether to go on, re-plan or stop, and how to combine the results of several items. The order inside one item is not chosen here: the program prints it. It decides; it does not do the work itself.

## Input
An approved run request: a whole plan, one item the user named, or a retry handed over by `retry-workflow`, and the step the cycle declares for the work (`cycle list`; in Core's own cycle it is `work`).

## Records to read
`plan show` (items, `acceptance`, `depends_on`, status); `work list` for open work and its newest checkpoint; the verdicts of `verify-result`; `time check` and `ledger gate` evidence for the limits in force.

## Records to write
Nothing of its own. It names the next item and the next procedure; that procedure writes its own records. An item that cannot start gets `blocked` with `open_questions` through `plan upsert` (or through the owning stack's rules), so the reason survives.

## Commands
1. Pick the next item: `ready`, with every `depends_on` item `completed`. When one item is blocked, hold only the items that depend on it and go on with the independent ones. A cycle or a missing dependency is recorded on the items concerned, and the criteria of the whole request are checked again at the end.
2. Check what the user approved: scope, limits, time. Never go beyond them, and never ask the user to change a limit. The scope is what they asked to run: a whole plan covers all its `ready` items and what it said to go on with; one named item covers that item and the leftovers its own title or source text names.
3. Begin the item and follow `next`. If it starts with `improve-result`, collect the assigned methods before `execute-task` even on the first attempt. Inside the item `step begin` and `step verify` print the round and `next`: carry out `procedure`, then each one in `then`, and nothing else in between. When several items ran, combine their results and have `verify-result` check the combined result against the criteria of the request.
4. When `next` is `finalize-work`, close the item and take the next one without asking: within the approved scope and the limits in force, the remaining work goes on until nothing can proceed. Before each item run `ledger gate --module <kind> --work <work_id>` (the open autonomous work, if there is one); when it refuses, start no further item. An item whose work failed or that needs a decision is held, and the independent ones go on. A prerequisite or criterion changed: `review-plan`. A limit reached, an approval missing or nothing left that can proceed: stop and `finalize-work`.
5. The program counts the rounds and ends the work after `max_rounds` failed ones (`step begin` prints the number; 3 unless the user set it in `ops.json`). The setting is the user's: never change it yourself. Do not start another work for the same item to get more rounds; a retry is the user's choice.
6. Every work that was opened is closed by `finalize-work`; the request as a whole is reported by `talk`.

## Ask the user when
Two next actions differ in cost or outside effect and the records do not decide; a criterion is missing and the item is to run; an action would repeat an outside effect whose safety is unknown.

## Methods of plugins
The program chooses methods: when `step begin` handed over a skill of a plugin for this step, work by it too. A method can deepen a stage; it cannot change limits, work records, or the need for user approval.
