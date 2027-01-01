# ops

A small, dependency-free core for tracking AI-assisted work: **work records**, a **weekly usage ledger**, and a
**budget gate** that decides whether new work may start. Everything specific to a team or tool is a plug-in.

> Status: `0.1.0.dev8`. The plug-in API is provisional until the first release.

## Ideas

- **Work record** — start / pause / resume / finish for one unit of work; append-only events, safe to repeat.
- **Usage ledger** — tokens and AI hours per budget week. Recording is idempotent by event id, so the same run reported
  twice (two collectors, two devices) is counted once.
- **Budget gate** — weekly and daily limits for CWT (cost-weighted tokens) and AI hours. Every decision is appended to a decision log with the
  settings that were in force, so you can later explain why work was allowed or blocked.
- **Plug-ins** — usage collectors, status sections, hooks and commands attach through a registry. The core never imports
  a plug-in. A collector that fails is reported and never blocks work; a failure is not treated as zero usage.
  A **plan check** (`registry.add_plan_check`) is the one plug-in point that decides: it runs before `plan upsert` saves an
  item and refuses the save by raising `ValueError`. It can add a rule, never lift one of Core's. A check that crashes also
  refuses, because a gate that fails open is no gate; detach the stack to remove a broken one.

## How work is coordinated

`talk` is the user's entry point. `plan` breaks the goal into tasks, and `orchestrate`
selects the next approved item. `execute-task` makes an output result and
`verify-result` checks it against the task's criteria. Inside an item the program
keeps the order: `step verify` records each round and prints what comes next
(improve how the result is made, make it again, check it again), at most `max_rounds`
rounds (default 3). The finished item returns to `orchestrate`, which goes on with the next one without asking,
as long as it lies in the scope the user approved and the limits in force (time, tokens) leave room. Work outside
that scope is recorded and asked about once, at the end.
Once the required results are ready, `verify-result` checks the combined
result against the request. If the overall goal is unmet and work remains
within scope, the flow returns to `plan`. Otherwise `talk` reports the result
or explains the blocker. The output result is an artifact, not a separate skill.

![Ops Core task orchestration](docs/diagrams/ops-core-workflow.png)

[Editable vector diagram](docs/diagrams/ops-core-workflow.svg)

## Clone, set up, and try

```sh
mkdir my_project
cd my_project/
git clone https://github.com/seungdaegoh/ops.git ops
ls ops/                       # skills/ and the state folders are already present
./ops/setup                 # from my_project/; creates workspace files here
ops/ops --root . checkup
# Or use the checkout-relative form:
cd ops/
./setup                     # state stays here; workspace files go in ../
./ops --root . checkup  # settings, state folder, and plug-ins for my_project/
```

Nothing is installed with pip. `ops` in the commands of this document stands for `python <checkout>/run.py`,
which puts the checkout's own `src` folder on the import path itself, so it works from any current folder. The
checkout also holds two launchers, `ops` (sh) and `ops.cmd` (Windows). Call the launcher by its path
(`ops/ops --root . status` from the workspace, `./ops --root . status` from inside the checkout), or put the
checkout folder on your PATH to type just `ops --root . status`. If `ops/ops` says `Permission denied`, the
launcher lacks its execute bit: run `chmod +x ops/ops` once (or call it as `sh ops/ops ...`). The Python
package is `ops_core` (`from ops_core.cli import main`).

`--root .` means the workspace from either folder. The checkout folder is never a workspace root itself, so when
`--root` is omitted or resolves to the checkout, `run.py` uses its parent folder instead; `--root ..` from inside
the checkout and an absolute path give the same result.

