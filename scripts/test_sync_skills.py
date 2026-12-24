import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from sync_skills import MARK, TARGETS, main


class SyncSkillsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.write("one", "Делает одно. Использовать, когда нужно одно.")

    def tearDown(self):
        self.temp.cleanup()

    def write(self, folder, description, name=None):
        path = self.root / "skills" / folder / "SKILL.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\nname: {name or folder}\ndescription: {description}\n---\n\n# Скилл\n", encoding="utf-8")

    def run_main(self, *args):
        with contextlib.redirect_stdout(io.StringIO()):
            return main(["--root", str(self.root), *args])

    def stub(self, name, target=TARGETS[0]):
        return self.root / target / name / "SKILL.md"

    def test_creates_working_stub_in_every_target(self):
        self.assertEqual(1, self.run_main("--check"))
        self.assertEqual(0, self.run_main())
        self.assertEqual(0, self.run_main("--check"))
        for target in TARGETS:
            stub = self.stub("one", target)
            self.assertIn("name: one", stub.read_text(encoding="utf-8"))
            self.assertTrue((stub.parent / "../../../skills/one/SKILL.md").resolve().is_file())

    def test_changed_description_is_reported(self):
        self.run_main()
        self.write("one", "Другое описание.")
        self.assertEqual(1, self.run_main("--check"))

    def test_removed_skill_removes_stub(self):
        self.write("two", "Второй.")
        self.run_main()
        (self.root / "skills" / "two" / "SKILL.md").unlink()
        self.assertEqual(1, self.run_main("--check"))
        self.assertEqual(0, self.run_main())
        self.assertFalse(self.stub("two").exists())

    def test_foreign_skill_is_kept(self):
        foreign = self.stub("own")
        foreign.parent.mkdir(parents=True)
        foreign.write_text("---\nname: own\ndescription: Свой.\n---\n", encoding="utf-8")
        self.assertEqual(0, self.run_main())
        self.assertTrue(foreign.is_file())

    def test_foreign_skill_with_same_name_is_not_overwritten(self):
        foreign = self.stub("one")
        foreign.parent.mkdir(parents=True)
        foreign.write_text("свой текст", encoding="utf-8")
        self.assertEqual(2, self.run_main())
        self.assertEqual("свой текст", foreign.read_text(encoding="utf-8"))
        self.assertNotIn(MARK, foreign.read_text(encoding="utf-8"))

    def test_bad_metadata_is_rejected(self):
        self.write("one", "Описание.", name="other")
        self.assertEqual(2, self.run_main("--check"))
        self.write("one", "Описание: с двоеточием.")
        self.assertEqual(2, self.run_main("--check"))
        self.write("one", "д" * 1025)
        self.assertEqual(2, self.run_main("--check"))


if __name__ == "__main__":
    unittest.main()
