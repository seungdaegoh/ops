# ops

A small, dependency-free core for tracking AI-assisted work: **work records**, a **weekly usage ledger**, and a
**budget gate** that decides whether new work may start. Everything specific to a team or tool is a plug-in.

> Status: `0.1.0.dev0`. The plug-in API is provisional until the first release.

## Ideas

- **Work record** — start / pause / resume / finish for one unit of work; append-only events, safe to repeat.
- **Usage ledger** — tokens and AI hours per budget week. Recording is idempotent by event id, so the same run reported
  twice (two collectors, two devices) is counted once.
- **Budget gate** — weekly and daily limits for tokens and AI hours. Every decision is appended to a decision log with the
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
(improve how the result is made, make it again, check it again), at most three
rounds. The finished item returns to `orchestrate`, which can continue or stop.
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
prints the limits in force. Core declares one cycle itself, `core` (step `talk` attended, step `work` autonomous), so person time is counted even with no extension attached; `talk` and `work` are reserved step names. By default a person's attended time is limited to
1h 30m a day and 7h a week (`user_time`), and tokens to 100M a week. Daily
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
ops --root . status                     # read-only view: budget, time, work, plan, stacks, extension sections
ops --root . step check                 # time sessions and works still open; exit 1 if any
ops --root . plan next                  # which items can run now, and why the others are held
ops --root . plan view add --item T-1 --source <name> --skill <skill> --summary "..."   # a second reviewer's view, any plan owner
ops --root . skill internal             # Core's internal procedures; `skill internal <name>` prints one
```

`step begin` exits 3 at a reached time limit and 4 near it (ask the person, `time ack`, begin again) and starts no work in
both cases. An autonomous step is also refused (exit 1) for a plan item that is `planned` or `cancelled` (the user clears it
first by choosing it and saying what shows it is done), `blocked`, or waiting for an item in its `depends_on`; a dependency
cycle or a missing id is named. Completing an item requires two things in `plan upsert`, whether or not a work record is
linked to it: `verification`, one row per acceptance line (`{"criterion": ..., "verdict": "met", "evidence": ...}`), and
`leftovers`, the ids of the plan items holding what was not done, or `[]`. An item completed without a work record is saved
with its evidence, but no time is accounted for it (`plan upsert` says so); start it with `step begin <step> --task <id>`. `step end` closes the time even if the accounting fails (exit 1); running it again
repeats only the accounting. `checkup` and `ledger sync` also list anything left open.

### Rounds and the pass record

`step begin` of an autonomous step prints `round` and `next`, the procedure that comes first. After each attempt
`step verify <step> --criteria met|unmet [--cause clear|unknown] [--artifact <path>]` takes the agent's own verdict on the
criteria, runs the checks of the attached extensions (also when the criteria are unmet, so every round has its score), and
records one verdict with the hashes of the result files (default: every file in the output folder).

| Exit | Meaning | `next` |
|---|---|---|
| 0 | both checks passed | `finalize-work`, outcome `completed` |
| 1 | not passed | `improve-result` → `execute-task` → `verify-result`; `diagnose-work` first when the cause is unknown; `extension-review` when an extension needs the agent's review (this costs no round); after the third failed round `finalize-work`, outcome `failed` |
| 2 | usage error, nothing recorded | |
| 3 | three rounds already failed | `finalize-work`, outcome `failed` |

A work of an autonomous step is closed as `completed` only after a pass: `step end`, `work finish` and a plan item saved as
`completed` are refused (exit 1) when there is none, when a checked file changed since, or when the extensions changed. `failed`
and `abandoned` need no pass. `work exec` leaves such a work open until it is checked. Without an extension the pass is the
agent's own verdict: Core keeps the order and the record, it cannot tell whether that verdict is right.

#### A problem to explain or to solve

`step begin talk --diagnose <work_id>` asks only why a work failed: `next` is `diagnose-work`, then the answer. No round, nothing
is changed. `step begin <step> --task <id> --diagnose [<work_id>]` solves it: `next` is `diagnose-work` → `solve-problem` →
`execute-task` → `verify-result`, and later rounds repair with `solve-problem` too. Use the step of the work that failed.

#### Roles: Core's frame, the extension's method

An extension names the skill that brings the method of a Core procedure in its `stack.json`:

```json
"roles": {"diagnose": "skills/diagnose-report", "solve": "skills/solve-report", "improve": "skills/improve-report"}
```

| Role | Procedure |
|---|---|
| `plan` | `request-intake`, `plan`, `review-plan` |
| `retry` | `retry-workflow` |
| `prepare` | `improve-extension-skill` |
| `diagnose` | `diagnose-work` |
| `solve` | `solve-problem`; without it `improve` is used, so an attached extension also takes part here |
| `improve` | `improve-result` |
| `report` | `finalize-work` |
| `verify` | the review a check asks for with `need_agent` |

The program pairs them: `next.skills` names the skill for each procedure, and `skill internal <procedure>` prints Core's text
followed by it. Core keeps records, limits, approval and the completion rule. Each role except `improve` and `verify` belongs to
one extension at a time (`stack attach` and `stack enable` refuse a second one). A role skill that is missing or changed since
`stack attach` or `stack sync` stops the step instead of being replaced by another method. An extension without `roles` works as
before: all its skills are listed under `read`.

An extension takes part with `registry.add_stage_handler("verify", check)`, which returns
`{"status": "pass" | "fail" | "need_agent", "score": 72, "message": "...", "instructions": "...", "result_file": "..."}` (only
the status is required), and `add_stage_handler("improve", advise)`, which returns text after its own fail. An error in a check
is a fail.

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

A clock that is in a week before the ledger's week is refused (exit 2) and nothing is written.

## Person time from conversation logs

A new `ops.json` from `setup` lists `ops_core.extensions.conversation_logs` in `"extensions"`; an existing `ops.json` is not
changed, and removing the name from the list restores the wall clock. With the extension an attended step costs the time the
person was there instead of its wall-clock time, from the turn times in the logs Claude Code and Codex write for this project.
A pause of `user_time.away_minutes` (default 10) or more counts 1 minute and drops the AI turn just before it. Time already
charged by another step is not charged twice, a step that was never ended counts up to its last turn, and a change to a
watched file made outside the steps costs the conversation that ended with it (never below `external_change_minutes`).
Without a log for the project the wall-clock rules stay.

## Extension or library

An **Ops extension is different from attaching any other stack**, although both are connected with `ops stack attach`.

| | Extension | Library (any other attached stack) |
|---|---|---|
| Purpose | improve the quality of the work | give knowledge and tools |
| When its skills are used | **in every request**, without judging whether they apply | only when they fit the request |
| How it is recognised | `"kind": "extension"` in `stack.json`, or a stack with a module | `"kind": "library"`, or no module |

Core delivers the extension skills itself: `skill required` prints them in full, and `step begin` (which also notes them in
the work record) and `skill internal <name>` print them again. Its code still runs only with your approval. Core cannot
force an agent that never calls Core.

## Attaching a library

```sh
ops --root . stack inspect ./my_library          # read-only review summary
ops --root . stack attach ./my_library \
    --approve-code <code_sha256> --approve-plan          # only what you reviewed and agree to