The clone already includes the `skills/` tree and `plan/`, `autonomy/`, `work/`,
`user-time/`, and `solving/`. `./setup` also creates `attached.json`, the list of
attached libraries. It stays local: Git ignores it, so what you attach is not
committed by accident.
`./setup` uses the checkout as the Core state directory and its parent as the
workspace root, regardless of the checkout's folder name. It creates
`../ops.json`, `../todo.md`, and both agent pointers. Runtime records are
written beside the Core source; `.gitignore` excludes those generated records.
`./setup` is safe to repeat and preserves tracked source files. It supports
`--state-dir` and `--view` when paths are already in use. Setup asks nothing: it
prints the limits in force. Core declares one cycle itself, `core` (step `talk` attended, step `work` autonomous), so person time is counted even with nothing added; `talk` and `work` are reserved step names. By default a person's attended time is limited to
1h 30m a day and 7h a week (`user_time`), and CWT (cost-weighted tokens) to 100M a week. Daily
tokens and AI hours have no limit.
Change them in the generated `ops.json` if you need to.

Updating a checkout from before `attached.json` became local, with a library
already attached (Git refuses to pull over the changed file):

```sh
cd ops/
cp attached.json ../attached.backup.json
git checkout -- attached.json
git pull
mv ../attached.backup.json attached.json
```

## Settings

Layers, later wins, merged key by key (lists are replaced, `null` = unset):

1. built-in defaults
2. legacy `release_ops.json` and `config.json` inputs
3. `ops.json` in the project root
4. layers injected by a host program; `--config` / `$OPS_CONFIG` wins last

State lives in `$OPS_STATE_DIR`, the `state_dir` setting, or `<root>/ops/`.

The `project` block names the project that the workspace belongs to. Every key may be left out; `setup` writes the folder name
of the workspace as the first `name`.

| Key | Meaning | Default |
|---|---|---|
| `plan.file` | The plan file, relative to the workspace root or absolute; it may be outside the workspace, for example one list shared by several workspaces. It wins over the file a plug-in declares. Core never overwrites a file there that it did not write. | the generated plan view in the workspace root |
| `project.code` | Short code shown in each plan heading (`T01 [RU] title`) | none (no code is shown) |
| `project.name` | Project name; it names the output folder when there is no `target` | name of the workspace folder |
| `project.target` | Folder for the output of the work (relative to the workspace root, or absolute) | `<root>/<project name>/`, next to the state folder |

A plan item may carry its own `project` (a code) and `target`; they win over these settings.

## Steps, status and the agent's skills

The agent skill `talk` calls Core through a few thin commands; you rarely type them yourself.

```sh
ops --root . step begin talk            # time rule of the step's kind + a work record (reused if open)
ops --root . step verify work --criteria met   # check the result: records the round, prints the next step
ops --root . step end talk              # finish and account the work, stop the time (autonomous: seal)
ops --root . status                     # read-only view: budget, time, work, plan, stacks, plugins
ops --root . step check                 # time sessions and works still open; exit 1 if any
ops --root . plan next                  # which items can run now, and why the others are held
ops --root . plan view add --item T-1 --source <name> --skill <skill> --summary "..."   # a second reviewer's view, any plan owner
```

Core procedures are read directly from `skills/internal/<name>/SKILL.md` in the workspace state folder.

`step begin` exits 3 at a reached time limit and 4 near it (ask the person, `time ack`, begin again) and starts no work in
both cases. An autonomous step is also refused (exit 1) for a plan item that is `planned` or `cancelled` (the user clears it
first by choosing it and saying what shows it is done), `blocked`, or waiting for an item in its `depends_on`; a dependency
cycle or a missing id is named. Completing an item requires two things in `plan upsert`, whether or not a work record is
linked to it: `verification`, one row per acceptance line (`{"criterion": ..., "verdict": "met", "evidence": ...}`), and
`leftovers`, the ids of the plan items holding what was not done, or `[]`. An item completed without a work record is saved
with its evidence, but no time is accounted for it (`plan upsert` says so); start it with `step begin <step> --task <id>`. `step end` closes the time even if the accounting fails (exit 1); running it again
repeats only the accounting. `checkup` and `ledger sync` also list anything left open.

### Rounds and the pass record

