"""An attached extension is called in every request; a library is not."""
import unittest

from ops_core.ext.registry import Registry
from ops_core.supervisor.skills import is_extension, required_skills, required_text


class RequiredSkillsTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def stack(self, name, **extra):
        path = self.root / name / "SKILL.md"
        path.parent.mkdir()
        path.write_text("---\nname: %s-skill\n---\nDo %s.\n" % (name, name), encoding="utf-8")
        return dict({"name": name, "skills": [{"name": name + "-skill", "path": str(path)}]}, **extra)

    def test_kind_decides_and_a_module_means_extension_by_default(self):
        self.assertTrue(is_extension({"module": {"name": "m"}}))
        self.assertTrue(is_extension({"kind": "extension"}))
        self.assertFalse(is_extension({}))
        self.assertFalse(is_extension({"kind": "library", "module": {"name": "m"}}))

    def test_only_extension_skills_are_required_in_full(self):
        registry = Registry()
        registry.add_stack(self.stack("lib"))
        registry.add_stack(self.stack("ext", kind="extension"))
        self.assertEqual([item["stack"] for item in required_skills(registry)], ["ext"])
        self.assertIn("Do ext.", required_text(registry))
        self.assertNotIn("Do lib.", required_text(registry))

    def test_nothing_attached_adds_nothing(self):
        self.assertEqual(required_text(Registry()), "")


if __name__ == "__main__":
    unittest.main()
