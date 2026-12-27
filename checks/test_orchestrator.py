import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from check_test_tree import write_snapshot
from card_fixture import filled_card, pass_ask, review_text
from checks_core import SECTIONS
from onboarding import STAGES
from orchestrator import next_action, next_stage, record_holes, record_step, scaffold, summary
from tracing import add


class OrchestratorTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = scaffold(Path(self.temp.name) / "ORD-1")
        (self.workspace / "task.md").write_text(filled_card(**{"Готово, когда": "поле сохраняется"}), encoding="utf-8")
        pass_ask(self.workspace)
        (self.workspace / "request.txt").write_text("Добавь поле. Напиши тесты.", encoding="utf-8")
        (self.workspace / "requirements.json").write_text(json.dumps([
            {"id": "T-1", "source": "Добавь поле", "criterion": "Поле сохраняется", "result": "Поле добавлено", "trace": "ФТ-1", "test": "tests/test_field.py::test_field"},
            {"id": "T-2", "source": "Напиши тесты", "criterion": "Тесты покрывают поле", "result": "Тесты добавлены", "trace": "нет: это сами тесты"},
        ], ensure_ascii=False), encoding="utf-8")
        (self.workspace / "package.md").write_text("T-1: поле добавлено. T-2: тесты добавлены.", encoding="utf-8")
        (self.workspace / "evidence.json").write_text(json.dumps({
            "change_type": "new",
            "red": [{"command": "pytest", "exit_code": 1, "output": "missing", "recorded_by": "orchestrator"}],
        }), encoding="utf-8")
        (self.workspace / "mode.json").write_text(json.dumps({"mode": "closed", "work_mode": "пачкой", "mode_quote": "закрытый режим", "storage_quote": "можно хранить записи", "approved_by": "owner", "approved_at": "2026-12-16"}, ensure_ascii=False), encoding="utf-8")
        (self.workspace / "environment.json").write_text(json.dumps({"commands": [{"name": "test", "command": "true", "expected_exit": 0}]}), encoding="utf-8")
        (self.workspace / "storage.json").write_text(json.dumps({"decision": "на этом компьютере", "approved_by": "owner", "approved_at": "2026-12-16"}, ensure_ascii=False), encoding="utf-8")
        (self.workspace / "environment.md").write_text("Тесты: true\n", encoding="utf-8")
        (self.workspace / "stages.json").write_text(json.dumps([{"name": name, "status": "пройден"} for name in STAGES], ensure_ascii=False), encoding="utf-8")
        (self.workspace / "impact.json").write_text(json.dumps({
            "answers": [{"question": str(index), "answer": "no", "evidence": "baseline.md"} for index in range(1, 9)],
            "files": ["main.py"],
        }), encoding="utf-8")
        (self.workspace / "conflicts.md").write_text(
            "# Дыры\n\n## К-1. Тестовая дыра\nТип: дыра\nКритичность: обычная\nДата открытия: 2026-01-01\nВладелец: тест\nСледующий шаг: решено\nСрок: 2026-12-31\nСтатус: разрешён\nРешение: подтверждено\n"
            "\n## К-2. Пропущен этап подключения: качество\nТип: дыра\nКритичность: обычная\nЧем грозит: деньги спишут дважды\nМожно вернуть: да\nКогда: в любой день\nДата открытия: 2026-01-01\nВладелец: тест\nСледующий шаг: вернуться к этапу\nСрок: 2026-12-31\nСтатус: открыт\nРешение: записать, «пропустим», владелец, 2026-12-26\n",
            encoding="utf-8",
        )
        documents = ("business-analysis.md", "vision.md", "product.md", "design.md", "spec.md", "Контракт", "architecture.md")
        rows = "\n".join(f"| {name} | {'API, источник' if name == 'Контракт' else 'источник'} | создан | проверено | подтверждено |" for name in documents)
        stages = "\n".join(f"| {number}. {name} | правило | {'пишет Саша, смотрит Павел' if number == 6 else 'роль'} | результат | есть |" for number, name in enumerate(SECTIONS, 1))
        (self.workspace / "AGENTS.md").write_text(f"## Важнее всего\n\n- Главные цели качества: 1. данные не теряются\n- Входы в систему: API\n- Важные данные: телефоны\n- Последняя поломка: не названо\n\n## Договорённости\n\n- Делаю сам: коммиты\n- Сначала спрашиваю: прод\n- Готовлю, отправляет человек: push\n- Никогда: чужие пароли\n- Кого спрашивать: владельца\n- Правила компании: своих правил нет\n- Согласовано: владелец, 2026-12-25\n\n## Карта документов\n\n{rows}\n\n## Процесс компании\n\n{stages}\n", encoding="utf-8")
        (self.workspace / "tests" / "test_field.py").write_text("def test_field():\n    assert True\n", encoding="utf-8")
        (self.workspace / "spec.md").write_text("### ФТ-1. Поле\n", encoding="utf-8")
        add(self.workspace, "ФТ-1", "Поле сохраняется", "нет: цель не назвали")
        write_snapshot(self.workspace / "tests", self.workspace / "test-manifest.json")
        self.repo = Path(self.temp.name) / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)
        subprocess.run(["git", "config", "user.email", "dev@example.test"], cwd=self.repo, check=True)
        subprocess.run(["git", "config", "user.name", "Developer"], cwd=self.repo, check=True)
        (self.repo / "main.py").write_text("print('initial')\n", encoding="utf-8")
        subprocess.run(["git", "add", "main.py"], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-qm", "Initial"], cwd=self.repo, check=True)
        self.base = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.repo, text=True).strip()
        head = self.base
        (self.workspace / "evidence.json").write_text(json.dumps({
            "change_type": "new",
            "red": [{"command": "pytest", "exit_code": 1, "output": "missing", "recorded_by": "orchestrator", "sha": self.base}],
            "green": [{"command": "pytest", "exit_code": 0, "output": "passed", "recorded_by": "orchestrator", "sha": head}],
        }), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_chronological_path(self):
        for stage in ("init", "after-a", "after-e"):
            result = next_stage(self.workspace, stage, self.repo, self.base)
            self.assertTrue(result["passed"], result)
        review = self.workspace / "review.md"
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.repo, text=True).strip()
        review.write_text(review_text(head), encoding="utf-8")
        record_step(self.workspace, "J", review, self.repo, self.base)
        result = next_stage(self.workspace, "package", self.repo, self.base)
        steps = json.loads((self.workspace / "steps.json").read_text(encoding="utf-8"))
        self.assertEqual({"0", "A", "E", "J", "Z"}, {step["step"] for step in steps if step["status"] == "done"})
        self.assertEqual({"B", "V", "G", "D"}, {step["step"] for step in steps if step["status"] == "pending"})
        orchestration = json.loads((self.workspace / "orchestration.json").read_text(encoding="utf-8"))
        self.assertEqual(0, len(orchestration["commits"]))

    def test_unrecorded_commit_is_blocked(self):
        repo = self.repo
        for stage in ("init", "after-a", "after-e"):
            next_stage(self.workspace, stage, repo, self.base)
        (repo / "other.py").write_text("print('bypass')\n", encoding="utf-8")
        subprocess.run(["git", "add", "other.py"], cwd=repo, check=True)
        subprocess.run(["git", "commit", "-qm", "Bypass"], cwd=repo, check=True)
        review = self.workspace / "review.md"
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
        review.write_text(review_text(head), encoding="utf-8")
        record_step(self.workspace, "J", review, repo, self.base)
        result = next_stage(self.workspace, "package", repo, self.base)
        self.assertFalse(result["passed"])
        self.assertTrue(any("мимо оркестратора" in error for check in result["checks"] for error in check["errors"]))

    def test_summary_by_owner(self):
        path = self.workspace / "conflicts.md"
        path.write_text(path.read_text(encoding="utf-8").replace("Статус: разрешён", "Статус: открыт"), encoding="utf-8")
        self.assertIn("тест:", summary(self.workspace))

    def test_two_commits_and_review_evidence_preserved(self):
        for stage in ("init", "after-a"):
            next_stage(self.workspace, stage, self.repo, self.base)
        (self.repo / "main.py").write_text("print('tests')\n", encoding="utf-8")
        subprocess.run(["git", "add", "main.py"], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-qm", "Tests"], cwd=self.repo, check=True)
        (self.repo / "main.py").write_text("print('code')\n", encoding="utf-8")
        subprocess.run(["git", "add", "main.py"], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-qm", "Code"], cwd=self.repo, check=True)
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.repo, text=True).strip()
        evidence = json.loads((self.workspace / "evidence.json").read_text(encoding="utf-8"))
        evidence["green"][0]["sha"] = head
        (self.workspace / "evidence.json").write_text(json.dumps(evidence), encoding="utf-8")
        self.assertTrue(next_stage(self.workspace, "after-e", self.repo, self.base)["passed"])
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.repo, text=True).strip()
        review = self.workspace / "review.md"
        review.write_text(review_text(head), encoding="utf-8")
        record_step(self.workspace, "J", review, self.repo, self.base)
        self.assertTrue(next_stage(self.workspace, "package", self.repo, self.base)["passed"])
        self.assertIn(head[:8], (self.workspace / "trace.md").read_text(encoding="utf-8"), "код связан с требованием без участия модели")
        steps = json.loads((self.workspace / "steps.json").read_text(encoding="utf-8"))
        self.assertEqual("review.md", next(step for step in steps if step["step"] == "J")["evidence"])
        self.assertEqual(2, len(json.loads((self.workspace / "orchestration.json").read_text(encoding="utf-8"))["commits"]))

    def test_review_of_changed_code_needs_security_table(self):
        for stage in ("init", "after-a"):
            next_stage(self.workspace, stage, self.repo, self.base)
        (self.repo / "main.py").write_text("print('code')\n", encoding="utf-8")
        subprocess.run(["git", "commit", "-qam", "Code"], cwd=self.repo, check=True)
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.repo, text=True).strip()
        review = self.workspace / "review.md"
        review.write_text(f"{head} — независимая проверка, замечаний нет", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "нет таблицы «Безопасность»"):
            record_step(self.workspace, "J", review, self.repo, self.base)
        result = next_stage(self.workspace, "package", self.repo, self.base)
        self.assertFalse(next(check for check in result["checks"] if check["name"] == "security")["passed"])
        review.write_text(review_text(head), encoding="utf-8")
        record_step(self.workspace, "J", review, self.repo, self.base)
        result = next_stage(self.workspace, "package", self.repo, self.base)
        self.assertTrue(next(check for check in result["checks"] if check["name"] == "security")["passed"])

    def test_reviewer_is_started_by_the_agent_and_owns_the_report(self):
        for stage in ("init", "after-a", "after-e"):
            next_stage(self.workspace, stage, self.repo, self.base)
        order = next_action(self.workspace, "after-e", self.repo, self.base)
        for words in ("запусти рецензента отдельным агентом (субагентом)", "запиши его сам", "record-step", self.base, "Субагентов у тебя нет — попроси человека открыть новый чат", "Отчёт не правь"):
            self.assertIn(words, order)
        self.assertNotIn("Код и схема базы", order)
        self.assertIn("Ты рецензент — на этом всё", next_action(self.workspace, "J", self.repo, self.base))
        review = self.workspace / "review.md"
        review.write_text(review_text(self.base) + "\nБаза: postgres://shop:Kx81mQz7@db.example.test/shop\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Рецензент убирает это сам"):
            record_step(self.workspace, "J", review, self.repo, self.base)
        review.write_text(review_text(self.base), encoding="utf-8")
        record_step(self.workspace, "J", review, self.repo, self.base)
        self.assertTrue(next_stage(self.workspace, "package", self.repo, self.base)["passed"])
        review.write_text(review_text(self.base).replace("пройдено", "неприменимо"), encoding="utf-8")
        result = next_stage(self.workspace, "package", self.repo, self.base)
        self.assertTrue(any("Автор отчёт не правит" in error for check in result["checks"] for error in check["errors"]))
        record_step(self.workspace, "J", review, self.repo, self.base)
        self.assertTrue(next_stage(self.workspace, "package", self.repo, self.base)["passed"])

    def test_migration_is_named_in_the_order_to_the_reviewer(self):
        (self.repo / "migrations").mkdir()
        (self.repo / "migrations" / "0002.py").write_text("x = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "migrations"], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-qm", "Migration"], cwd=self.repo, check=True)
        self.assertIn("таблицей «Код и схема базы»", next_action(self.workspace, "after-e", self.repo, self.base))
        review = self.workspace / "review.md"
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.repo, text=True).strip()
        review.write_text(review_text(head), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "В задаче миграция: migrations/0002.py"):
            record_step(self.workspace, "J", review, self.repo, self.base)

    def test_code_change_after_review_fails(self):
        for stage in ("init", "after-a", "after-e"):
            next_stage(self.workspace, stage, self.repo, self.base)
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.repo, text=True).strip()
        review = self.workspace / "review.md"
        review.write_text(review_text(head), encoding="utf-8")
        record_step(self.workspace, "J", review, self.repo, self.base)
        (self.repo / "main.py").write_text("print('after review')\n", encoding="utf-8")
        subprocess.run(["git", "add", "main.py"], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-qm", "After review"], cwd=self.repo, check=True)
        result = next_stage(self.workspace, "package", self.repo, self.base)
        self.assertTrue(any("повторная проверка" in error for check in result["checks"] for error in check["errors"]))

    def test_holes_marks_step_zero(self):
        record_holes(self.workspace)
        self.assertTrue((self.workspace / "runs" / "holes.txt").is_file())
        steps = json.loads((self.workspace / "steps.json").read_text(encoding="utf-8"))
        self.assertEqual("done", next(step for step in steps if step["step"] == "0")["status"])


if __name__ == "__main__":
    unittest.main()