In ordinary work, an applicable `skills.improve` mapping makes round 1 start with
`improve-result` → `execute-task` → `verify-result`. The specialist chooses option 1 or 2 and may
recommend measuring the original means unchanged. Without an improvement method the first round
starts at `execute-task`. A verification handler alone does not change that order. A solve request starts with diagnosis.

Collect each assigned improvement role before execution. Core refuses `step verify` until it has
those results for the round. The host is responsible for the order of actions outside the CLI and
for isolating the two views in option 2.

`step begin` of an autonomous step prints `round` and `next`, the procedure that comes first. After each attempt
`step verify <step> --criteria met|unmet [--cause clear|unknown] [--artifact <path>]` takes the agent's own verdict on the
criteria, runs the checks of the plugins (also when the criteria are unmet, so every round has its score), and
records one verdict with the hashes of the result files (default: every file in the output folder).
`--cause` is required with `unmet`: without it the command stops before any check and no round is counted. `clear` means that
the instruction or missing decision behind the shortfall is named with evidence. With `met` it is left out; when a plugin's
check then fails, the cause counts as unknown. Fix instructions of a plugin never stand for a known cause.

| Exit | Meaning | `next` |
|---|---|---|
| 0 | both checks passed | `finalize-work`, outcome `completed` |
| 1 | not passed | `improve-result` → `execute-task` → `verify-result`; `diagnose-work` first when the cause is unknown; `extension-review` when a plugin needs the agent's review (this costs no round); after the last failed round (`max_rounds`, default 3) `finalize-work`, outcome `failed` |
| 2 | usage error, nothing recorded | |
| 3 | the rounds are already used up, or the token or AI-hour budget is used up | `finalize-work`, outcome `failed` |

A work of an autonomous step is closed as `completed` only after a pass: `step end`, `work finish` and a plan item saved as
`completed` are refused (exit 1) when there is none, when a checked file changed since, or when the plugins changed. `failed`
and `abandoned` need no pass. `work exec` leaves such a work open until it is checked. Without a plugin the pass is the
agent's own verdict: Core keeps the order and the record, it cannot tell whether that verdict is right.

A step that improves how a result is made can declare those files with `step begin ... --means <path>` (repeatable). Core
copies and hashes them in every round, says when they did not change since the last failed round, and
`step restore-means <step>` puts back the copies of the best-scored round. A check that does not finish within
`check_timeout_seconds` (default 600) is recorded as a fail. The same limit holds for a plugin's other code and its hooks; a hook
past it is recorded as `timeout` and reported as a warning, and the command goes on.

#### A problem to explain or to solve

`step begin talk --diagnose <work_id>` asks only why a work failed: `next` is `diagnose-work`, then the answer. No round, nothing
is changed. `step begin <step> --task <id> --diagnose [<work_id>]` solves it: `next` is `diagnose-work` → `solve-problem` →
`execute-task` → `verify-result`, and later rounds repair with `solve-problem` too. Use the step of the work that failed.

#### Plugins: what Core runs itself

A plugin declares its methods in `plugin.json`. Code is optional. Here is a plugin with handlers:

```json
{"name": "quality", "version": "0.1.0", "api_version": 1,
 "module": {"name": "ext_quality", "path": "src"}, "code": ["src"],
 "skills": {"improve": "skills/improve-report"},
 "steps": ["*"], "points": ["begin", "verify", "improve"], "plan_source": "work-items.md"}
```

```sh
ops --root . plugin inspect ./quality                    # read-only: what it declares, its files and the digest
ops --root . plugin add ./quality --approve <sha256>     # only after the user reviewed it; --approve-plan for plan_source
ops --root . plugin add ./quality --approve <sha256> --follow-updates   # also approve what its remote Git branch publishes later
ops --root . plugin list
ops --root . plugin remove quality                       # gives back a plan file it was given
```

The user does not type these commands. Asked to create or extend an extension, the agent writes the plugin, runs them itself
and asks only for the approval: a "yes" in the conversation is enough, nobody copies a digest.

