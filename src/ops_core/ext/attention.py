"""What changed in an attached stack or plugin and now waits for the user's answer.

Documents of a stack are picked up on their own and an approved-to-follow plugin update applies on its own; what is left
here needs a yes. `step begin`, `status` and `checkup` show it, and `talk` asks the user. Reads only.
"""
from ops_core.ext.stacks import StackStore, _own_declaration
from ops_core.plugin.store import PluginStore, inspect_plugin


def _stacks(ctx):
    store = StackStore(ctx)
    for stack in store.list():
        if stack["status"] != "ok" or not stack["enabled"]:
            continue
        name = stack["name"]
        seen = stack.get("stack_json_sha256")
        if seen and _own_declaration(stack["source"]) != seen:
            yield {"about": "stack %s" % name, "what": "its stack.json changed since it was last applied",
                   "ask": "apply the changed stack?", "on_yes": "stack sync"}
        elif stack.get("module") and stack.get("code_enabled") and store.code_block_reason(stack):
            yield {"about": "stack %s" % name, "what": "its code changed since it was approved and does not run",
                   "ask": "review and approve the new code?",
                   "on_yes": "stack inspect %s, show what it lists, then approve that code digest" % stack["source"]}


def _plugins(ctx):
    store = PluginStore(ctx)
    for row in store.list():
        if row["status"] != "broken":
            continue
        item = {"about": "plugin %s" % row["name"], "what": row["reason"],
                "ask": "approve the new version, or remove the plugin?",
                "on_yes": "plugin inspect %s, show what changed, then plugin add it with that sha256" % row["source"]}
        try:
            found = store.changes(inspect_plugin(ctx, row["source"])) or {}
        except (OSError, ValueError):
            found = {}
        files = found.get("added", []) + found.get("changed", []) + found.get("removed", [])
        if files:
            item["files"] = sorted(files)
        if found.get("wider"):
            item["takes_part_in_more"] = found["wider"]
        yield item


def find(ctx):
    rows = []
    for source in (_stacks, _plugins):
        try:
            rows.extend(source(ctx))
        except (OSError, ValueError, KeyError) as exc:     # a notice must never stop the command that shows it
            rows.append({"about": "attached stacks and plugins", "what": "their state cannot be read: %s" % exc})
    return rows
