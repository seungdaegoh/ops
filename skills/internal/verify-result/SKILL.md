# Internal procedure: verify-result

Compare a result, or the combined result of several items, with the completion criteria and record for each criterion whether it is met, not met or not checked, with its evidence.

## Input
The result of `execute-task` (or of `improve-result`), the plan item and its `acceptance` lines, and for a combined result the criteria of the whole request.

## Records to read
`plan show` (the item's `acceptance`); the work record and its checkpoints; the files or outputs the result names; an attached extension's own criteria and evidence when it owns the stage.

## Records to write
A verdict for each criterion, kept in the work's checkpoint (`work checkpoint <work_id> --note "<the criterion, its verdict and the evidence>"`; the verdict is met, not met or not checked). The plan item's status is not changed here; `finalize-work` does that from these verdicts.

## Commands
1. List the criteria exactly as written. A title is not a criterion; if none exists, say so instead of inventing one.
2. For each criterion, look at the result itself, not at the claim that it was done, and name the file, value or record that shows it.
3. Mark a criterion `not checked` when the evidence cannot be reached or judged. Never turn it into `met`.
4. For a shortfall, state what is missing and which part of the result it affects, and whether its cause is clear.
5. When an extension owns the stage, use its criteria and evidence and keep its report format.
6. In a work that solves a problem, first repeat the `reproduce` step of its diagnosis. Then always run `step verify <step> --criteria met|unmet`, also after a shortfall: `met` only when every criterion is met, so a `not checked` one means `unmet`. Say `--cause clear` or `--cause unknown` for a shortfall, and name results outside the output folder with `--artifact <path>`. The program runs the checks of the attached extensions, records the round and prints `next`.
7. Do what `next` names: `procedure` first, then each one in `then`. Exit 0: the result passed; change nothing in it afterwards, a changed file voids the pass. Exit 1: it did not pass; do not call it finished. Exit 3: the rounds are used up; `finalize-work` with the outcome `failed`.
8. `next` is `extension-review`: carry out the review the extension asks for (its message and its skill), write the named `result_files`, and run `step verify` again.

## Ask the user when
A criterion cannot be judged from the records and only the user knows what shows it is met.

## Extension rules first
An attached stack may define this procedure for its own stage. Run `ops --root <workspace> skill list`; if an attached skill covers it, read that `SKILL.md` completely first and follow it. The text below is Core's general fallback. An extension can deepen a stage; it cannot change limits, work records, or the need for user approval. Separate what you saw from what you infer in everything you write.