**Updates.** With `--follow-updates` a plugin that is a Git checkout stays active after `git pull`. The new version is accepted only when
its files are exactly those of a commit that is on the approved remote branch and comes after the version accepted last, and it takes
part in no further step, point or role. A file edited in the folder, a commit that was not pushed, another branch or repository, or an
older version still makes the plugin broken until the user approves it. Whoever may push to that branch decides what code runs here, so
use it only for a repository you trust. `--no-follow-updates` ends it. Ops fetches nothing itself; `plugins.json` keeps the last 20 updates.

`steps` names the steps it applies to (`["*"]` is every step, `talk` included). Its module registers one handler for each
point it declares with `registry.add_stage_handler(point, handler)`:

| Point | Handler | Returns |
|---|---|---|
| `role` | `role(ctx, request)` | nonempty JSON object for the Extension AI, only on explicit `step role --use-code` |
| `begin` | `begin(ctx, request)` | None or `{"message", "instructions"}`; an error means the step does not start |
| `verify` | `verify(ctx, request)` | `{"status": "pass" \| "fail" \| "need_agent", "score": 72, "message", "instructions", "result_file"}`; only the status is required, an error is a fail |
| `improve` | `improve(ctx, request, verdict)` | text: what to change in the means, after its own fail |

### Role workflow

To trace a role, pass `--trace-file <path>` to `step role` for each existing UTF-8 workspace file
to compare (up to 1 MiB each). The work record stores the original text and a diff, so only include files
suitable for that record. On final collection, repeat `--applied-instruction` with a JSON object
containing `actor`, `instruction`, `action` and `evidence` for each participant. These optional
statements can be checked against the recorded SKILL hashes and file changes. They are self-reported.

A skill-only plugin needs no Python module. Omit `module`, `code`, `points` and `plan_source`. Inspection, approval and file digest checks still apply.

```json
{"name":"reports","api_version":1,"steps":["work"],"skills":{"diagnose":"skills/diagnose"}}
```

The Extension AI reads the role SKILL and selects 1 for specialist work alone or 2 for two independent views.
Record the reason before execution. For a running work, use the following commands with actual IDs and evidence.

```sh
ops --root . step role WORK_ID diagnose-work --input snapshot-v1 --option 2 --reason "Conflicting source records"
ops --root . step collect WORK_ID DISPATCH_ID --core "Core finding and evidence" --extension "Specialist finding and evidence" --comparison "Differences and conclusion"
```

Use only `--extension` for option 1. With no matching role omit the option and reason and collect only `--core`.
When multiple approved methods apply, dispatch each separately with `--plugin NAME`. Use stable input references, since
work checkpoints retain inputs, reasons and results. The host runs each returned job. For option 2 use separate contexts,
input copies and output paths, never exposing Core output to the specialist. If isolation is unavailable, stop before dispatch.
The CLI checks required submissions and blocks verification and completion while a dispatch is pending. It cannot inspect
AI context isolation or verify the truth of evidence.

A role method is required where the work really goes through its procedure, and only for that round:

| Needed before | Role of |
|---|---|
| the next `step verify` | `diagnose-work`, `solve-problem`, `improve-result` named by `next`; `retry-workflow` for a retried work; `improve-extension-skill` for a work with `--means` |
| completion (`step end`, `work finish`, a completed plan item) | `finalize-work`, after the pass |
| `step end` of a `--diagnose` conversation | `diagnose-work` |
| `plan upsert` that makes an item or changes its title, criteria or dependencies | `plan` (in the work that is still open) |

A plugin that is only installed requires nothing else, and without a plugin nothing changes.

Each job gets its own `output_dir` under `.ops-roles/`, and the digest of an input file is fixed at dispatch: a changed input
is refused at collection. `work status WORK_ID` shows a pending role. `step collect --partial` keeps the one side of option 2
that returned, `step cancel WORK_ID DISPATCH_ID --reason ...` gives a role up (it does not count as done), and plugin code
that was already started runs again only with `--repeat-code`.

