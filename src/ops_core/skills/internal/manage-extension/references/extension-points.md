# extension-points

Where a plugin can check something again, and an example. Read it when a request is "from now on, make sure that ...".

An instruction in a skill or a rules file is read and followed by the agent. A check in code at one of these points is run by the program. Use both: the instruction says what to do, the check refuses when it was not done.

| Point (`registry.`) | When it runs | Answer |
|---|---|---|
| `add_start_check(check)` | before work on a plan item starts: `check(ctx, task_id)` | why not, or None |
| `add_plan_check(check)` | before a plan item is saved: `check(ctx, item, prior)` | raise `ValueError` to refuse |
| `add_phase_check(check)` | before a project phase changes: `check(ctx, project, from_phase, to_phase)` | why not, or None |
| `add_end_check(check)` | before a work ends as completed: `check(ctx, state, reports)` | why not, or None |

A check can only refuse. Closing a work as failed or abandoned is never held.

## Choosing the point

- "Was it done as required?" needs the result: `add_end_check`.
- "May this start at all?" : `add_start_check` or `add_phase_check`.
- "Is the plan written well enough?": `add_plan_check`.

## Example: the workspace's own rules, checked again at the end

The workspace keeps its rules in one file and a tool that judges them. The plugin only asks that tool, so a new rule needs no new plugin version. Changes of that tool take effect without a new approval: tell the user so before they approve.

`plugin.json` (`"steps": ["*"]` applies it to every step):

```json
{"name": "workspace-rules", "version": "0.1.0", "api_version": 1,
 "module": {"name": "workspace_rules", "path": "src"}, "code": ["src"],
 "steps": ["*"], "points": [], "requires": ["ops>=0.1.0.dev8"]}
```

`src/workspace_rules/__init__.py` (`tools/rules.py` and `problems` are the workspace's own, not part of ops):

```python
import importlib.util


def end_check(ctx, state, reports):
    tool = ctx.root / "tools" / "rules.py"
    if not tool.is_file():
        return None
    spec = importlib.util.spec_from_file_location("workspace_rules_tool", tool)
    rules = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rules)
    found = rules.problems(ctx.root, state.get("work_id"))
    return "rules not met: " + "; ".join(found) if found else None


def register(registry):
    registry.add_end_check(end_check)
```

## Limits to tell the user

- Only work that goes through ops steps is checked. An edit made directly in a conversation is not.
- Only what code can decide is enforced. A rule the agent judges itself ("write plainly") is recorded as looked at, not proven.
- Check the refusal once with a rule that is not met before relying on it.
