import tempfile
import unittest
from pathlib import Path

from check_test_tree import compare_snapshot, write_snapshot


class TestTreeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "acceptance"
        self.root.mkdir()
        (self.root / "test_example.py").write_text("assert True\n", encoding="utf-8")
        self.manifest = Path(self.temp.name) / "manifest.json"
        write_snapshot(self.root, self.manifest)

    def tearDown(self):
        self.temp.cleanup()

    def test_unchanged(self):
        differences = compare_snapshot(self.root, self.manifest)
        self.assertFalse(any(differences.values()))

    def test_changed(self):
        (self.root / "test_example.py").write_text("assert False\n", encoding="utf-8")
        self.assertEqual(["test_example.py"], compare_snapshot(self.root, self.manifest)["changed"])

    def test_added(self):
        (self.root / "test_new.py").write_text("assert True\n", encoding="utf-8")
        self.assertEqual(["test_new.py"], compare_snapshot(self.root, self.manifest)["added"])

    def test_removed(self):
        (self.root / "test_example.py").unlink()
        self.assertEqual(["test_example.py"], compare_snapshot(self.root, self.manifest)["removed"])

    def test_cache_is_ignored(self):
        cache = self.root / "__pycache__"
        cache.mkdir()
        (cache / "ignored.pyc").write_bytes(b"cache")
        self.assertFalse(any(compare_snapshot(self.root, self.manifest).values()))

    def test_build_artifacts_are_ignored(self):
        artifacts = (
            ("bin", "Debug", "tests.dll"),
            ("obj", "Debug", "tests.pdb"),
            ("target", "classes", "Tests.class"),
            ("dist", "bundle.js"),
            ("build", "output.txt"),
            ("node_modules", "pkg", "index.js"),
            (".venv", "lib", "site.py"),
        )
        for parts in artifacts:
            directory = self.root.joinpath(*parts[:-1])
            directory.mkdir(parents=True, exist_ok=True)
            (directory / parts[-1]).write_bytes(b"artifact")
        self.assertFalse(any(compare_snapshot(self.root, self.manifest).values()))

    def test_build_artifacts_do_not_leak_into_manifest(self):
        nested = self.root / "bin" / "Debug"
        nested.mkdir(parents=True)
        (nested / "tests.dll").write_bytes(b"artifact")
        write_snapshot(self.root, self.manifest)
        self.assertFalse(any(compare_snapshot(self.root, self.manifest).values()))

    def test_manifest_inside_tree_is_ignored(self):
        manifest = self.root / "manifest.json"
        write_snapshot(self.root, manifest)
        self.assertFalse(any(compare_snapshot(self.root, manifest).values()))

    def test_missing_directory(self):
        with self.assertRaisesRegex(ValueError, "Каталог не найден"):
            compare_snapshot(self.root / "missing", self.manifest)


if __name__ == "__main__":
    unittest.main()
