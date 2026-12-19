"""`stack create`: write a small extension in the user's project and attach it.

The generated folder is a starting point the user grows: rules, procedure skills, cycle steps, hooks and status lines. Nothing
is overwritten, and the code written here runs only after the user approves it."""
import json
import os
import re
import shutil
import sys
import tempfile
import threading
from pathlib import Path

from ops_core import __version__
from ops_core.ext.api import API_VERSION
from ops_core.ext.stacks import StackStore

DEFAULT_NAME = "ops-extension"
WAIT_SECONDS = 15
_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
QUESTION = ("The default folder for your extension is `%s`. Press Enter to create it, or type another folder name "
            "(waiting %d seconds): " % (DEFAULT_NAME, WAIT_SECONDS))


def _answer(question, stream, out, wait):
    """One typed line, or None when nobody answers within `wait` seconds or nobody can answer."""
    out.write(question)
    out.flush()
    try:
        descriptor = stream.fileno()
    except (AttributeError, OSError, ValueError):
        out.write("\n")
        return None
    typed = []

    def read():
        data = b""
        try:
            while not data.endswith(b"\n"):
                byte = os.read(descriptor, 1)                    # one at a time: the next line is the next answer
                if not byte:
                    break
                data += byte
        except OSError:
            return
        if data:
            typed.append(data.decode("utf-8", "replace").strip())

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    reader.join(wait)
    if not typed:
        out.write("\n")
        return None
    return typed[0]


def ask_name(stream=None, out=None, wait=WAIT_SECONDS):
    """(folder name, whether someone answered). No answer and an empty line both mean the default name."""
    out = out or sys.stderr
    typed = _answer(QUESTION, stream or sys.stdin, out, wait)
    if not typed:
        out.write("using `%s`\n" % DEFAULT_NAME)
    return typed or DEFAULT_NAME, typed is not None


def ask_approval(target, digest, stream=None, out=None, wait=WAIT_SECONDS):
    """True only when the user types yes. Silence never approves code."""
    question = ("Run the code of this new extension? It is the template ops just wrote in %s (digest %s). "
                "Type y to approve, anything else leaves it off (waiting %d seconds): " % (target, digest, wait))
    typed = _answer(question, stream or sys.stdin, out or sys.stderr, wait)
    return (typed or "").lower() in ("y", "yes")


def module_name(folder):
    """A module name that cannot shadow an installed one."""
    return "ext_" + re.sub(r"[^A-Za-z0-9]", "_", folder).lower()


def _check(ctx, store, name):
    if not _NAME.match(name):
        raise ValueError("folder name must start with a letter and use only letters, digits, '-' and '_' (64 at most)")
    root = Path(ctx.root).resolve()
    target = root / name
    if target.exists() or target.is_symlink():
        raise ValueError("%s already exists; choose another name" % target)
    state = Path(ctx.state_dir).resolve()
    if state == target or target in state.parents:
        raise ValueError("%s is the state folder; choose another name" % name)
    for stack in store.list():
        if stack["name"].lower() == name.lower() or (stack.get("module") or {}).get("name") == module_name(name):
            raise ValueError("an extension like %r is already attached: %s" % (name, stack["name"]))
    return target


_MODULE = '''"""Code of the %(name)s extension. It runs only while its digest is approved (`stack approve`)."""

API_VERSION = %(api)d


class Status:
    """One line of this extension in `ops status`."""

    name = "%(name)s"

    def render(self, ctx):
        return ["loaded; to change it, use the skill extend-%(name)s"]


def register(registry):
    """Add your own parts here: a status section, a cycle (`registry.add_cycle`) or a hook (`registry.on`)."""
    registry.add_status_section(Status())
'''

