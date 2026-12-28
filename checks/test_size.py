"""Размер проекта: сколько файлов и из каких частей, не заглядывая в содержимое."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

METHOD = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(METHOD / "checks"), str(METHOD / "scripts")]

from size import in_parts, measure, number, report


class SizeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "shop"

    def tearDown(self):
        self.temp.cleanup()

    def write(self, *names, text="x = 1\n"):
        for name in names:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def test_single_part_is_not_named_as_part(self):
        self.write("main.py", "tests/test_main.py", "README.md")
        output = report([self.root])
        self.assertIn("У вас 3 файла.", output)
        self.assertIn("1 документ", output)

    def test_parts_with_own_manifest(self):
        self.write("backend/pyproject.toml", "backend/app.py", "web/package.json", "web/src/index.ts", "docs/plan.md")
        self.assertEqual({"backend", "web"}, set(measure([self.root])["parts"]))
        self.assertIn("У вас 5 файлов в двух частях.", report([self.root]))

    def test_two_repositories_are_two_parts(self):
        self.write("api/main.py", "site/index.ts")
        self.assertEqual(2, len(measure([self.root / "api", self.root / "site"])["parts"]))

    def test_foreign_code_is_not_counted_and_named(self):
        self.write("main.py", "vendor/lib/a.py", "vendor/lib/b.py", "app.min.js")
        output = report([self.root])
        self.assertIn("У вас 1 файл.", output)
        self.assertIn("vendor/ — 2 файла", output)

    def test_content_is_never_printed(self):
        self.write("config.py", text="PASSWORD = 'x-not-real'\n")
        self.assertNotIn("x-not-real", report([self.root]))

    def test_git_lists_only_tracked_files(self):
        self.write("main.py", "note.py")
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "main.py"], check=True)
        self.assertEqual(1, measure([self.root])["files"])

    def test_unknown_path_is_refused(self):
        with self.assertRaises(ValueError):
            report([self.root / "нет"])
        result = subprocess.run([sys.executable, str(METHOD / "checks" / "run.py"), "size", str(self.root / "no")], capture_output=True, encoding="utf-8")
        self.assertEqual(2, result.returncode)

    def test_only_documents(self):
        self.write("idea.md")
        output = report([self.root])
        self.assertIn("Кода нет", output)
        self.assertIn("У вас 1 файл.", output)

    def test_russian_numbers(self):
        self.assertEqual("1 240 файлов", number(1240, "файл", "файла", "файлов"))
        self.assertEqual("21 файл", number(21, "файл", "файла", "файлов"))
        self.assertEqual("12 файлов", number(12, "файл", "файла", "файлов"))
        self.assertEqual(" в четырёх частях", in_parts(4))
        self.assertEqual(" в 12 частях", in_parts(12))


if __name__ == "__main__":
    unittest.main()
