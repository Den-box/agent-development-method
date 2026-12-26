"""ADR: значимое решение не проходит итог, пока не записано, кто его принял, когда и почему."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

METHOD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(METHOD / "checks"))
sys.path.insert(0, str(METHOD / "scripts"))

from adr import check_adr
from checks_core import SECTIONS
from tracking import HEADERS, LEVELS, table


class AdrTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name) / "projects" / "demo"
        self.task = self.project / "tasks" / "cancel"
        self.task.mkdir(parents=True)

    def tearDown(self):
        self.temp.cleanup()

    def plan(self, *decisions):
        """Раздел «Решение» берётся из шаблона: так тест заметит, если шаблон и проверка разойдутся."""
        template = (METHOD / "skills" / "technical-design" / "assets" / "change-plan.md").read_text(encoding="utf-8")
        block = re.search(r"(?ms)^## Решение.*?(?=^## )", template).group(0)
        text = "# План\n\n"
        for title, important, number in decisions:
            text += re.sub(r"(?m)^- ADR:.*$", f"- ADR: {number}", re.sub(r"(?m)^- Значимое:.*$", f"- Значимое: {important}", block)).replace("<что решили, одной фразой>", title)
        (self.task / "change-plan.md").write_text(text + "## Откат\n", encoding="utf-8")

    def adr(self, number, **changes):
        text = (METHOD / "templates" / "adr.md").read_text(encoding="utf-8").replace("NNNN", f"{number:04d}", 1)
        for field, value in {"Статус": "Принято", "Дата": "2026-12-26", "Утверждает": "Саша", **changes}.items():
            text = re.sub(rf"(?m)^- {field}:.*$", f"- {field}: {value}", text)
        text = text.replace("<Проблема, требования и ограничения. Почему решение нужно сейчас?>", "Два склада списывали один товар.")
        text = text.replace("<Один выбранный вариант и его границы.>", "Списываем условным обновлением.")
        (self.project / "adr").mkdir(exist_ok=True)
        (self.project / "adr" / f"{number:04d}-списание.md").write_text(text, encoding="utf-8")

    def problems(self):
        return "\n".join(check_adr(self.task))

    def test_accepted_adr_passes(self):
        self.plan(("Списание одним запросом", "да, меняются хранимые данные", "ADR-0003"))
        self.adr(3)
        self.assertEqual("", self.problems())

    def test_important_decision_without_adr_fails(self):
        self.plan(("Списание одним запросом", "да, меняются хранимые данные", "<номер>"))
        self.assertIn("«Списание одним запросом» значимое, а ADR к нему нет", self.problems())
        self.plan(("Списание одним запросом", "да, меняются хранимые данные", "ADR-0003"))
        self.assertIn("ADR к нему нет", self.problems(), "номер без файла — не ADR")

    def test_draft_is_not_a_decision(self):
        self.plan(("Списание одним запросом", "да, дорого вернуть", "ADR-0003"))
        for field, value, lack in (("Статус", "Предложено", "«Принято»"), ("Утверждает", "<человек>", "кто утвердил"), ("Дата", "", "даты")):
            with self.subTest(field=field):
                self.adr(3, **{field: value})
                self.assertIn(lack, self.problems())
        (self.project / "adr" / "0003-списание.md").write_text((METHOD / "templates" / "adr.md").read_text(encoding="utf-8").replace("NNNN", "0003", 1), encoding="utf-8")
        self.assertIn("раздела «Контекст», раздела «Решение»", self.problems())

    def test_every_important_decision_has_its_own_adr(self):
        self.plan(("Списание", "да, данные", "ADR-0003"), ("Очередь писем", "да, новый сервис", "ADR-0003"))
        self.adr(3)
        self.assertIn("У каждого значимого решения свой ADR", self.problems())
        self.plan(("Списание", "да, данные", "ADR-0003"), ("Имя поля", "нет, повторяет образец", ""))
        self.assertEqual("", self.problems())

    def test_agent_has_to_answer_whether_it_is_important(self):
        self.plan(("Списание", "<да или нет>", ""))
        self.assertIn("ответь «да» или «нет»", self.problems())

    def test_plan_is_expected_only_when_a_decision_was_there(self):
        self.assertEqual("", self.problems(), "мелкой правке план не нужен")
        (self.task / "impact.json").write_text(json.dumps({"answers": [{"question": "4", "answer": "да", "evidence": "api"}]}), encoding="utf-8")
        self.assertIn("нет change-plan.md", self.problems())
        (self.task / "impact.json").unlink()
        rows = [[name, "закрыт" if name == "Архитектура" else "не задевает", "решено", "—"] for name in SECTIONS]
        (self.task / "task.md").write_text(f"## {LEVELS}\n\n{table(HEADERS[LEVELS], rows)}\n", encoding="utf-8")
        self.assertIn("нет change-plan.md", self.problems())

    def test_company_keeps_its_own_adr(self):
        self.plan(("Списание", "да, данные", "docs/decisions/0012.md"))
        (self.project / "AGENTS.md").write_text("| ADR | adr/ рядом с architecture.md | создан | — | — |\n", encoding="utf-8")
        self.assertIn("ADR к нему нет", self.problems())
        (self.project / "AGENTS.md").write_text("| ADR | репозиторий shop, docs/decisions/ | создан | — | — |\n", encoding="utf-8")
        self.assertEqual("", self.problems())


if __name__ == "__main__":
    unittest.main()
