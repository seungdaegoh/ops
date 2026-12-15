"""The project a workspace belongs to: its code, its name, and the folder where the output of its work is put.

`ops.json` may hold `project: {"code": "RU", "name": "My project", "target": "out"}`; every key may be left out. A plan item may
carry its own `project` (a code) and `target`; those win over the workspace settings. Without a target the output folder is
`<workspace root>/<project name>/`, next to the state folder. Core creates and names the folder; it never reads or checks what
the work writes there.
"""
import re
from pathlib import Path

_UNSAFE = re.compile(r"[^\w.-]+", re.UNICODE)


def settings(ctx):
    """{"code", "name", "target"} of the workspace; code and target are None when not set, name defaults to the root folder name."""
    block = ctx.config.get("project") or {}
    if not isinstance(block, dict):
        block = {}
    return {"code": block.get("code") or None, "name": block.get("name") or ctx.root.name, "target": block.get("target") or None}


def folder_name(name):
    """A project name as one safe folder name: unsafe runs become `-`; never empty, never `.`/`..`."""
    cleaned = _UNSAFE.sub("-", str(name).strip()).strip("-.")
    return cleaned or "project"


def item_code(ctx, item=None):
    """The project code of an item: its own, else the workspace's, else None."""
    return (item or {}).get("project") or settings(ctx)["code"]


def target_for(ctx, items=()):
    """The output folder for work on `items` (plan item dicts): the first item's `target`, else the workspace `target`, else
    `<root>/<project name>/`. A relative path is taken from the workspace root."""
    chosen = next((item["target"] for item in items if item and item.get("target")), None) or settings(ctx)["target"]
    path = Path(str(chosen)).expanduser() if chosen else ctx.root / folder_name(settings(ctx)["name"])
    if not path.is_absolute():
        path = ctx.root / path
    return path.resolve()


def ensure_target(ctx, items=()):
    """Create the output folder if it is missing. Returns (path, created). A path that is a file raises ValueError."""
    path = target_for(ctx, items)
    if path.exists() and not path.is_dir():
        raise ValueError("the target %s exists and is not a folder" % path)
    created = not path.exists()
    path.mkdir(parents=True, exist_ok=True)
    return path, created


def display_numbers(ctx, items):
    """{item id: number} for every item. A stored `number` is kept; an item without one gets the next free number of its
    project in list order, so a plan made before numbers existed is still numbered."""
    used, out = {}, {}
    for item in items:
        number = item.get("number")
        if isinstance(number, int) and number > 0:
            used.setdefault(item_code(ctx, item), set()).add(number)
            out[item["id"]] = number
    for item in items:
        if item["id"] in out:
            continue
        taken = used.setdefault(item_code(ctx, item), set())
        number = 1
        while number in taken:
            number += 1
        taken.add(number)
        out[item["id"]] = number
    return out


def make_id(code, number):
    """`RU-T-01` for code RU and number 1; `T-01` without a code. Two digits at least, more when the number needs them."""
    return "%s-T-%02d" % (code, number) if code else "T-%02d" % number


def next_number(ctx, item, items):
    """The number a new item gets: one more than the largest number in its project."""
    code = item_code(ctx, item)
    numbers = [n for row in items if item_code(ctx, row) == code for n in [row.get("number")] if isinstance(n, int)]
    return (max(numbers) if numbers else 0) + 1
