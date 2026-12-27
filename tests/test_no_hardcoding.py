"""The core must not name a company, a case, a tool of a particular deployment or a region (PLAN success criteria)."""
import re
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
BANNED = [r"Tai" r"pei", r"todo\.md", r"\bforge\b", r"output_ws", r"SKILL_forge", r"TC" r"AG", r"EX" r"OS", r"seungdaegoh", r"\bops/",
          r"Skill Forge", r"leader"]


class NoHardcodingTest(unittest.TestCase):
    def test_top_level_text_files_are_clean(self):
        """README, example settings and project files are public too."""
        hits = []
        for path in list(SRC.parent.glob("*.md")) + list(SRC.parent.glob("*.json")) + list(SRC.parent.glob("*.toml")):
            if path.name == "attached.json":
                continue  # the local stack registry of an attached checkout; Git ignores it
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                line = line.replace("/etc/ops/", "/etc/")      # the system folder of the batch settings, not a state folder
                for pat in BANNED[:-1] + [r"\bgoh\b", r"peter"]:
                    if path.name == "README.md" and pat in (r"todo\.md", r"\bops/") and ("ops setup" in line or "./setup" in line):
                        continue  # the public setup command documents its generated workspace paths
                    if path.name == "README.md" and pat == r"\bops/" and "my_project/ops" in line:
                        continue  # the public layout documents Core checkout and state co-location
                    if path.name == "README.md" and pat == r"\bops/" and ("cd ops/" in line or "ls ops/" in line or "./ops/setup" in line):
                        continue  # public clone instructions enter the Core checkout
                    if path.name == "README.md" and pat == r"\bops/" and "<root>/ops/" in line:
                        continue  # document the single configurable default state directory
                    if path.name == "README.md" and pat in (r"\bgoh\b", r"seungdaegoh") and "github.com/seungdaegoh/ops.git" in line:
                        continue  # canonical public repository clone URL
                    if path.name == "README.md" and pat in (r"todo\.md", r"\bops/") and "setup` is safe to repeat" in line:
                        continue  # setup documents its safety behavior and generated plan/state paths
                    if path.name == "README.md" and pat == r"todo\.md" and "both agent pointers" in line:
                        continue  # setup documents the generated plan view beside those pointers
                    if path.name == "README.md" and pat == r"\bops/" and "ops/ops" in line:
                        continue  # the launcher is called by its path from the workspace
                    if path.name == "README.md" and pat == r"\bops/" and "unowned `ops/` directory" in line:
                        continue  # document the setup collision guard
                    if re.search(pat, line):
                        hits.append("%s:%d %s" % (path.name, n, pat))
        self.assertEqual(hits, [])

    def test_skill_texts_and_their_installed_copy_are_clean(self):
        """An agent reads these on every request: no extension's name, step or skill may be in them."""
        hits = []
        names = [r"SKILL_?forge", r"SKILL_FORGE", r"think-tasks", r"run-tasks", r"output_ws"]
        texts = list(SRC.rglob("*.md")) + list((SRC.parent / "skills").rglob("*.md"))
        code = list(SRC.rglob("*.py"))
        for path in texts + code:
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                for pat in names:
                    if re.search(pat, line, re.I if pat.startswith("SKILL") else 0):
                        hits.append("%s:%d %s" % (path.relative_to(SRC.parent).as_posix(), n, pat))
        self.assertEqual(hits, [])

    def test_source_is_clean(self):
        hits = []
        for path in SRC.rglob("*.py"):
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                line = line.replace("/etc/ops/", "/etc/")      # the system folder of the batch settings, not a state folder
                for pat in BANNED:
                    relative = path.relative_to(SRC).as_posix()
                    if pat == r"todo\.md" and relative in ("ops_core/plan/view.py", "ops_core/cli.py", "ops_core/supervisor/setup.py"):
                        continue  # the generated plan view and the setup command share this workspace contract
                    if pat == r"\bops/" and relative in ("ops_core/cli.py", "ops_core/supervisor/setup.py"):
                        continue  # setup implements the configurable default state directory contract
                    if pat == "leader" and "extensions" in path.parts:
                        continue            # plug-in vocabulary may use the word; the core may not
                    if re.search(pat, line, re.I if pat == "leader" else 0):
                        hits.append("%s:%d %s" % (path.relative_to(SRC), n, pat))
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
