"""Кто смотрит код: CODEOWNERS проекта, строка карты и честное «не смотрит никто»."""
import sys
import tempfile
import unittest
from pathlib import Path

METHOD = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(METHOD / "checks"), str(METHOD / "scripts")]

from orchestrator import next_action
from owners import check_reviewer, nobody_reviews, owners, owners_file, repositories


class OwnersTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.repo = Path(self.temp.name) / "repo"
        self.repo.mkdir()
        self.project = Path(self.temp.name) / "projects" / "demo"
        self.init = self.project / "tasks" / "init"
        self.init.mkdir(parents=True)

    def tearDown(self):
        self.temp.cleanup()

    def agents(self, who):
        (self.project / "AGENTS.md").write_text(
            "## Репозитории продукта\n\n| Репозиторий | Путь | Назначение |\n|---|---|---|\n"
            f"| api | `{self.repo}` | заказы |\n| web | <путь> | сайт |\n\n## Карта проекта\n\n| 6. Код и ревью | в ветках | {who} | по истории | частично |\n",
            encoding="utf-8",
        )

    def write(self, place, text="# владельцы\n* @pavel  # все файлы\n/docs/ @org/writers a.b@example.test\n"):
        path = self.repo / place
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_file_is_found_where_github_and_gitlab_look(self):
        self.agents("пишет Саша, смотрит Павел")
        self.assertEqual([self.repo], repositories(self.project))
        for place in ("CODEOWNERS", ".github/CODEOWNERS", "docs/CODEOWNERS", ".gitlab/CODEOWNERS"):
            with self.subTest(place=place):
                self.write(place)
                self.assertEqual(self.repo / place, owners_file(self.repo))
                self.assertEqual(["@pavel", "@org/writers", "a.b@example.test"], owners(self.project))
                (self.repo / place).unlink()
        self.write("CODEOWNERS.md")
        self.assertIsNone(owners_file(self.repo))

    def test_map_must_say_who_reviews(self):
        for who in ("не названо", "Саша", "пишет <имя>, смотрит <имя>"):
            with self.subTest(who=who):
                self.agents(who)
                self.assertIn("нет, кто смотрит код", check_reviewer(self.init)[0])
        self.agents("пишет Саша, смотрит Павел")
        self.assertEqual([], check_reviewer(self.init))
        self.agents("пишет Саша, не смотрит никто")
        self.assertEqual([], check_reviewer(self.init))
        self.agents("пишет Саша, смотрит любой другой из команды")
        self.assertEqual([], check_reviewer(self.init))
        self.assertFalse(nobody_reviews(self.init))

    def test_nobody_disputes_with_file(self):
        self.write("CODEOWNERS")
        self.agents("не названо")
        self.assertIn("@pavel", check_reviewer(self.init)[0])
        self.agents("пишет Саша, не смотрит никто")
        self.assertIn("есть CODEOWNERS", check_reviewer(self.init)[0])

    def test_person_hears_that_nobody_reviews(self):
        task = self.project / "tasks" / "cancel"
        self.agents("пишет Саша, не смотрит никто")
        self.assertTrue(nobody_reviews(task))
        self.assertIn("Ваш код никто не смотрит, решение о слиянии только за вами", next_action(task, "package"))
        self.agents("пишет Саша, смотрит Павел")
        self.assertNotIn("никто не смотрит", next_action(task, "package"))


if __name__ == "__main__":
    unittest.main()
