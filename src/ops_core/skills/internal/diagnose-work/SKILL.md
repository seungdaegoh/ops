# Internal procedure: diagnose-work

Explain why a work ended as it did, from records, and say what would change the result. A judgment procedure: see the two-view review in the entry skill.

## Input
A work_id or plan item the user asks about, or a failed or stopped work found by `status`.

## Records to read
`work status <work_id>` (events, checkpoints); the plan item and its revisions; gate decisions in `ledger gate` output and the budget ledger; time messages; evidence that plugins recorded.

## Records to write
A diagnosis attached to the item: `plan upsert` with a short note in `open_questions` or the item text, and a `plan view add` entry when a plugin's view differs from Core's. History is never rewritten. Before something is repaired, keep the cause as a checkpoint of the open work (`work checkpoint <work_id> --note '<json>'`), also when a plugin's skill found it:
`{"problem": "...", "cause": "...", "confidence": "confirmed|likely|unknown", "where": "means|target|input|outside", "evidence": ["..."], "reproduce": "how to make the problem show", "before": "what was seen"}`

## Commands
Asked only why something failed: `step begin talk --diagnose <work_id>`, find the cause, answer; repair nothing. Asked to solve it: `step begin <step> --task <id> --diagnose <work_id>` and follow `next`. `work status`, `plan show`, `ledger show`, `ledger time`, `skill list`. Then: (1) Core's quiet check of the records, (2) the handed-over method of a plugin if there is one, (3) merge, keeping both views, (4) save with `plan view add` (see `plan`). Named by `next` inside a running work: change nothing, keep the cause and its evidence as a checkpoint of that work, then go on with `then`.

Make the problem show before you explain it; a cause you could not test is `likely`, and without evidence it is `unknown`.

## Ask the user when
The confidence is `unknown`, or the cause lies `outside` the approved scope: do not go on to a repair. The evidence supports two causes that need different actions, or a fix would change scope or limits.

## Methods of plugins
The program chooses methods: `step begin` hands over the skills of this step's plugins and `next.skills` names the one for this procedure (role `diagnose`); read it and work by both. That skill is the method, how this is done in its field; this text is the frame. A method can deepen a stage; it cannot change limits, work records, or the need for user approval. Separate observed facts from likely causes in everything you write.
