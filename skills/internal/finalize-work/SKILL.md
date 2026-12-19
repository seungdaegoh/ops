# Internal procedure: finalize-work

Close a run honestly: check the outcome against the criteria, make sure the records agree, and list what is left.

## Input
A work that has just finished (or stopped), with its work_id and its plan item.

## Records to read
`work status <work_id>`; the plan item's `acceptance`; report paths; `step check`; the usage collection state in `ledger sync` output.

## Records to write
The plan item's final status (`plan upsert`); the work outcome (`step end --outcome …`, if not yet done); a report if the owning extension requires one, in its own format.

## Commands
Read this procedure again after the work, even if you read it at the start, and take the steps one at a time: do not put them into one command.
1. Take the verdict of `verify-result` for every `acceptance` line; if none was made, compare each line with what exists.
2. Find the leftovers. A leftover is anything the item names (its title, its source text) or the work turned up that was not done or is not covered by the acceptance. Meeting the acceptance does not make the rest done. First save each leftover as its own plan item: id `<item id>-F<n>`, status `planned`, with `open_questions`.
3. Then `plan upsert` the item, `completed` only when every acceptance line is met, with `leftovers`: the ids from step 2, or `[]` when there is none. The program refuses a completed item without it, also when no work record is linked to the item. It also refuses `completed`, here and in `step end`, when the last `step verify` did not pass or a checked file changed since: go back to `verify-result`, never around it.
4. `step end <step> --outcome … --report <path>` if the work is still open (exit 1 means accounting is incomplete: repeat it), then `step check` must show nothing open for this work.
5. Finally write the report, in the user's language, with these four parts in this order, then show it. The report is for the user: it never names a command, a skill or a check you ran (say in plain words that nothing is left open).
   - Criteria: each `acceptance` line and whether it is met.
   - Done: what was done and what was not verified.
   - Not done: every leftover with its plan item id, or "none".
   - Evidence: the work id and the files.
   Never describe a part that was not done as done.

## Leftovers and approval
Recording a leftover needs no approval; running it does. When there are leftovers, the report ends with one question: whether to do each of them (its item id and title) too. Ask it in the user's language. It is a question to the user like any other: the last line, written the way the host asks you to mark a question, with nothing after it, and the conversation is not finished until you have the answer or the user does not answer.
- Yes: ask what shows it is done, save that answer as its `acceptance` (the whole sentence, endings included, copied and not shortened), set it `ready`, and run it as its own work.
- No: set it `cancelled` and do not run it.
- No answer: leave it `planned` and do not run it.

## Ask the user when
An acceptance line cannot be judged from the records, or there are leftovers (ask whether to do them, as above).

## Extension rules first
An extension that brings the role `report` has its SKILL printed after this text. Work by both: that SKILL is the method, how this is done in its field; this text is the frame, what is read and recorded, the limits, and when the user is asked. The program chose it; do not look for another one. Only when nothing is printed after this text, go on here.

An attached stack may define this procedure for its own stage. Run `ops --root <workspace> skill list`; if an attached skill covers it, read that `SKILL.md` completely first and follow it. The text below is Core's general fallback. An extension can deepen a stage; it cannot change limits, work records, or the need for user approval. Keep the owning extension's report format and closure rules.
