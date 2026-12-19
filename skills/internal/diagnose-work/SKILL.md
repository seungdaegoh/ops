# Internal procedure: diagnose-work

Explain why a work ended as it did, from records, and say what would change the result. A judgment procedure: see the two-view review in the entry skill.

## Input
A work_id or plan item the user asks about, or a failed or stopped work found by `status`.

## Records to read
`work status <work_id>` (events, checkpoints); the plan item and its revisions; gate decisions in `ledger gate` output and the budget ledger; time messages; attached extensions' evidence.

## Records to write
A diagnosis attached to the item: `plan upsert` with a short note in `open_questions` or the item text, and a `plan view add` entry when the extension view differs from Core's. History is never rewritten. Before something is repaired, keep the cause as a checkpoint of the open work (`work checkpoint <work_id> --note '<json>'`), also when an extension skill found it:
`{"problem": "...", "cause": "...", "confidence": "confirmed|likely|unknown", "where": "means|target|input|outside", "evidence": ["..."], "reproduce": "how to make the problem show", "before": "what was seen"}`

## Commands
Asked only why something failed: `step begin talk --diagnose <work_id>`, find the cause, answer; repair nothing. Asked to solve it: `step begin <step> --task <id> --diagnose <work_id>` and follow `next`. `work status`, `plan show`, `ledger show`, `ledger time`, `skill list`. Then: (1) Core's quiet check of the records, (2) the extension's review if one is attached, (3) merge, keeping both views, (4) save with `plan view add` (see `plan`). Named by `next` inside a running work: change nothing, keep the cause and its evidence as a checkpoint of that work, then go on with `then`.

Make the problem show before you explain it; a cause you could not test is `likely`, and without evidence it is `unknown`.

## Ask the user when
The confidence is `unknown`, or the cause lies `outside` the approved scope: do not go on to a repair. The evidence supports two causes that need different actions, or a fix would change scope or limits.

## Extension rules first
An extension that brings the role `diagnose` has its SKILL printed after this text. Work by both: that SKILL is the method, how this is done in its field; this text is the frame, what is read and recorded, the limits, and when the user is asked. The program chose it; do not look for another one. Only when nothing is printed after this text, go on here.

An attached stack may define this procedure for its own stage. Run `ops --root <workspace> skill list`; if an attached skill covers it, read that `SKILL.md` completely first and follow it. The text below is Core's general fallback. An extension can deepen a stage; it cannot change limits, work records, or the need for user approval. Separate observed facts from likely causes in everything you write.
