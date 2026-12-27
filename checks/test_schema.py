import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "checks"), str(ROOT / "scripts")]

from schema import ANSWERS, HEADING, NEW_ON_OLD, OLD_ON_NEW, ORDERS, SAME, TEMPLATE, check_schema, for_human, migrations


class SchemaTest(unittest.TestCase):
    """Новый код на старой схеме и старый на новой: оба запуска названы и порядку на проде не противоречат."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name) / "projects" / "shop"
        self.workspace, self.repo = self.project / "tasks" / "cancel", Path(temp.name) / "repo"
        self.workspace.mkdir(parents=True)
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.email", "dev@example.test")
        self.git("config", "user.name", "Developer")
        self.base = self.commit("scripts/deploy.sh", "git pull && restart && migrate\n")

    def git(self, *arguments):
        return subprocess.run(["git", "-C", str(self.repo), *arguments], check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, name, text="x\n"):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        self.git("add", "--", name)
        self.git("commit", "-qm", "Change")
        return self.git("rev-parse", "HEAD")

    def review(self, order="сначала код — scripts/deploy.sh:1", new="работает", old="работает", seen="GET /orders/1 → 200"):
        rows = f"| Сочетание | Ответ | Что запускал и что вышло |\n|---|---|---|\n| {NEW_ON_OLD} | {new} | {seen} |\n| {OLD_ON_NEW} | {old} | {seen} |\n"
        (self.workspace / "review.md").write_text(f"abc1234 — проверка\n\n## {HEADING}\n\n- Порядок на проде: {order}\n\n{rows}\n## Дальше\n", encoding="utf-8")
        return check_schema(self.workspace, self.repo, self.base)

    def test_migration_is_seen_in_different_stacks(self):
        for name in (
            "migrations/versions/0002_cancel.py", "db/migrate/20261227_add_cancel.rb", "prisma/migrations/2_cancel/migration.sql", "src/main/resources/db/migration/V2__cancel.sql",
            "Migrations/20261227_Cancel.cs", "alembic/versions/0002.py", "prisma/schema.prisma", "db/changelog/2.xml",
        ):
            self.base = self.git("rev-parse", "HEAD")
            self.commit(name)
            self.assertEqual([name], migrations(self.repo, self.base))
        self.base = self.git("rev-parse", "HEAD")
        self.commit("sql/cancel.sql", "ALTER TABLE orders ADD COLUMN reason text;\n")
        self.assertEqual(["sql/cancel.sql"], migrations(self.repo, self.base))

    def test_other_files_are_not_migrations(self):
        for name, text in (("main.py", "x"), ("migrations/README.md", "x"), ("migrations/__init__.py", "x"), ("sql/report.sql", "SELECT * FROM orders;"), ("docs/schema.md", "ALTER TABLE")):
            self.commit(name, text)
        self.assertEqual([], migrations(self.repo, self.base))
        (self.workspace / "review.md").write_text("abc1234 — проверка\n", encoding="utf-8")
        self.assertEqual([], check_schema(self.workspace, self.repo, self.base))

    def test_report_without_section_is_refused(self):
        self.commit("migrations/0002.py")
        (self.workspace / "review.md").write_text("abc1234 — проверка\n\nМиграция хорошая.\n", encoding="utf-8")
        error, = check_schema(self.workspace, self.repo, self.base)
        self.assertIn("migrations/0002.py", error)
        self.assertIn(TEMPLATE, error)

    def test_copied_template_is_not_an_answer(self):
        self.commit("migrations/0002.py")
        (self.workspace / "review.md").write_text((ROOT / TEMPLATE).read_text(encoding="utf-8"), encoding="utf-8")
        self.assertEqual(3, len(check_schema(self.workspace, self.repo, self.base)))

    def test_what_happens_in_production_must_work(self):
        self.commit("migrations/0002.py")
        self.assertEqual([], self.review())
        for order, new, old, broken in (
            ("сначала код", "падает", "работает", NEW_ON_OLD), ("сначала миграция", "работает", "падает", OLD_ON_NEW),
            ("одновременно", "падает", "работает", NEW_ON_OLD), ("одновременно", "работает", "падает", OLD_ON_NEW),
        ):
            error, = self.review(f"{order} — scripts/deploy.sh", new, old)
            self.assertIn(f"«{broken}» — падает, а на проде так и будет: {order}", error)
        self.assertEqual([], self.review("сначала миграция — scripts/deploy.sh", new="падает"))
        self.assertEqual("", for_human(self.workspace))
        self.assertEqual([], self.review("сначала код — scripts/deploy.sh", old="падает"))
        self.assertIn("вернуть только код нельзя", for_human(self.workspace))

    def test_order_from_author_note_is_not_a_proof(self):
        self.commit("migrations/0002.py")
        (self.workspace / "release-plan.md").write_text("сначала миграция", encoding="utf-8")
        for source in ("", " — так в записке", " — release-plan.md", " — projects/shop/tasks/cancel/release-plan.md", " — tasks/cancel/release-plan.md", " — нет/такого.sh"):
            self.assertIn("ничем не подтверждён", self.review(f"сначала миграция{source}")[0], source)
        (self.project / "runbook.md").write_text("порядок", encoding="utf-8")
        for source in ("runbook.md «Выкатка»", "«сперва миграция», Игорь, 2026-12-27"):
            self.assertEqual([], self.review(f"сначала миграция — {source}"), source)
        self.assertIn("не сказано, что на проде раньше", self.review("как обычно")[0])

    def test_every_answer_has_what_was_run_or_why_not(self):
        self.commit("migrations/0002.py")
        self.assertEqual(2, len(self.review(new="вроде ок", old="да")))
        self.assertIn("что запускал и что вышло", self.review(seen="—")[0])
        self.assertIn("почему", self.review(new="не проверено", old="не проверено", seen="<почему>")[0])
        self.assertEqual([], self.review(new="не проверено", seen="базу поднять не на чем"))
        self.assertIn("Не проверено запуском: новый код на старой схеме", for_human(self.workspace))

    def test_file_that_does_not_change_schema_needs_only_a_reason(self):
        self.commit("migrations/0002.py")
        self.assertIn("напиши почему", self.review(SAME)[0])
        self.assertEqual([], self.review(f"{SAME}: переносит только данные", new="", old=""))

    def test_texts_name_the_same_words(self):
        template = (ROOT / TEMPLATE).read_text(encoding="utf-8")
        for word in (*ORDERS, *ANSWERS, SAME, NEW_ON_OLD, OLD_ON_NEW, f"## {HEADING}"):
            self.assertIn(word, template)
        skill = (ROOT / "skills" / "review-and-accept" / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(re.search(r"(?m)^### Миграция в задаче$", skill))
        self.assertIn(HEADING, skill)


if __name__ == "__main__":
    unittest.main()
