# Internal procedure: verify-result

Compare a result, or the combined result of several items, with the completion criteria and record for each criterion whether it is met, not met or not checked, with its evidence.

## Input
The result of `execute-task` (or of `improve-result`), the plan item and its `acceptance` lines, and for a combined result the criteria of the whole request.

## Records to read
`plan show` (the item's `acceptance`); the work record and its checkpoints; the files or outputs the result names; the criteria and evidence of a plugin's method when one was handed over.

## Records to write
A verdict for each criterion, kept in the work's checkpoint (`work checkpoint <work_id> --note "<the criterion, its verdict and the evidence>"`; the verdict is met, not met or not checked). The plan item's status is not changed here; `finalize-work` does that from these verdicts.

## Commands
1. List the criteria exactly as written. A title is not a criterion; if none exists, say so instead of inventing one.
2. For each criterion, look at the result itself, not at the claim that it was done, and name the file, value or record that shows it.
3. Mark a criterion `not checked` when the evidence cannot be reached or judged. Never turn it into `met`.
4. For a shortfall, state what is missing and which part of the result it affects, and whether its cause is clear. It is `clear` only when you can name the instruction, or the missing decision, that caused it and the evidence that shows this (the wrong part of the result and the rule or input it came from). Otherwise it is `unknown`. Fix instructions of a check say how to repair; they are not evidence of the cause.
5. When a plugin's skill was handed over for this check, use its criteria and evidence and keep its report format.
6. In a work that solves a problem, first repeat the `reproduce` step of its diagnosis. Then always run `step verify <step> --criteria met|unmet`, also after a shortfall: `met` only when every criterion is met, so a `not checked` one means `unmet`. With `unmet`, `--cause clear` or `--cause unknown` is required (step 4); without it the command is refused and no round is counted. With `met`, leave `--cause` out: when a check of a plugin still fails, its cause is not known yet and `next` starts with `diagnose-work`. Name results outside the output folder with `--artifact <path>`. The program runs the checks of the plugins of this step, records the round and prints `next`.
7. Do what `next` names: `procedure` first, then each one in `then`. Exit 0: the result passed; change nothing in it afterwards, a changed file voids the pass. Exit 1: it did not pass; do not call it finished. Exit 3: the rounds are used up; `finalize-work` with the outcome `failed`.
8. `next` is `extension-review`: carry out the review the plugin asks for (its message and its skill), write the named `result_files`, and run `step verify` again.

## Ask the user when
A criterion cannot be judged from the records and only the user knows what shows it is met.

## Methods of plugins
The program chooses methods: when `step begin` handed over a skill of a plugin for this step, work by it too. A method can deepen a stage; it cannot change limits, work records, or the need for user approval. Separate what you saw from what you infer in everything you write.