For optional calculations, declare a module and include `role` in `points`. Register a bounded, repeat-safe function:

```python
def register(registry):
    registry.add_stage_handler("role", calculate)

def calculate(ctx, request):
    return {"input_length": len(request["input"])}
```

Only add `--use-code` to the dispatch when the SKILL needs it. The handler receives `point`, `work_id`, `step`, `procedure`,
`role`, `input` and `dispatch_id`. Its result goes only to the extension job. A timeout stops waiting, so avoid irreversible
side effects. A handler error is recorded and stops dispatch. The separate `verify` handler still decides quality.

`skills` maps a role to a skill folder. `step begin` prints the text of each of them and notes their digests in the work
record; `next.skills` names the one for the current procedure.

| Role | Procedure |
|---|---|
| `plan` | `request-intake`, `plan`, `review-plan` |
| `retry` | `retry-workflow` |
| `prepare` | `improve-extension-skill` |
| `diagnose` | `diagnose-work` |
| `solve` | `solve-problem`; without it `improve` is used |
| `improve` | `improve-result` |
| `report` | `finalize-work` |
| `verify` | the review a check asks for with `need_agent` |

Each role except `improve` and `verify` belongs to one plugin at a time for a step (`plugin add` refuses a second one). Any
change in an approved file makes the plugin **broken**: nothing of it runs, and the steps it applies to cannot be completed
until the user approves it again or removes it, unless it is an update they approved in advance (`--follow-updates`). Closing such a work as failed or abandoned stays possible. A conversation
(`talk`) needs a pass only when a plugin checks that step and the conversation made a file. Core cannot force an agent that
never calls Core.

An open or paused work is continued under its own id. To try a finished work again, after the user chose it:
`step begin <step> --retry-of <work_id> --reason "..."` starts a new work linked to it, with its attempt number.

A step declared both `attended` and `autonomous` (settings `user_time` against a cycle) is not started until one is removed.

The generated plan view (the file named by `plan.view`) gives every item a heading `## <status mark> T01 [CODE] title (id)` and a table of
contents above them. The number `T01`, `T02`, ... is given once, when the item is created, and counts per project; the item's own
id stays at the end of the heading. `step begin` for an autonomous step (or for named plan items) creates the output folder of
the work, prints it as `target` (with `target_created`), notes it on a new work, and `status` shows it under `project`. Core only
creates and names the folder; it never reads, checks or limits what the work writes there, and the `talk` skill tells the agent to
put the results of the work in it.

A new plan item must carry the id your source list writes for it: when a list line starts with an identifier and the item's
title starts that line, `plan upsert` refuses a changed copy of the identifier.

## What Core cannot see

Core counts what passes through its commands. It does not watch the agent, so these go uncounted and no warning is raised:

- **A model call without `ledger gate`** — no decision is logged and no tokens are charged (usage collected by `ledger sync`
  from a usage source is still added).
- **Work done without `step begin`** — no person time, AI time or work record.
- **A plan item completed without any work record** — there is no round to check; only its `verification` rows are required.
- **A work that was cut off** — until `work recover --apply`, `step check` lists it; after that it is closed as
  `interrupted` and its AI time is not added to the ledger.
- **An attended step that was never ended** — `step check` lists it, but the next start closes it with 0 minutes, so only
  the call minutes remain. With a conversation log it counts up to the last turn instead (below).

The AI time of a work is the time from its start to its end without pauses. With a conversation log, stretches of 30 minutes
or more with no record at all (the app was closed) are left out too, unless a finished background task ended them.

A clock that is in a week before the ledger's week is refused (exit 2) and nothing is written.

## Person time from conversation logs