_SKILL = '''---
name: extend-%(name)s
description: Grow the %(name)s extension to fit how this user works - rules, procedure skills, cycle steps, hooks, status lines.
---

# extend-%(name)s

The folder `%(name)s/` in the workspace is the user's own extension. Change it only as the user asks.

## Ask first
What should be done differently, and when does it happen? One question at a time. Do not invent a need.

## Choose the smallest part that does it
| The user wants | Add |
|---|---|
| a working rule or policy | a line in `%(name)s/RULES.md` |
| a repeatable procedure | `%(name)s/skills/<skill name>/SKILL.md` with `name` and `description` |
| its own way of doing one of Core's procedures (plan, retry, prepare, diagnose, solve, improve, report, verify) | the skill as above, and `"roles": {"solve": "skills/<skill name>"}` in `%(name)s/stack.json`; Core keeps records, limits and approval |
| a stage with the user or for the AI alone | `registry.add_cycle(Cycle("<id>", [Step("<name>", "attended"), Step("<name>", "autonomous")]))` in `%(name)s/src/%(module)s/__init__.py` (`from ops_core.ext.api import Cycle, Step`) |
| something to happen after an event | `registry.on("work.finished", callback)`; the callback takes `(event, ctx, payload)` |
| a line in the status view | `registry.add_status_section(section)`; `section` has `name` and `render(ctx)` returning lines |
| a rule a plan item must meet before it is saved | `registry.add_plan_check(check)`; `check(ctx, item, prior)` raises `ValueError` to refuse (Core's own rules stay in force) |

To change a skill that already exists, follow the internal skill `improve-extension-skill`: show the change, get the user's
agreement, then sync.

## Apply
1. Show the user what will change, then edit only files under `%(name)s/`. Do not put secrets or customer data in them.
2. `ops --root <workspace> stack sync`. Changed code is turned off.
3. If code changed: show the user the changes and the new `code_sha256` from `ops --root <workspace> stack list`. Only after the
   user approves them: `ops --root <workspace> stack approve %(name)s --sha <that digest>`.
4. Check with `ops --root <workspace> stack list`, `ops --root <workspace> skill list` and `ops --root <workspace> status`, and report what
   works and what does not.
'''

_README = '''# %(name)s

Your own extension of ops. Ask your agent to change how it works; the skill `extend-%(name)s` guides that.

| Path | What it is |
|---|---|
| `stack.json` | what ops reads from this folder |
| `RULES.md` | your working rules |
| `skills/` | your procedures |
| `src/%(module)s/` | your code; it runs only after you approve it |
'''

_RULES = "# Rules of %(name)s\n\nWrite one rule per line. The agent reads this file with the extension.\n"


def _files(name):
    module = module_name(name)
    values = {"name": name, "module": module, "api": API_VERSION}
    declaration = {"name": name, "version": "0.1.0", "api_version": API_VERSION, "kind": "extension",
                   "sources": [{"path": ".", "skills": ["skills"], "policy": ["RULES.md"]}],
                   "module": {"name": module, "path": "src"}, "code": ["src"],
                   "requires": ["ops>=%s" % __version__]}
    return {"stack.json": json.dumps(declaration, indent=2) + "\n",
            "README.md": _README % values,
            "RULES.md": _RULES % values,
            ".gitignore": "__pycache__/\n",
            "skills/extend-%s/SKILL.md" % name: _SKILL % values,
            "src/%s/__init__.py" % module: _MODULE % values}


def create(ctx, name):
    """Write the skeleton and attach it. Either both happen or nothing is left behind."""
    store = StackStore(ctx)
    target = _check(ctx, store, name)
    staging = Path(tempfile.mkdtemp(prefix=".new-extension-", dir=str(target.parent)))
    try:
        files = _files(name)
        for relative, text in files.items():
            path = staging / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        os.chmod(str(staging), 0o755)
        os.rename(str(staging), str(target))
    finally:
        if staging.is_dir():
            shutil.rmtree(str(staging))
    try:
        stack = store.attach(target)
    except BaseException:
        shutil.rmtree(str(target))
        raise
    return stack, sorted(files)


def approve(ctx, stack):
    """Turn on the code of a just-created extension; refused if it changed since it was shown."""
    return StackStore(ctx).approve_code(stack["name"], stack["code_sha256"])
