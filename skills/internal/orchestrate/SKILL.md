# Internal procedure: orchestrate

Choose the next action of a run request: which item to take, whether to continue, improve, re-plan, diagnose or stop, and how to combine the results of several items. It decides; it does not do the work itself.

## Input
An approved run request: a whole plan, one item the user named, or a retry handed over by `retry-workflow`, and the step the cycle declares for the work (`cycle list`; in Core's own cycle it is `work`).

## Records to read
`plan show` (items, `acceptance`, `depends_on`, status); `work list` for open work and its newest checkpoint; the verdicts of `verify-result`; `time check` and `ledger gate` evidence for the limits in force.

## Records to write
Nothing of its own. It names the next item and the next procedure; that procedure writes its own records. An item that cannot start gets `blocked` with `open_questions` through `plan upsert` (or through the owning stack's rules), so the reason survives.

## Commands
1. Pick the next item: `ready`, with every `depends_on` item `completed`. When one item is blocked, hold only the items that depend on it and go on with the independent ones. A cycle or a missing dependency is recorded on the items concerned, and the criteria of the whole request are checked again at the end.
2. Check what the user approved: scope, limits, time. Never go beyond them, and never ask the user to change a limit.
3. Hand the item to `execute-task`, then its result to `verify-result`. When several items ran, combine their results and have `verify-result` check the combined result against the criteria of the request.
4. Choose from the verdict. All criteria met: `finalize-work`. A shortfall with a clear cause: `improve-result`, then `verify-result` again. Cause unclear or no progress: `diagnose-work`. A prerequisite or criterion changed: `review-plan`. A limit reached, an approval missing or nothing left that can proceed: stop and `finalize-work`.
5. Do not repeat an improvement that brought no change; two such attempts in a row are a reason to stop and report.
6. Every work that was opened is closed by `finalize-work`; the request as a whole is reported by `talk`.

## Ask the user when
Two next actions differ in cost or outside effect and the records do not decide; a criterion is missing and the item is to run; an action would repeat an outside effect whose safety is unknown.

## Extension rules first
An attached stack may define this procedure for its own stage. Run `ops --root <workspace> skill list`; if an attached skill covers it, read that `SKILL.md` completely first and follow it. The text below is Core's general fallback. An extension can deepen a stage; it cannot change limits, work records, or the need for user approval.
