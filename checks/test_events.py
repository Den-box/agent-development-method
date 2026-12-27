"""События С1–С13: задача не идёт к человеку, пока не решено, что будет, когда что-то пойдёт не так."""
import json
import re
import shutil
import sys
import unittest
from pathlib import Path

METHOD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(METHOD / "checks"))
sys.path.insert(0, str(METHOD / "scripts"))

from checks_core import check_request
from events import RECORD, check_events, known, questions
from orchestrator import next_action
import test_tracking
from tracking import EVENTS, HEADERS, read_table

NEED = "| {} | {} | Если {}, то ошибок не больше | 0 | 0 | доля | закон, 152-ФЗ | тест | не проверено: теста нет |\n"
HEAD = "| ID | Где | Если… с чем, то для кого — что | Цель | Предел | Чем мерить | Откуда число | Проверка | Сейчас |\n|---|---|---|---|---|---|---|---|---|\n"


class EventsTest(unittest.TestCase):
    # Берём готовую сцену трекинга, но не наследуем её: иначе её тесты прошли бы дважды.
    for name in ("setUp", "tearDown", "run_command", "ok", "refuse", "answer", "dive", "state", "read_layer"):
        locals()[name] = getattr(test_tracking.TrackingTest, name)

    def ready(self, yes=(4,)):
        """Погружение и уровни закончены, осталось решить про функции."""
        self.dive()
        self.answer(yes=yes)
        self.ok("levels", self.task)
        for name in ("Стенд и приёмка", "Выкатка", "Наблюдение", "Сопровождение") if yes else ():
            self.ok("mark", self.task, name, "--skip", "не меняется: правка только в тексте ошибки")
        if yes:
            self.read_layer("Требования")

    def project_knows(self):
        (self.project / "spec.md").write_text(
            "## Качество: вся система\n\n" + HEAD + NEED.format("Н-1", "вся система", "чужой открывает не своё")
            + "\n## Функции\n\n### ФТ-1. Заказ\n\nОписание.\n\n" + HEAD + NEED.format("Н-2", "ФТ-1", "нажали дважды"), encoding="utf-8")
        (self.project / "nfr.md").write_text(
            "## Функции\n\n| Функция | Дало требование | Одинаково для всей системы | Не подходит и почему |\n|---|---|---|---|\n"
            "| ФТ-1. Заказ | С6 → Н-2; С5 → Н-9 | С7–С9 → Н-1 | С13 — внешних систем нет |\n", encoding="utf-8")

    def events(self):
        return {row[1]: row[2] for row in read_table(self.task / "task.md", EVENTS)}

    def test_questions_come_from_the_skill(self):
        self.assertEqual([f"С{number}" for number in range(1, 14)], list(questions()))

    def test_card_template_has_the_same_table(self):
        template = (METHOD / "templates" / "task.md").read_text(encoding="utf-8")
        self.assertIn("| " + " | ".join(HEADERS[EVENTS]) + " |", template)
        self.assertIn(f"\n- {RECORD}: <", template)

    def test_project_decisions_are_reused(self):
        self.project_knows()
        own, new = known(self.project, "ФТ-1"), known(self.project, "ФТ-10")
        self.assertEqual(("требование", "Если нажали дважды, то ошибок не больше 0", "Н-2"), own["С6"])
        self.assertEqual("не подходит", own["С13"][0])
        self.assertNotIn("С5", own, "ссылка на требование, которого нет, ничего не решает")
        self.assertEqual({"С7", "С8", "С9"}, set(new), "новой функции достаётся только общее правило")

    def test_empty_event_stops_the_message(self):
        self.project_knows()
        self.ready()
        self.assertIn("какие функции меняет задача", self.run_command("next", self.task, "--stage", "ask")[1])
        self.refuse("функцию начни с номера", "mark", self.task, "Меняет функции", "--result", "отмена")
        self.assertIn("- С6 Пришёл повтор. ", self.ok("mark", self.task, "Меняет функции", "--result", "ФТ-2. Отмена; ФТ-1. Заказ"))
        output = self.run_command("next", self.task, "--stage", "ask")[1]
        self.assertIn("ФТ-2. Отмена: не решено, что будет при С1, С2, С3, С4, С5, С6, С10, С11, С12, С13", output)
        self.assertIn("- С7 Чужой смотрит — общее правило: Если чужой открывает не своё, то ошибок не больше 0 (Н-1)", output)
        self.assertIn("- С6 Пришёл повтор — пусто. Нажал дважды", output)

    def test_found_need_becomes_a_criterion(self):
        self.ready()
        self.ok("mark", self.task, "Меняет функции", "--result", "ФТ-2. Отмена")
        self.ok("mark", self.task, "ФТ-2 С1-С5", "--skip", "проверка повтора")
        self.ok("mark", self.task, "ФТ-2 С7–С13", "--skip", "проверка повтора")
        self.refuse("на чём это основано", "mark", self.task, "ФТ-2 С6", "--result", "отвечаем «уже отменён»")
        self.ok("mark", self.task, "ФТ-2 С6", "--need", "Нажали дважды — что ответить?")
        self.assertIn("Задай человеку вопросы: Нажали дважды — что ответить?", self.ok("next", self.task, "--stage", "ask"))
        self.assertIn("ФТ-2 С6: ответ человека не записан", check_events(self.task, "after-a")[0])
        self.ok("mark", self.task, "ФТ-2 С6", "--result", "отвечаем «уже отменён»", "--where", "Саша, 2026-12-26")
        self.assertIn("нет критерия", check_events(self.task, "after-a")[0])
        self.assertIn("Внеси в «Готово, когда»", self.ok("next", self.task, "--stage", "ask"))
        (self.task / "requirements.json").write_text(json.dumps([{"id": "Т-1", "events": "ФТ-2 С6"}]), encoding="utf-8")
        self.assertEqual([], check_events(self.task, "after-a"))

    def found(self):
        self.ready()
        self.ok("mark", self.task, "Меняет функции", "--result", "ФТ-2. Отмена")
        self.ok("mark", self.task, "ФТ-2 С1-С13", "--skip", "проверка записи; учебная")
        self.ok("mark", self.task, "ФТ-2 С6", "--result", "отвечаем «уже отменён»", "--where", "Саша, 2026-12-26")

    def test_human_decides_what_goes_to_the_spec(self):
        self.found()
        self.assertIn("спроси человека, записать ли", check_events(self.task, "package")[0])
        self.assertIn("спроси человека, записать ли", next_action(self.task, "J"))
        self.refuse("с датой", "mark", self.task, "Найденное в спеку", "--result", "Саша")
        self.refuse("словами человека", "mark", self.task, "Найденное в спеку", "--skip", "Саша, 2026-12-26")
        self.ok("mark", self.task, "Найденное в спеку", "--skip", "«не надо, это временно», Саша, 2026-12-26")
        self.assertEqual([], check_events(self.task, "package"))
        self.assertIn("отвечаем «уже отменён»", (self.task / "task.md").read_text(encoding="utf-8"), "требование остаётся в карточке")

    def test_agreed_need_is_really_in_the_spec(self):
        self.found()
        self.ok("mark", self.task, "Найденное в спеку", "--result", "Саша, 2026-12-26")
        error = check_events(self.task, "package")[0]
        self.assertIn("С6 «отвечаем «уже отменён»»", error)
        row = next(line for line in error.splitlines() if line.startswith("| ФТ-2"))
        self.assertIn("| С6 → Н-<номер> |", row)
        shutil.copy(METHOD / "skills" / "nfr" / "assets" / "nfr.md", self.project / "nfr.md")
        journal = (self.project / "nfr.md").read_text(encoding="utf-8")
        journal = re.sub(r"(?m)^\| <ФТ-1.*$", lambda _: row.replace("<номер>", "3"), journal)
        (self.project / "nfr.md").write_text(journal, encoding="utf-8")
        (self.project / "spec.md").write_text("## Функции\n\n### ФТ-2. Отмена\n\n" + HEAD + NEED.format("Н-3", "ФТ-2", "нажали дважды"), encoding="utf-8")
        self.assertEqual(["Н-3: нет ссылки ни у одного признака в разделе «Полнота»"], check_events(self.task, "package"))
        (self.project / "nfr.md").write_text(journal.replace("| Безотказность | открытый вопрос |", "| Безотказность | Н-3 |"), encoding="utf-8")
        self.assertEqual([], check_events(self.task, "package"))
        self.assertEqual("требование", known(self.project, "ФТ-2")["С6"][0])

    def test_disabled_spec_is_not_asked_about(self):
        self.found()
        (self.project / "AGENTS.md").write_text("| spec.md | нет | отключён | — | — |\n", encoding="utf-8")
        self.assertEqual([], check_events(self.task, "package"))

    def test_event_mark_refuses_wrong_places(self):
        self.ready()
        self.ok("mark", self.task, "Меняет функции", "--result", "ФТ-2. Отмена")
        self.refuse("функции ФТ-7 нет", "mark", self.task, "ФТ-7 С6", "--skip", "нет")
        self.refuse("назови события С1–С13", "mark", self.task, "ФТ-2 С20", "--skip", "нет")
        self.refuse("в spec.md нет требования Н-8", "mark", self.task, "ФТ-2 С6", "--result", "общее", "--where", "Н-8")
        self.refuse("назови карточку", "mark", self.task, "ФТ-2 С6", "--skip", "открытый вопрос: потом")
        (self.project / "conflicts.md").write_text("## К-4. Повтор\n", encoding="utf-8")
        self.ok("mark", self.task, "ФТ-2 С6", "--skip", "открытый вопрос К-4: решит Саша")
        self.assertEqual("открытый вопрос", self.events()["С6"])

    def test_task_without_functions_needs_one_line(self):
        self.ready()
        self.ok("mark", self.task, "Меняет функции", "--skip", "только документация")
        self.assertIn("поведение меняется", check_events(self.task, "ask")[0])
        self.answer(yes=(8,))
        self.assertEqual([], check_events(self.task, "ask"))

    def test_small_bug_needs_event_and_test(self):
        self.ready(yes=())
        self.refuse("какой тест это сторожит", "mark", self.task, "Меняет функции", "--result", "С6, нажали дважды")
        self.ok("mark", self.task, "Меняет функции", "--result", "С6, нажали дважды", "--where", "test_order.py")
        self.assertEqual([], check_events(self.task, "ask"))
        self.answer(yes=(3,))
        self.assertIn("Одной строки хватает мелкому багу", check_events(self.task, "ask")[0])

    def test_one_answer_can_confirm_several_criteria(self):
        (self.task / "request.txt").write_text("Пусть покупатель отменяет заказ сам.\nДа, всё верно.", encoding="utf-8")
        rows = [("Т-1", "покупатель отменяет заказ сам"), ("Т-2", "всё верно"), ("Т-3", "всё верно"), ("Т-4", "этого не говорил")]
        (self.task / "requirements.json").write_text(json.dumps([{"id": name, "source": source, "criterion": "проверим"} for name, source in rows]), encoding="utf-8")
        self.assertEqual(["Т-4: источник не найден в запросе"], check_request(self.task, "after-a"))


if __name__ == "__main__":
    unittest.main()
