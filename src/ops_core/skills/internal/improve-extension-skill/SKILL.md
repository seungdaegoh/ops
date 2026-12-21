# Internal procedure: improve-extension-skill

Improve a skill of a plugin or an attached stack, only as far as the user asked. This procedure prepares; the change is then made and checked as a work of its own.

## Input
The user's request naming a skill (or a problem a skill caused) and the plugin or stack that owns it.

## Records to read
`skill list`, `skill show <name>`; `plugin list`, `stack list`; the owner's own contribution rules.

## Records to write
A plan item whose `acceptance` is the completion criteria; a copy of the skill in the work folder. The original is changed only at the end, with the user's consent.

## Commands
Something new that Core must run (a check, a step at the start, a method for a procedure) is not a change of skill text: follow `create-extension`.

1. Settle the completion criteria and the test input. When one is missing, ask the user and stop.
2. When the user dictated the exact change, the skill file is the target: show the difference, apply it after they agree, and check it as below without a copy.
3. Otherwise copy the skill into the work folder; the copy is the means. Never use the original of a plugin as the means.
4. Save the plan item with `plan upsert`, then `step begin work --task <id> --means <copy>` and follow `next`. When `next` names `improve-result`, dispatch and collect each assigned improvement role before running the copy, including on round 1. The specialist can choose an unchanged baseline. Without an improvement role, run the unchanged copy first. Verify the result in every round.
5. Passed: show the difference to the original, apply it only after the user agrees; then a plugin is approved again (`plugin inspect`, `plugin add`) and a stack is synced (`stack sync`).
6. Failed after the last round: leave the original as it is and report the copy and the score of each round. `step restore-means work` brings back the copy of the best round.

## Ask the user when
A criterion or a test input is missing, always before editing the original, and when the change would alter limits, records or approvals, which a skill cannot override.

## Methods of plugins
The program chooses methods: `step begin` hands over the skills of this step's plugins and `next.skills` names the one for this procedure (role `prepare`); read it and work by both. That skill is the method, how this is done in its field; this text is the frame. A method can deepen a stage; it cannot change limits, work records, or the need for user approval. The owner's own rules for changing its skills win.
