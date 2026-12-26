"""runbook.md: три части, заполненные строки и связь с тремя разделами карты."""
import sys
import tempfile
import unittest
from pathlib import Path

METHOD = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(METHOD / "checks"), str(METHOD / "scripts")]

from checks_core import RUNBOOK, RUNBOOK_SECTIONS, SECTIONS, check_project_map, check_runbook, missing_documents

TEMPLATE = (METHOD / "templates" / RUNBOOK).read_text(encoding="utf-8")
FILLED = "\n\n".join(f"## {SECTIONS[number - 1]}\n\n| Что | Как у вас | Откуда известно |\n|---|---|---|\n| Кто | Олег | сказал Саша, 2026-12-26 |\n| Копия | не известно | открытый вопрос, К-3 |" for number in RUNBOOK_SECTIONS)


class RunbookTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name) / "projects" / "demo"
        self.init = self.project / "tasks" / "init"
        self.init.mkdir(parents=True)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, text):
        (self.project / RUNBOOK).write_text(text, encoding="utf-8")

    def agents(self, status, mark="есть", place="—"):
        row = f"| {RUNBOOK} | {place} | {status} | — | нет |\n" if status else ""
        sections = "\n".join(f"| {number}. {name} | как | кто | видно | {mark} |" for number, name in enumerate(SECTIONS, 1))
        (self.project / "AGENTS.md").write_text(f"## Карта документов\n\n{row}\n## Карта проекта\n\n{sections}\n", encoding="utf-8")

    def about(self, errors):
        return [error for error in errors if RUNBOOK in error]

    def test_template_covers_three_sections_of_the_map(self):
        for number in RUNBOOK_SECTIONS:
            self.assertIn(f"\n## {SECTIONS[number - 1]}\n", TEMPLATE)

    def test_untouched_template_is_not_a_document(self):
        self.write(TEMPLATE)
        errors = check_runbook(self.init)
        for number in RUNBOOK_SECTIONS:
            self.assertTrue(any(f"«{SECTIONS[number - 1]}»: не заполнена" in error for error in errors))

    def test_open_question_is_an_answer_and_empty_cell_is_not(self):
        self.assertEqual([], check_runbook(self.init))
        self.write(FILLED)
        self.assertEqual([], check_runbook(self.init))
        self.write(FILLED.replace("| Кто | Олег |", "| Кто |  |", 1))
        self.assertEqual(1, len(check_runbook(self.init)))
        self.write(FILLED.replace("Олег", "psql -d shop < dump.sql"))
        self.assertEqual([], check_runbook(self.init))

    def test_every_part_is_required(self):
        self.write(FILLED.replace("## Наблюдение", "## Логи"))
        self.assertEqual([f"{RUNBOOK}: нет части «Наблюдение»"], check_runbook(self.init))

    def test_map_does_not_promise_what_is_not_written(self):
        self.agents("позже")
        errors = self.about(check_project_map(self.init))
        self.assertEqual(3, len(errors))
        self.agents("позже", "частично, нет отката")
        self.assertEqual([], self.about(check_project_map(self.init)))

    def test_created_file_must_exist(self):
        self.agents("создан")
        self.assertEqual({number: RUNBOOK for number in RUNBOOK_SECTIONS}, missing_documents(self.init))
        self.assertEqual(1, len(self.about(check_project_map(self.init))))
        self.agents("создан", place="https://wiki.example.test/ops")
        self.assertEqual({}, missing_documents(self.init))

    def test_projects_connected_earlier_have_no_row(self):
        self.agents("")
        self.assertEqual([], self.about(check_project_map(self.init)))


if __name__ == "__main__":
    unittest.main()
