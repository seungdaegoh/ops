# Internal procedure: solve-problem

Remove the cause of a known problem with one bounded attempt, and keep every earlier attempt. A judgment procedure.

## Input
The diagnosis kept by `diagnose-work` (cause, where it lies, how to make the problem show), and the earlier attempts.

## Records to read
Earlier attempts (plan item revisions, checkpoints, reports); new evidence since the last attempt; `ledger gate` evidence for budget.

## Records to write
The new attempt linked to the problem: a plan item (or a new revision) with `acceptance` for this attempt, then the work record of the attempt (`step begin … --task`). The earlier attempts stay.

## Commands
1. The work was begun with `step begin <step> --task <id> --diagnose <work_id>`; its acceptance says that the problem no longer shows.
2. Change the place of the cause: the method, the script, the writing skill, the input. Do not patch the finished result by hand; that hides the problem and leaves its cause. A skill is changed in a copy until the user agrees. A `likely` cause: change one thing only, so that the attempt also tests the cause.
3. Record what changed and why as a checkpoint, then go on with `execute-task`: it makes the result again. This procedure never says that the problem is solved.
4. `verify-result` repeats the recorded `reproduce` step. The problem shows again: `step verify` with `--criteria unmet --cause unknown`. It could not be repeated: also `--criteria unmet --cause unknown`. The program counts the rounds.

## Ask the user when
The attempt costs more than the remaining budget allows, changes a constraint, or two attempts are equally plausible and differ in effect.

## Methods of plugins
The program chooses methods: `step begin` hands over the skills of this step's plugins and `next.skills` names the one for this procedure (role `solve`); read it and work by both. That skill is the method, how this is done in its field; this text is the frame. A method can deepen a stage; it cannot change limits, work records, or the need for user approval. Apply the plugin's retry limits; never repeat an attempt that failed in the same way without new evidence.
