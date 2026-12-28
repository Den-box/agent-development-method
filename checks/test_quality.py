import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "nfr" / "scripts"))

from checks_core import SECTIONS, check_quality
from orchestrator import project_map
from test_check_nfr import journal, spec


def skipped(decision="записать, «пропустим», Саша, 2026-12-26", stage="качество"):
    return f"## К-1. Пропущен этап подключения: {stage}\n\nТип: дыра\nРешение: {decision}\n"


# Вопрос записан и задан: у ответа есть дата.
ASKED = "| В-1 | Что теряете, если пропал час данных? | Н-3 | спросил, ждёт, 2026-12-26 |"


class QualityStageTest(unittest.TestCase):
    """Прогон по качеству при подключении либо сделан, либо пропущен словами человека."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name) / "projects" / "demo"
        self.init = self.project / "tasks" / "init"
        self.init.mkdir(parents=True)
        rows = "\n".join(f"| {number}. {name} | правило | роль | результат | есть |" for number, name in enumerate(SECTIONS, 1))
        (self.project / "AGENTS.md").write_text(f"## Карта проекта\n\n{rows}\n", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def write(self, name, text):
        (self.project / name).write_text(text, encoding="utf-8")

    def whole(self):
        """Качество проверяют только в подробном разборе."""
        (self.init / "stages.json").write_text('[{"name": "подробный разбор", "status": "включён", "said": "разбери всё"}]', encoding="utf-8")

    def test_short_connection_does_not_need_quality(self):
        self.assertEqual([], check_quality(self.init))

    def test_forgotten_stage_stops_connection(self):
        self.whole()
        self.assertIn("Нет nfr.md", check_quality(self.init)[0])
        self.assertIn("КАЧЕСТВО: что система выдерживает, ещё не проверяли", project_map(self.project))

    def test_skip_needs_decision_and_date(self):
        self.whole()
        self.write("conflicts.md", skipped())
        self.assertEqual([], check_quality(self.init))
        for text in (skipped(decision="записать"), skipped(decision="ожидается"), skipped(stage="документы")):
            self.write("conflicts.md", text)
            self.assertTrue(check_quality(self.init), text)

    def test_full_run_connects_and_is_shown_on_map(self):
        self.write("nfr.md", journal(questions=ASKED))
        self.write("spec.md", spec())
        self.assertEqual([], check_quality(self.init))
        shown = project_map(self.project)
        self.assertIn("что система выдерживает, а что нет, 3 требования", shown)
        self.assertRegex(shown, r"(?m)^  Надёжность +- +1 +1$")
        self.assertNotIn("не закончен", shown)

    def test_question_must_reach_the_person(self):
        self.write("nfr.md", journal())
        self.write("spec.md", spec())
        self.assertIn("Вопрос В-1 записан, а человеку не задан", check_quality(self.init)[0])

    def test_unfinished_run_is_not_a_skip(self):
        self.write("conflicts.md", skipped())
        self.write("nfr.md", journal(signs={"21": ""}))
        self.write("spec.md", spec())
        self.assertIn("Подотчётность", check_quality(self.init)[0])
        self.assertIn("не закончен", project_map(self.project))


if __name__ == "__main__":
    unittest.main()