A new `ops.json` from `setup` lists `ops_core.extensions.conversation_logs` in `"extensions"`; an existing `ops.json` is not
changed, and removing the name from the list restores the wall clock. With the extension an attended step costs the time the
person was there instead of its wall-clock time, from the turn times in the logs Claude Code and Codex write for this project.
A pause of `user_time.away_minutes` (default 10) or more counts 1 minute and drops the AI turn just before it. Time already
charged by another step is not charged twice, a step that was never ended counts up to its last turn, and a change to a
watched file made outside the steps costs the conversation that ended with it (never below `external_change_minutes`).
Without a log for the project the wall-clock rules stay.

## Token and AI-time collection

A new `ops.json` also lists `ops_core.extensions.usage_logs`. **An existing workspace gets it by adding that line to
`"extensions"`.** `ledger sync` then records the finished turns of the agent tools that worked in this folder. No text of a
conversation is stored; only times, counts and characters counts are used.

| Source | Reads | Override |
|---|---|---|
| `claude_code` | `~/.claude/projects/<this folder>/` | `OPS_TRANSCRIPT_DIR` |
| `codex` | `~/.codex/sessions`, threads whose working folder is inside the workspace | `OPS_EVENT_LOG_DIR` |
| `usage_inbox` | `<state folder>/usage-inbox/*.jsonl` | |

A tool that records no token number gets an estimate, marked `estimated_…` and counted against the limits like a measured
one: from the characters of the turn (1 per Hangul, Han or Kana character, 1 per 4 others), else the average measured turn of
the last 30 days. `status` shows the estimated share and the totals by tool and model. A record format that cannot be read is
reported as `ok: false`, never estimated over. An estimate from characters does not see hidden instructions or reasoning
tokens, so it can be low.

`status` also shows CWT (cost-weighted tokens) beside the tokens: each response's input, cache writes, cache reads and output
times the weights of its model (`extensions/usage_logs/cwt_weights.json`, with the date the prices were checked), where one
`claude-sonnet-5-6` input token is 1. Cache reads are in CWT but not in the token total, so CWT can be the larger number. A model
without weights is shown as unknown. **Limits are in CWT and time only** (`limits.cwt_m`, `daily_limits.cwt_m`, in millions); the tokens of the week and of today
are shown, never limited. A token whose model has no weights, and a record made before CWT, counts as 1 CWT. Call estimates
in tokens are turned into CWT by what the recorded work has been. The former `tokens_m` is read as the CWT limit, with a warning.

For another tool or script, write one line per finished turn to the inbox:

```json
{"tool": "my-agent", "id": "run-17", "start": "2026-12-26T10:00:00+09:00", "end": "2026-12-26T10:04:00+09:00", "tokens": 1200}
```

`tool`, `id` and `end` are required. Without `tokens`, give `chars` (all characters) and `wide_chars`. Do not write turns that
Claude Code or Codex already record.

## Commands for chosen skills

`setup` also writes a short section in `AGENTS.md` and `CLAUDE.md` so that a work request starts `talk` without typing it.
Only the part between the two `ops: talk` marks is updated; a file of yours without it is changed only with
`setup --add-instructions`.

`setup` makes one command, `talk`. To type an attached skill as its own command, ask for it, or run
`ops skill command add <name>...` (`list`, `remove`). The command goes through `talk` and only fixes the skill.

When the configured plan file is a `todo.md` in an ancestor directory, `ops setup` also installs skill links in
that directory's `.claude/skills` and `.agents/skills`. Open the ancestor as the agent workspace to use those skills and
work on its other projects. The links reference the existing skill files and run commands from the original Ops
workspace. Setup also links any existing Ops skill commands; newly registered commands get links when they are added.

A plugin may declare in `plugin.json` the words it takes and the commands it brings. They are shown by `plugin inspect` and
approved with the plugin; an update that adds any is approved again.

```json
"entries": [{"words": ["think"], "step": "my-think", "skill": "my-think", "modes": {"long": ["long"]}}],
"commands": ["my-think"]
```

