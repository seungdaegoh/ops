"""The history of what was connected to a workspace: one line for each stack or plugin change, and for each hook call that
belongs to no work. Kept in the state folder; holds names, versions and digests only, never a text or a secret.
"""
import json
import sys

FILE = "connections.jsonl"


def note(ctx, action, kind, name, **facts):
    """Add one line. The change is already made, so a line that cannot be written is a warning, not a failure."""
    row = dict({"at": ctx.now.isoformat(), "action": action, "kind": kind, "name": name},
               **{key: value for key, value in facts.items() if value is not None})
    try:
        ctx.state_dir.mkdir(parents=True, exist_ok=True)
        with (ctx.state_dir / FILE).open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError as exc:
        print("ops: the %s of %s was not recorded: %s" % (action, name, exc), file=sys.stderr)


def rows(ctx):
    try:
        text = (ctx.state_dir / FILE).read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    found = []
    for line in text.splitlines():
        try:
            found.append(json.loads(line))
        except ValueError:      # a line cut short by a killed process
            continue
    return found