ops --root . skill list
ops --root . stack disable <name>                # turn off without removing; `stack enable <name>` turns it on
ops --root . stack detach <name>                 # restores the plan entry it changed
ops --root . stack create [<folder>]             # your own extension (default: ops-extension); its code runs only if you say yes
```

A library may carry a `stack.json` that names its skill, knowledge, policy and code folders, an optional extension
module, and the plan file it wants to own. For a library without one, `stack attach` scans the folder and writes the
declaration in the state folder (`<root>/ops/stacks/<name>/stack.json`); the library itself is never written to. Skill files in `.claude/` and `.agents/`
are skipped when the library also keeps skills elsewhere. `stack sync`
rescans while that file is untouched and follows it once you edit it. `detach` removes it, or sets an edited one aside.
A turned-off library keeps its approvals and any plan file it owns. Attaching the same folder again changes nothing,
except an approval you give then for something still pending. Its code runs only while it matches the digest you approved; `stack sync`
and `stack approve` handle later changes. Core writes only the `plan` entry of `ops.json`, and only with
`--approve-plan`. While a library owns the plan file, Core reads it and never writes it.

## Plug-ins

List importable modules in `"extensions"`. A module exposes `register(registry)` and may declare `API_VERSION`.
Modules listed there are loaded without the code review that `stack attach` does.

## Tests

```sh
pip install pytest          # the only thing pip is used for
python -m pytest -q
```

License: Apache-2.0.