`step begin talk --request "<words>"` starts the declared step when the request is that word, or the word and a mode word.
When two plugins declare one word, `"entries": {"<word>": "<plugin>"}` in `ops.json` chooses. `OPS_TRANSCRIPT_DIR` is now the only
variable that points the usage reader at another transcript folder.
A file of yours with the same name is kept, and detaching the stack removes only the commands made this way.


## Ask Ops to add expertise

In `talk`, describe the expertise you want to reuse. For example, “Create an extension that finds and fixes table errors in my weekly reports.”

Ops picks the roles the request needs (here diagnosis and repair), drafts the plugin with `plugin draft`, writes each role's
`SKILL.md`, checks it with `plugin inspect`, and shows you what it will do and which files and code it has. It is registered only
after you approve that exact version. Existing files are never overwritten.

`plugin inspect` checks each role `SKILL.md`: `name` and `description`, a `##` section about the input, the options (not for
`verify`), the method, the result and failure handling, no `TODO:` left, and that the supporting files it names exist inside
the role folder. A plugin with `"skill_format": 1` (every drafted one) is refused on a problem; an older plugin gets `warnings`
and keeps working. What the method says is for you to judge.

## Plugin or stack

A folder joins a workspace in one of two ways, never both.

| | Plugin (`plugin add`) | Stack (`stack attach`) |
|---|---|---|
| What it gives | checks, start steps, methods of procedures, optionally the plan file | skills, knowledge and policy files to read; its code may only add commands |
| Who uses it | Core, for every step it names | the agent, when it fits the request |
| Changed files | broken: its steps cannot be completed until approved again or removed; with `--follow-updates` published updates apply | changed code stays off; the documents stay readable, and a folder with `stack.json` shows new ones at once |

## Attaching a stack

```sh
ops --root . stack inspect ./my_library          # read-only review summary
ops --root . stack attach ./my_library --approve-code <code_sha256>   # --approve-code only for code you reviewed
ops --root . skill list
ops --root . stack disable <name>                # turn off without removing; `stack enable <name>` turns it on
ops --root . stack detach <name>
ops --root . stack create [<folder>]             # your own documents-only stack (default: ops-extension)
```

A stack may carry a `stack.json` that names its skill, knowledge, policy and code folders and a module that adds commands.
For a folder without one, `stack attach` scans it and writes the declaration in the state folder
(`<root>/ops/stacks/<name>/stack.json`); the folder itself is never written to. Skill files in `.claude/` and `.agents/`
are skipped when the folder also keeps skills elsewhere. `stack sync` rescans while that file is untouched and follows it
once you edit it. `detach` removes it, or sets an edited one aside. A turned-off stack keeps its approval. Attaching the same
folder again changes nothing, except an approval you give then for something still pending. Its code runs only while it
matches the digest you approved. A `stack.json` with `roles` or `plan_source` is refused: those belong to a plugin. A plan
entry that an earlier version gave to a stack is given back by `stack detach`.

## Changes that wait for an answer

Skills and documents of an attached stack are picked up on their own, and a followed plug-in update applies on its own.
The rest is noticed and asked about: a changed `stack.json` (applied with `stack sync`), changed stack code that was
approved before, and a plug-in that is `broken`. `step begin`, `status` (`attention`) and `checkup` (`ask user:`) list
them; `talk` asks the user before going on and runs the command on a yes. A stack attached by an earlier version starts
being watched after one `stack sync`.

## Plug-ins

List importable modules in `"extensions"`. A module exposes `register(registry)` and may declare `API_VERSION`.
Modules listed there are loaded without any code review, and cannot register the checks of a plugin.

## Tests

```sh
pip install pytest          # the only thing pip is used for
python -m pytest -q
```

`python tests/quick.py` runs the quick set (300-400 tests) in parallel in under 3 minutes and needs no pytest for most
files; `--all` runs everything and is what to run before merging into `main`.

License: Apache-2.0.

## Asking before a run starts

