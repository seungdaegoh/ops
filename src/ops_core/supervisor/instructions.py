"""The short section in AGENTS.md and CLAUDE.md that sends work requests to `talk`.

An agent reads these files when a conversation starts, so a request starts `talk` without the user typing it. Only the
part between the two marks is ops'. A file of the user's that has no such part is changed only when asked to.
"""
import os
from pathlib import Path

from ops_core.supervisor.workspace import _write_if_changed

FILES = ("AGENTS.md", "CLAUDE.md")
START = "<!-- ops: talk start (made by ops; only this section is updated) -->"
END = "<!-- ops: talk end -->"
SECTION = "\n".join((
    START,
    "## Work requests",
    "Start every work request with the `talk` skill, even when the user did not type `/talk`: making something, planning,",
    "running, checking status or connecting, and also a message that only says they have a request.",
    "Questions about work or tasks go to `talk` too, in any language: what is in progress, what the tasks are,",
    "what is left to do, what is on the todo list.",
    "A simple question, or a small fix or edit, is handled directly, without `talk`. A fault that came back, finding why",
    "something fails, or comparing ways to fix it goes to `talk`, however small.",
    END,
))


def install(root, add_to_existing=False):
    """Returns the files written, the user's files that wait for approval and the files left because they cannot be read."""
    written, waiting, unreadable = [], [], []
    for name in FILES:
        shown = Path(root) / name
        path = Path(os.path.realpath(shown))      # a link keeps being a link
        try:
            old = path.read_bytes().decode("utf-8") if path.exists() else None
        except (UnicodeDecodeError, OSError):
            unreadable.append(str(shown))
            continue
        newline = "\r\n" if old and "\r\n" in old else "\n"
        section = SECTION.replace("\n", newline)
        if old is None:
            new = section + newline
        elif old.count(START) == 1 and old.count(END) == 1 and old.index(START) < old.index(END):
            new = old[:old.index(START)] + section + old[old.index(END) + len(END):]
        elif START in old or END in old:
            unreadable.append(str(shown))         # a broken or repeated mark: the user's to repair
            continue
        elif add_to_existing:
            gap = "" if not old else newline if old.endswith("\n") else newline * 2
            new = old + gap + section + newline
        else:
            waiting.append(str(shown))
            continue
        if new != old:
            _write_if_changed(path, new.encode("utf-8"))
            written.append(str(shown))
    return {"written": written, "waiting": waiting, "unreadable": unreadable}
