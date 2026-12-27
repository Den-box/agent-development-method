import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from card_fixture import filled_card, pass_ask, review_text


class Method07IntegrationTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.method = Path(__file__).resolve().parents[1]
        self.repo = root / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)
        subprocess.run(["git", "config", "user.email", "dev@example.test"], cwd=self.repo, check=True)
        subprocess.run(["git", "config", "user.name", "Developer"], cwd=self.repo, check=True)
        (self.repo / "main.py").write_text("print('initial')\n", encoding="utf-8")
        subprocess.run(["git", "add", "main.py"], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-qm", "Initial"], cwd=self.repo, check=True)
        self.base = self.head()
        self.workspace = root / "projects" / "demo" / "tasks" / "T-1"

    def tearDown(self):
        self.temp.cleanup()

    def head(self):
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.repo, text=True).strip()

    def run_method(self, *args, expected=0):
        result = subprocess.run(["python3", *map(str, args)], cwd=self.method, capture_output=True, text=True)
        self.assertEqual(expected, result.returncode, result.stdout + result.stderr)
        return result

    def run_checks(self, *args, **kwargs):
        return self.run_method("checks/run.py", *args, **kwargs)

    def prepare(self):
        connected = self.workspace.parent / "init" / "runs" / "init.json"
        connected.parent.mkdir(parents=True)
        connected.write_text(json.dumps({"passed": True}), encoding="utf-8")
        self.run_checks("start", self.workspace, "--title", "Поле", "--request", "Добавь поле. Напиши тесты.")
        (self.workspace / "task.md").write_text(filled_card(**{"Готово, когда": "поле сохраняется"}), encoding="utf-8")
        pass_ask(self.workspace)
        (self.workspace / "requirements.json").write_text(json.dumps([
            {"id": "T-1", "source": "Добавь поле", "criterion": "Поле сохраняется", "result": "Поле добавлено", "trace": "ФТ-1", "test": "acceptance_tests/test_main.py::test_code"},
            {"id": "T-2", "source": "Напиши тесты", "criterion": "Тесты покрывают поле", "result": "Тесты добавлены", "trace": "нет: это сами тесты"},
        ], ensure_ascii=False), encoding="utf-8")
        (self.workspace / "package.md").write_text("T-1: поле добавлено. T-2: тесты добавлены.", encoding="utf-8")
        (self.workspace / "mode.json").write_text(json.dumps({
            "mode": "closed", "work_mode": "пачкой", "mode_quote": "закрытый режим",
            "storage_quote": "можно локально", "approved_by": "owner", "approved_at": "2026-12-23",
            "expected_author": {"name": "Developer", "email": "dev@example.test"},
        }, ensure_ascii=False), encoding="utf-8")
        (self.workspace / "impact.json").write_text(json.dumps({
            "answers": [{"question": str(index), "answer": "no", "evidence": "baseline.md"} for index in range(1, 9)],
            "files": ["main.py"],
        }, ensure_ascii=False), encoding="utf-8")
        (self.workspace / "storage.json").write_text(json.dumps({"remote": "", "decision": "разрешаю локально", "approved_by": "owner", "approved_at": "2026-12-23"}, ensure_ascii=False), encoding="utf-8")
        project = self.workspace.parent.parent
        (project / "vision.md").write_text("Ц-1 (решение) Не терять слова клиента\n", encoding="utf-8")
        (project / "product.md").write_text("### С-1. Клиент оставляет комментарий\n", encoding="utf-8")
        (project / "spec.md").write_text("### ФТ-1. Поле комментария\n", encoding="utf-8")
        for name, what, above in (("Ц-1", "Не терять слова клиента", ()), ("С-1", "Клиент оставляет комментарий", ("--from", "Ц-1")), ("ФТ-1", "Поле комментария", ("--from", "С-1"))):
            self.run_checks("trace", self.workspace, "--add", name, "--what", what, *above)
        self.run_checks("holes", self.workspace)
        self.run_checks("next", self.workspace, "--stage", "after-a", "--repo", self.repo, "--base", self.base)

    def commit_file(self, name, text, message):
        (self.repo / name).write_text(text, encoding="utf-8")
        subprocess.run(["git", "add", name], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-qm", message], cwd=self.repo, check=True)
        return self.head()

    def add_acceptance_test(self):
        (self.workspace / "tests" / "test_main.py").write_text(
            "from pathlib import Path\n\ndef test_code():\n    assert 'code' in Path('main.py').read_text()\n\ntest_code()\n",
            encoding="utf-8",
        )
        self.run_method("scripts/check_test_tree.py", "snapshot", self.workspace / "tests", self.workspace / "test-manifest.json")

    def runner(self, sha, result):
        return self.run_method(
            "checks/test_runner.py", "--repo", self.repo, "--base", sha,
            "--tests", self.workspace / "tests", "--command", "python3 acceptance_tests/test_main.py",
            "--result", result, "--out", self.workspace / "evidence.json",
            expected=0 if result == "green" else 1,
        )

    def review(self):
        review = self.workspace / "review.md"
        review.write_text(review_text(self.head()), encoding="utf-8")
        self.run_checks("record-step", self.workspace, "J", review, "--repo", self.repo, "--base", self.base)

    def complete(self):
        self.prepare()
        self.add_acceptance_test()
        self.commit_file("main.py", "print('tests')\n", "Tests")
        self.commit_file("main.py", "print('code')\n", "Code")
        self.runner(self.base, "red")
        self.runner(self.head(), "green")
        self.run_checks("next", self.workspace, "--stage", "after-e", "--repo", self.repo, "--base", self.base)
        self.review()
        self.run_checks("next", self.workspace, "--stage", "package", "--repo", self.repo, "--base", self.base)
        self.run_checks("merge-gate", self.workspace, "--repo", self.repo, "--base", self.base)
        chain = self.run_checks("trace", self.workspace, "--of", "main.py")
        for part in ("Не терять слова клиента", "Клиент оставляет комментарий", "Поле комментария", self.head()[:8]):
            self.assertIn(part, chain.stdout)

    def test_documented_path_and_negative_cases(self):
        self.complete()
        self.commit_file("main.py", "print('after package')\n", "After package")
        self.run_checks("merge-gate", self.workspace, "--repo", self.repo, "--base", self.base, expected=1)

    def test_impact_without_doc_or_hole_fails(self):
        self.prepare()
        impact = json.loads((self.workspace / "impact.json").read_text(encoding="utf-8"))
        impact["answers"][2] = {"question": "3", "answer": "yes", "evidence": "rule.md"}
        (self.workspace / "impact.json").write_text(json.dumps(impact), encoding="utf-8")
        self.run_checks("next", self.workspace, "--stage", "after-a", "--repo", self.repo, "--base", self.base, expected=1)

    def test_missing_green_fails(self):
        self.prepare()
        self.add_acceptance_test()
        self.commit_file("main.py", "print('code')\n", "Code")
        self.runner(self.base, "red")
        self.run_checks("next", self.workspace, "--stage", "after-e", "--repo", self.repo, "--base", self.base, expected=1)

    def test_change_after_review_fails(self):
        self.prepare()
        self.add_acceptance_test()
        self.commit_file("main.py", "print('code')\n", "Code")
        self.runner(self.base, "red")
        self.runner(self.head(), "green")
        self.run_checks("next", self.workspace, "--stage", "after-e", "--repo", self.repo, "--base", self.base)
        self.review()
        self.commit_file("main.py", "print('after review')\n", "After review")
        self.run_checks("next", self.workspace, "--stage", "package", "--repo", self.repo, "--base", self.base, expected=1)

    def test_secret_in_env_diff_fails(self):
        self.prepare()
        self.add_acceptance_test()
        impact = json.loads((self.workspace / "impact.json").read_text(encoding="utf-8"))
        impact["files"].append(".env")
        (self.workspace / "impact.json").write_text(json.dumps(impact), encoding="utf-8")
        self.commit_file(".env", "TOKEN=abc123\n", "Add env")
        self.commit_file("main.py", "print('code')\n", "Code")
        self.runner(self.base, "red")
        self.runner(self.head(), "green")
        self.run_checks("next", self.workspace, "--stage", "after-e", "--repo", self.repo, "--base", self.base, expected=1)


if __name__ == "__main__":
    unittest.main()
