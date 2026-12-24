import json
import tempfile
import unittest
from pathlib import Path

from check_test_tree import compare_snapshot, skipped_build_dirs, tree_hashes, write_snapshot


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

    def test_rebuild_does_not_change_manifest(self):
        folders = ("bin/Debug", "obj/Debug", "target/classes", "dist", "build", "node_modules/lib", ".venv/lib")
        for folder in folders:
            (self.root / folder).mkdir(parents=True)
            (self.root / folder / "artifact").write_bytes(b"first")
        write_snapshot(self.root, self.manifest)
        self.assertEqual(["test_example.py"], list(tree_hashes(self.root)))
        for folder in folders:
            (self.root / folder / "artifact").write_bytes(b"second")
        self.assertFalse(any(compare_snapshot(self.root, self.manifest).values()))

    def test_skipped_build_folders_are_named(self):
        for folder in ("Orders.Tests/bin/Debug/bin", "build", "node_modules/pkg/dist"):
            (self.root / folder).mkdir(parents=True)
        self.assertEqual(["Orders.Tests/bin", "build"], skipped_build_dirs(self.root))
        write_snapshot(self.root, self.manifest)
        self.assertEqual(["Orders.Tests/bin", "build"], json.loads(self.manifest.read_text(encoding="utf-8"))["skipped"])

    def test_file_named_like_build_folder_is_guarded(self):
        (self.root / "build").write_text("run tests\n", encoding="utf-8")
        write_snapshot(self.root, self.manifest)
        (self.root / "build").write_text("skip tests\n", encoding="utf-8")
        self.assertEqual(["build"], compare_snapshot(self.root, self.manifest)["changed"])

    def test_manifest_inside_tree_is_ignored(self):
        manifest = self.root / "manifest.json"
        write_snapshot(self.root, manifest)
        self.assertFalse(any(compare_snapshot(self.root, manifest).values()))

    def test_missing_directory(self):
        with self.assertRaisesRegex(ValueError, "Каталог не найден"):
            compare_snapshot(self.root / "missing", self.manifest)


if __name__ == "__main__":
    unittest.main()
