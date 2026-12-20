"""What `plugin inspect` can check in a role SKILL.md without judging its content.

The program checks that the parts are there and that the files it names exist. Whether the method is any good is for the
person who approves it. A plugin that declares `"skill_format": 1` is refused on a problem; an older one gets warnings.
"""
import re

FORMAT = 1
PLACEHOLDER = "TODO:"
SECTIONS = {     # part -> words one of which a `##` heading carries
    "input": ("input", "입력"),
    "options": ("option", "옵션", "실행 방식"),
    "method": ("method", "방법"),
    "result": ("result", "return", "결과", "반환"),
    "failure": ("fail", "실패"),
}
_LINK = re.compile(r"\]\(([^)\s#]+)(?:#[^)\s]*)?\)")
_NAMED = re.compile(r"(?<![\w/.(-])((?:\.{1,2}/)?references/[\w./-]*\w)")


def check(role, folder, role_points):
    """[{role, file, problem, fix}] for the SKILL.md of one role."""
    file = folder / "SKILL.md"
    text = file.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    found = []

    def say(problem, fix):
        found.append({"role": role, "file": str(file), "problem": problem, "fix": fix})

    front = text.split("---\n", 2)[1] if text.startswith("---\n") and text.count("---\n") >= 2 else ""
    for key in ("name", "description"):
        if not re.search(r"^%s:\s*\S" % key, front, re.M):
            say("no %s in the front matter" % key, "add `%s:` between the two `---` lines" % key)
    headings = [line[2:].strip().lower() for line in text.splitlines() if line.startswith("## ")]
    for part, words in SECTIONS.items():
        if part == "options" and role == "verify":      # a review a check asks for has no option to choose
            continue
        if not any(word in heading for heading in headings for word in words):
            say("no section about %s" % part, "add a `## %s` section" % part.capitalize())
    if PLACEHOLDER in text:
        say("a placeholder is left", "write the text in place of every `%s` line" % PLACEHOLDER)
    base = folder.resolve()
    named = set(_LINK.findall(text)) | set(_NAMED.findall(text))
    for name in sorted(named):
        if re.match(r"^[a-z][a-z0-9+.-]*:", name, re.I):
            continue
        path = (folder / name).resolve()
        if not path.is_relative_to(base):
            say("%s leaves the role folder" % name, "keep supporting files inside the role folder: they are approved with it")
        elif not path.exists():
            say("%s does not exist" % name, "add the file or correct the path")
    if "--use-code" in text and not role_points:
        say("asks for --use-code but plugin.json declares no `role` point", "add `role` to points with a module, or remove the request")
    return found
