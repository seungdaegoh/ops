# Internal procedure: finalize-work

Close a run honestly: check the outcome against the criteria, make sure the records agree, and list what is left.

## Input
A work that has just finished (or stopped), with its work_id and its plan item.

## Records to read
`work status <work_id>`; the plan item's `acceptance`; report paths; `step check`; the usage collection state in `ledger sync` output.

## Records to write
The plan item's final status (`plan upsert`); the work outcome (`step end --outcome …`, if not yet done); a report if a plugin's method requires one, in its own format.

## Commands
Read this procedure again after the work, even if you read it at the start, and take the steps one at a time: do not put them into one command.
1. Take the verdict of `verify-result` for every `acceptance` line; if none was made, compare each line with what exists.
2. Find the leftovers. A leftover is anything the item names (its title, its source text) or the work turned up that was not done or is not covered by the acceptance. Meeting the acceptance does not make the rest done. First save each leftover as its own plan item: id `<item id>-F<n>`. One that the user's approval already covers (see below) is `ready`, with its `acceptance`; any other is `planned`, with `open_questions`.
3. Then `plan upsert` the item, `completed` only when every acceptance line is met, with `leftovers`: the ids from step 2, or `[]` when there is none. The program refuses a completed item without it, also when no work record is linked to the item. It also refuses `completed`, here and in `step end`, when the last `step verify` did not pass or a checked file changed since: go back to `verify-result`, never around it.
4. `step end <step> --outcome … --report <path>` if the work is still open (exit 1 means accounting is incomplete: repeat it), then `step check` must show nothing open for this work.
5. When `orchestrate` has another item that may run, go back to it now; the report comes at the end of the whole request and covers every item. Finally write the report, in the user's language, with these four parts in this order, then show it. The report is for the user: it never names a command, a skill or a check you ran (say in plain words that nothing is left open).
   - Criteria: each `acceptance` line and whether it is met.
   - Done: what was done and what was not verified.
   - Not done: every leftover with its plan item id, or "none".
   - Evidence: the work id and the files.
   Never describe a part that was not done as done.

## Leftovers and approval
Recording a leftover needs no approval; running it does, and an approval the user already gave is enough: do not ask for it again.

**Covered by the approval: go on without asking.** A leftover is covered when all of these hold: it belongs to the request or the plan the user approved, including what that plan said to go on with; the source, the plan or the user's own words say what shows it is done; it needs no decision of the user; and it needs nothing they did not allow (delete, publish, push, send, a higher limit). Return to `orchestrate`, which runs it as its own work while the limits in force leave room. A finished item is not the end of the request: do not write a final answer or a question between two items.

**Not covered: record it and go on with the rest.** Work that was only discovered on the way and is not part of the request is not covered, however useful. Do not run it, and do not stop for it.

When nothing covered can go on any more (all done, all that is left waits, or a limit is reached), report once for the whole request. If leftovers are not covered, that report ends with one question: whether to do each of them (its item id and title) too. Ask it in the user's language. It is a question to the user like any other: the last line, written the way the host asks you to mark a question, with nothing after it, and the conversation is not finished until you have the answer or the user does not answer.
- Yes: ask what shows it is done, save that answer as its `acceptance` (the whole sentence, endings included, copied and not shortened), set it `ready`, and run it as its own work.
- No: set it `cancelled` and do not run it.
- No answer: leave it `planned` and do not run it.

## Ask the user when
An acceptance line cannot be judged from the records, or, at the end of the whole request, there are leftovers the approval does not cover (ask whether to do them, as above).

## Methods of plugins
The program chooses methods: `step begin` hands over the skills of this step's plugins and `next.skills` names the one for this procedure (role `report`); read it and work by both. That skill is the method, how this is done in its field; this text is the frame. A method can deepen a stage; it cannot change limits, work records, or the need for user approval. Keep the owning plugin's report format and closure rules.
