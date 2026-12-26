"""Following the updates of a plugin: the user approved the versions that a Git branch publishes, not only one digest.

Opt-in for each plugin (`plugin add --follow-updates`). A changed plugin is accepted without a new question only when every file of it
is exactly the file of the checked-out commit, that commit is on the approved remote branch, and it comes after the version accepted
last. Anything else (an edit in the folder, a commit that was never pushed, another branch or repository, an older or rewritten
version) stays broken until the user approves it. Whoever may push to that branch decides what runs: the user is told so before.
Only local Git data is read; nothing is fetched.
"""
import os
import re
import subprocess
from pathlib import Path

TIMEOUT_SECONDS = 20


class NotFollowed(ValueError):
    """Why this version is not one the user's standing approval covers."""


def _git(folder, *args, stdin=None, check=True):
    environ = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    environ["GIT_OPTIONAL_LOCKS"] = "0"
    try:
        done = subprocess.run(["git", "-C", str(folder), *args], input=stdin, capture_output=True, env=environ,
                              timeout=TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise NotFollowed("Git could not be run: %s" % exc)
    if check and done.returncode:
        raise NotFollowed("Git refused `%s`: %s" % (args[0], done.stderr.decode("utf-8", "replace").strip()))
    return done.stdout.decode("utf-8", "surrogateescape") if check else done.returncode == 0


def _url(folder, remote):
    """The address of the remote without a user name or token in it."""
    return re.sub(r"^([A-Za-z][A-Za-z0-9+.-]*://)[^/@]*@", r"\1", _git(folder, "remote", "get-url", remote).strip())


def _same_as_commit(folder, files, commit):
    """Every plugin file is the committed one. The content is compared, so an ignored or hidden change is found too."""
    committed = {}
    for row in _git(folder, "ls-tree", "-r", "-z", commit).split("\0"):
        if row:
            head, path = row.split("\t", 1)
            committed[path] = head.split()[2]
    if any("\n" in name for name in files):
        raise NotFollowed("a file name has a line break")
    prefix = _git(folder, "rev-parse", "--show-prefix").rstrip("\n")        # hash-object reads paths from the top of the repository
    hashes = _git(folder, "hash-object", "--stdin-paths", stdin="".join(prefix + name + "\n" for name in files).encode("utf-8")).split()
    edited = [name for name, value in zip(files, hashes) if committed.get(name) != value]
    if len(hashes) != len(files) or edited:
        raise NotFollowed("changed in this folder, not by an update: %s" % ", ".join(edited or files))


def _published(folder, files, branch):
    commit = _git(folder, "rev-parse", "--verify", "HEAD^{commit}").strip()
    if not _git(folder, "merge-base", "--is-ancestor", commit, branch, check=False):
        raise NotFollowed("commit %s is not on %s" % (commit[:10], branch))
    _same_as_commit(folder, files, commit)
    return commit


def start(folder, files):
    """What the user approves to follow: the remote branch this checkout tracks, from the version it is at now."""
    folder = Path(folder)
    local = _git(folder, "symbolic-ref", "--short", "HEAD").strip()
    remote = _git(folder, "config", "branch.%s.remote" % local).strip()
    branch = _git(folder, "rev-parse", "--symbolic-full-name", "HEAD@{upstream}").strip()
    if not branch.startswith("refs/remotes/"):
        raise NotFollowed("the branch %s does not follow a remote branch" % local)
    return {"remote": remote, "url": _url(folder, remote), "branch": branch, "commit": _published(folder, files, branch)}


def accept(folder, files, follow):
    """The commit of an update the standing approval covers; NotFollowed says why it does not."""
    folder = Path(folder)
    if _url(folder, follow["remote"]) != follow["url"]:
        raise NotFollowed("the remote %s has another address than the approved one" % follow["remote"])
    commit = _published(folder, files, follow["branch"])
    if not _git(folder, "merge-base", "--is-ancestor", follow["commit"], commit, check=False):
        raise NotFollowed("commit %s does not come after the accepted version %s" % (commit[:10], follow["commit"][:10]))
    return commit