When a plan was shown, it waits. `ops run offer --plan FILE` records it and prints what to ask; in a declared use case this
happens when the planning step ends with a report. An autonomous step of a waiting plan starts only on a ground: the user asked
(`step begin STEP --requested "<words>"`), the waiting time passed (`--auto`), or a server batch runs it (`--batch`).
`ops run cancel` takes it out of both. A plan that changed after it was shown is not started by itself, and one plan starts once.
`run_start.auto_after_minutes` in `ops.json` is the waiting time. Ops has no default: without it nothing starts by itself.

## How long one run may go on

`run_limits.execution_hours` in `ops.json` is the time one autonomous work may keep taking new parts, counted from its last
start or resume. Ops has no default; a plugin may bring one, which is written only when you approve it. `step begin` then prints
`run_until`, and `ledger gate --module KIND --work WORK_ID` answers no after that time. Nothing that is running is cut off.

## Batch runs on a Linux server (optional)

A Linux administrator can run waiting plans at fixed times. `/etc/ops/batch.json` names the times (default 09:30 and
22:00), the time zone and the workspaces. Ops only reads this file, to tell the user when a plan without an answer will
start; it does not start anything itself. The administrator sets up a job under a service account that reads the same
file; that job is not part of Ops. Create the file only when that job works, and remove it when the job stops. Without the
file, Ops only asks whether to start now. A workspace with `run_start.auto_after_minutes` uses that wait and shows no batch
notice.

```json
{"timezone": "UTC", "times": ["09:30", "22:00"], "workspaces": ["/home/*/ws_ops"]}
```

## Project phases (`plan.md`, optional)

`ops project show|check` reads `plan.md` (or `project.plan_file` in `ops.json`): `## Project CODE — name` with `- Status:`,
`- Current Phase:` and `### Phase N — name` headings. A plan item with `phase` starts only in the current phase of an active
project. `ops project set CODE --phase N` shows the one line it would change; `--approve "<words>" --seen <sha256>` applies it.
A plugin that owns the todo tells the phase of its items with `registry.add_task_phase`, and may refuse a phase change with
`registry.add_phase_check`.
`registry.add_start_check` lets a plugin hold an item of its todo: `check(ctx, task_id)` returns why, or nothing.
`registry.add_end_check` lets a plugin hold a step from ending as completed: `check(ctx, state, reports)` returns why, or nothing.
`registry.add_open_items` gives the open items of that todo, so that `project show` counts them by phase: `lister(ctx)` returns ids.

## Which instructions a work was given

`ops trace show <work_id>` (or `--task <id>`) lists the name, path and hash of each instruction text the program handed to a work:
the Core procedure, plugin skills, the skill a declared word chose, and a stack skill read with `skill show <name> --work <id>`.
Role code is listed with the other plugin calls, with `ok`, `failed` or `timeout`.
It records what was handed over, not that it was followed.

`ops trace connections` lists every stack and plugin that was attached, approved, updated or removed, with the versions or digests
before and after, and the plugin hooks called outside any work
(a usage sync runs often, so its hook is listed only when it failed or new usage came in). A work started by `work exec` also keeps the command's name and exit code.

A `SKILL.md` of the workspace that a conversation read by itself, without one of these, is listed apart as `not_through_ops`
when the work ends. It is found in the conversation logs of Claude and Codex (`conversation_logs` extension) that name the
work, from reading tool calls only, and Core's own `talk` skill is not listed. A tool that keeps no such log cannot be checked, and nothing is blocked by it.

## Settings a plugin brings

`plugin.json` may hold `settings`: a block of the plugin's own, `timezone`, `reset`, `run_start.auto_after_minutes` and
`work.exec_env_aliases` (more names, ending in `_WORK_ID`, that `work exec` gives the work id). `plugin inspect` shows what an approval would
add to `ops.json`; a value that is already there stays unless `--use-setting <key>` names it. `plugin remove --remove-settings` takes
out the added values nobody changed, except the week start.
