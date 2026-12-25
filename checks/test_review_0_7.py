"""Замечания независимого ревью PR #18. Положить в checks/. До исправления падают, после — зелёные."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

METHOD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(METHOD / "checks"))
sys.path.insert(0, str(METHOD / "scripts"))

from checks_core import SECTIONS

SECRET = "fakevalue123"
LAYERS = ("business-analysis.md", "vision.md", "product.md", "design.md", "spec.md", "Контракт", "architecture.md")


def card(number=1, title="Нет правил отмены", decision="принять как есть", step="спросить"):
    return (f"## К-{number}. {title}\n\nТип: дыра\nКритичность: обычная\nДата открытия: 2026-12-01\nВладелец: Разработчик\n"
            f"Следующий шаг: {step}\nЧем закрыть: system-analysis\nСрок: 2099-01-10\nСтатус: открыт\nРешение: {decision}\n\n")


class ReviewTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.git_init(self.repo)
        self.base = self.commit("main.py", "x = 1\n")
        self.project = self.root / "projects" / "demo"
        self.task = self.project / "tasks" / "T-1"
        connected = self.project / "tasks" / "init" / "runs" / "init.json"
        connected.parent.mkdir(parents=True)
        connected.write_text(json.dumps({"passed": True}), encoding="utf-8")
        self.checks("start", self.task, "--title", "Икс", "--request", "Сделай икс равным двум.")
        (self.project / "conflicts.md").write_text("# Дыры\n", encoding="utf-8")
        (self.task / "task.md").write_text("- Маршрут: мелочь\n- Как уже решено в проекте: похожего нет\n- Готово, когда: x равен 2\n- Не входит: остальное\n- Решения человека: не понадобились\n- Исключения из договорённостей: нет\n", encoding="utf-8")
        self.write("requirements.json", [{"id": "T-1", "source": "Сделай икс равным двум", "criterion": "x равен 2", "result": "сделано"}])
        self.write("mode.json", {"mode": "closed", "work_mode": "пачкой", "agent_terms": ["агент"]})
        self.impact()
        self.checks("holes", self.task)

    def tearDown(self):
        self.temp.cleanup()

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.repo, check=True, capture_output=True).stdout.decode().strip()

    def git_init(self, path):
        path.mkdir(parents=True, exist_ok=True)
        self.git("init", "-q", cwd=path)
        self.git("config", "user.name", "Developer", cwd=path)
        self.git("config", "user.email", "dev@example.test", cwd=path)

    def commit(self, name, content):
        data = content if isinstance(content, bytes) else content.encode("utf-8")
        (self.repo / name).write_bytes(data)
        self.git("add", "-A")
        self.git("commit", "-qm", f"Update {name}")
        return self.git("rev-parse", "HEAD")

    def write(self, name, value):
        (self.task / name).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    def impact(self, **extra):
        answers = [{"question": str(n), "answer": "no", "evidence": "проверено"} for n in range(1, 9)]
        if extra:
            answers[2] = {"question": "3", "answer": "yes", "evidence": "проверено", **extra}
        self.write("impact.json", {"answers": answers, "files": ["main.py"]})

    def script(self, name, *args):
        result = subprocess.run([sys.executable, str(METHOD / name), *map(str, args)], cwd=METHOD, capture_output=True)
        return result.returncode, (result.stdout + result.stderr).decode("utf-8", errors="replace")

    def checks(self, *args):
        return self.script("checks/run.py", *args)

    def stage(self, name, base=None, task=None):
        return self.checks("next", task or self.task, "--stage", name, "--repo", self.repo, "--base", base or self.base)

    def prepare_acceptance(self, body="import sys\nsys.path.insert(0, '.')\nimport main\nassert main.x == 2\n", task=None):
        task = task or self.task
        (task / "tests" / "test_main.py").write_text(body, encoding="utf-8")
        self.script("scripts/check_test_tree.py", "snapshot", task / "tests", task / "test-manifest.json")

    def runner(self, sha, result, *extra, task=None):
        task = task or self.task
        return self.script("checks/test_runner.py", "--repo", self.repo, "--base", sha, "--tests", task / "tests",
                           "--command", f"{sys.executable} acceptance_tests/test_main.py", "--result", result, *extra, "--out", task / "evidence.json")

    # 1
    def test_second_round_of_fixes_can_pass(self):
        self.assertEqual(0, self.stage("after-a")[0])
        self.prepare_acceptance()
        self.runner(self.base, "red")
        self.runner(self.commit("main.py", "x = 3\n"), "green")
        self.runner(self.commit("main.py", "x = 2\n"), "green")
        code, output = self.stage("after-e")
        self.assertEqual(0, code, output)

    # 2
    def test_documented_history_command_reads_history(self):
        self.commit("old.yml", f"password: {SECRET}\n")
        (self.repo / "old.yml").unlink()
        self.commit("main.py", "x = 5\n")
        code, output = self.script("checks/scan_secrets.py", self.repo, "--history")
        self.assertEqual(1, code, output)
        self.assertIn("old.yml", output)
        self.assertNotIn(SECRET, output)

    # 3
    def test_records_ignored_by_outer_git_are_scanned(self):
        outer = self.root / "method"
        self.git_init(outer)
        (outer / ".gitignore").write_text("projects/\n", encoding="utf-8")
        records = outer / "projects" / "demo" / "tasks" / "init"
        records.mkdir(parents=True)
        (records / "notes.md").write_text(f"password: {SECRET}\n", encoding="utf-8")
        code, output = self.script("checks/scan_secrets.py", records)
        self.assertEqual(1, code, output)

    # 4
    def test_init_blocks_secret_in_records(self):
        (self.task / "notes.md").write_text(f"password: {SECRET}\n", encoding="utf-8")
        _, output = self.stage("init")
        self.assertIn("sensitive:", output)
        self.assertNotIn(SECRET, output)

    def test_init_prints_project_secret_as_warning(self):
        self.commit("config.yml", f"password: {SECRET}\n")
        _, output = self.checks("next", self.task, "--stage", "init", "--repo", self.repo)
        self.assertIn("config.yml", output)
        self.assertNotIn("sensitive:", output)
        self.assertNotIn(SECRET, output)

    # 5
    def test_history_with_other_encoding_does_not_crash(self):
        self.commit("legacy.txt", 'name = "Привет"\n'.encode("cp1251"))
        self.commit("old.yml", f"password: {SECRET}\n")
        code, output = self.script("checks/scan_secrets.py", self.repo, "--repo", self.repo, "--base", self.base, "--history")
        self.assertEqual(1, code, output)
        self.assertIn("old.yml", output)

    # 6
    def test_code_before_after_a_is_reported(self):
        self.commit("main.py", "x = 2\n")
        code, output = self.stage("after-a")
        self.assertEqual(1, code, output)

    def test_after_a_can_be_repeated_after_work_started(self):
        self.assertEqual(0, self.stage("after-a")[0])
        self.commit("main.py", "x = 2\n")
        code, output = self.stage("after-a")
        self.assertEqual(0, code, output)

    # 7
    def test_human_decision_is_read_by_meaning(self):
        self.impact(hole="К-1")
        for decision, expected in (("Закрыть сейчас", 0), ("Принять как есть, владелец, 2026-12-23", 0), ("записать", 0),
                                   ("ожидается", 1), ("не принять, ждём", 1), ("решение записать позже", 1)):
            with self.subTest(decision=decision):
                (self.project / "conflicts.md").write_text("# Дыры\n\n" + card(decision=decision), encoding="utf-8")
                code, output = self.stage("after-a")
                self.assertEqual(expected, code, output)

    # 8
    def test_project_map_reads_file_column_and_card_text(self):
        rows = "\n".join(f"| {name} | источник | {'дыра' if name == 'product.md' else 'создан'} | да | да |" for name in LAYERS)
        stages = "\n".join(f"| {n}. {name} | да | кто | как | {'открытый вопрос' if n == 2 else 'есть'} |" for n, name in enumerate(SECTIONS, 1))
        (self.project / "AGENTS.md").write_text(
            f"| Репозиторий | Путь | Назначение |\n|---|---|---|\n| api | /x | контракт и бэкенд |\n\n{rows}\n\n{stages}\n", encoding="utf-8")
        (self.project / "conflicts.md").write_text("# Дыры\n\n" + card(title="Нет ролей и сценариев", step="создать product.md"), encoding="utf-8")
        _, output = self.stage("init")
        self.assertNotIn("project_map:", output)

    # 9
    def test_refactoring_in_started_folder(self):
        self.assertEqual(0, self.stage("after-a")[0])
        self.prepare_acceptance("print('ok')\n")
        self.runner(self.base, "before", "--change-type", "refactoring")
        self.runner(self.commit("main.py", "x = 1  # чище\n"), "after", "--change-type", "refactoring")
        code, output = self.stage("after-e")
        self.assertEqual(0, code, output)

    # 11
    def test_service_file_is_not_a_layer_document(self):
        self.impact(doc="conflicts.md")
        code, output = self.stage("after-a")
        self.assertEqual(1, code, output)

    # 12
    def test_short_base_sha_is_accepted(self):
        self.assertEqual(0, self.stage("after-a")[0])
        self.prepare_acceptance()
        self.runner(self.base, "red")
        self.runner(self.commit("main.py", "x = 2\n"), "green")
        code, output = self.stage("after-e", base=self.base[:10])
        self.assertEqual(0, code, output)

    # 13
    def test_same_card_number_in_two_journals_is_reported(self):
        (self.project / "conflicts.md").write_text("# Дыры\n\n" + card(title="Дыра проекта"), encoding="utf-8")
        (self.task / "conflicts.md").write_text("# Дыры\n\n" + card(title="Дыра задачи"), encoding="utf-8")
        code, output = self.stage("after-a")
        self.assertEqual(1, code, output)
        self.assertIn("К-1", output)

    def test_existing_project_secrets_do_not_block_after_a(self):
        self.commit("docker-compose.yml", f"password: {SECRET}\n")
        self.commit("pyproject.toml", "authors = ['dev@example.test']\n")
        self.base = self.git("rev-parse", "HEAD")
        self.assertEqual(0, self.stage("after-a")[0])
        self.prepare_acceptance()
        self.runner(self.base, "red")
        self.impact()
        impact = json.loads((self.task / "impact.json").read_text(encoding="utf-8"))
        impact["files"].append(".env")
        self.write("impact.json", impact)
        self.commit(".env", f"TOKEN={SECRET}\n")
        self.commit("main.py", "x = 2\n")
        self.runner(self.git("rev-parse", "HEAD"), "green")
        code, output = self.stage("after-e")
        self.assertEqual(1, code, output)
        self.assertIn("sensitive:", output)

    def test_green_can_be_reset_after_typo(self):
        self.assertEqual(0, self.stage("after-a")[0])
        self.prepare_acceptance()
        self.runner(self.base, "red")
        self.script("checks/test_runner.py", "--repo", self.repo, "--base", self.base,
                    "--tests", self.task / "tests", "--command", f"{sys.executable} acceptance_tests/missing.py",
                    "--result", "green", "--out", self.task / "evidence.json")
        self.runner(self.commit("main.py", "x = 2\n"), "green", "--reset")
        code, output = self.stage("after-e")
        self.assertEqual(0, code, output)

    def test_code_before_a_can_be_skipped_by_human(self):
        self.commit("main.py", "x = 2\n")
        code, output = self.checks("next", self.task, "--stage", "after-a", "--repo", self.repo,
                                   "--base", self.base, "--skip-check", "code_before_a",
                                   "--approved-by", "owner", "--approved-at", "2026-12-24",
                                   "--skip-reason", "работа началась до подключения")
        self.assertEqual(0, code, output)
        checks = json.loads((self.task / "checks.json").read_text(encoding="utf-8"))
        self.assertEqual("owner", checks["approval"]["approved_by"])
        self.assertTrue(next(check for check in checks["checks"] if check["name"] == "code_before_a")["skipped"])


if __name__ == "__main__":
    unittest.main()
