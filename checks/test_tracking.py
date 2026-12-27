"""Трекинг: погружение, уровни, эпик и карта держатся на командах, а не на памяти модели."""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

METHOD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(METHOD / "checks"))
sys.path.insert(0, str(METHOD / "scripts"))

from checks_core import ABOUT, CARD_FIELDS, OLD_SECTIONS, SCALE_LAYERS, SECTIONS
from tracking import DIVE, FACTS, HEADERS, LEVELS, STATUSES, TASK_DIVE, check_levels, epic_progress, layers_report, next_mark, read_index, read_table, sections_for, table

LINK = "https://docs.example.test/page"
FOUND_AT = ("--elsewhere", "да, main.py", "--access", "да, main.py", "--refusal", "да, main.py", "--tests", "да, test.py", "--why", "да, README")


class TrackingTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name) / "projects" / "demo"
        self.tasks = self.project / "tasks"
        connected = self.tasks / "init" / "runs" / "init.json"
        connected.parent.mkdir(parents=True)
        connected.write_text(json.dumps({"passed": True}), encoding="utf-8")
        self.task = self.tasks / "cancel"
        self.ok("start", self.task, "--title", "Отмена заказа", "--request", "Пусть покупатель отменяет заказ сам.")

    def tearDown(self):
        self.temp.cleanup()

    def run_command(self, *args):
        result = subprocess.run([sys.executable, str(METHOD / "checks" / "run.py"), *map(str, args)], cwd=METHOD, capture_output=True)
        return result.returncode, (result.stdout + result.stderr).decode("utf-8", errors="replace")

    def ok(self, *args):
        code, output = self.run_command(*args)
        self.assertEqual(0, code, output)
        return output

    def refuse(self, text, *args):
        code, output = self.run_command(*args)
        self.assertNotEqual(0, code, output)
        self.assertIn(text, output)
        return output

    def state(self, name, task=None):
        path = (task or self.task) / "task.md"
        rows = (read_table(path, DIVE) or []) + (read_table(path, LEVELS) or [])
        return next(row for row in rows if row[0] == name)

    def answer(self, yes=(), task=None):
        answers = [{"question": n, "answer": "да" if n in yes else "нет", "evidence": "main.py"} for n in range(1, 9)]
        ((task or self.task) / "impact.json").write_text(json.dumps({"answers": answers, "files": ["main.py"]}, ensure_ascii=False), encoding="utf-8")

    def dive(self, task=None, research=True):
        task = task or self.task
        self.ok("holes", task)
        if self.state("Посмотрел проект", task)[1] == "не начато":
            self.ok("mark", task, "Посмотрел проект", "--result", "отмены нет", "--where", "main.py")
            self.ok("mark", task, "Таск или эпик", "--result", "таск: результат один")
        self.ok("mark", task, "Проверил запуском", "--result", "открывается чужой заказ", "--where", "GET /orders/2")
        self.ok("judge", task, "--solution", "Заказ по номеру", "--where", "main.py", *FOUND_AT)
        if research:
            self.ok("mark", task, "Ресерч", "--result", "нужна ссылка с ключом", "--where", LINK)

    def read_layer(self, name, task=None):
        """Слой разобран: ответа в документе нет, есть карточка, которая называет эту задачу."""
        task = task or self.task
        (task / "conflicts.md").write_text(f"## К-9. Чего не хватает\n\nНужно для {task.name}.\n", encoding="utf-8")
        return self.ok("mark", task, name, "--need", "есть: ничего; нет: контракт ручки; спросить: что ответить", "--where", "К-9")

    def split(self):
        self.ok("mark", self.task, "Посмотрел проект", "--result", "страницы и оплаты нет", "--where", "main.py")
        self.ok("mark", self.task, "Ресерч", "--skip", "части видны из проекта")
        return self.ok("epic", self.task, "--done", "покупатель отменил заказ сам", "--together", "весь путь, во второй части",
                       "--part", "check: Отмена с проверкой", "--part", "page: Страница; после check", "--part", "refund: Возврат денег")

    def agree(self):
        return self.ok("epic", self.task, "--agreed", "Саша, 2026-12-25")

    def finish(self, *names):
        """Часть прошла package: ручной статус после итога разрешён."""
        for name in names:
            path = self.tasks / name / "steps.json"
            steps = json.loads(path.read_text(encoding="utf-8"))
            for step in steps:
                if step["step"] == "Z":
                    step["status"] = "done"
            path.write_text(json.dumps(steps), encoding="utf-8")
            self.ok("status", self.tasks / name, "слита")

    # погружение

    def test_card_has_place_for_dive_from_the_first_minute(self):
        self.assertEqual(list(TASK_DIVE), [row[0] for row in read_table(self.task / "task.md", DIVE)])
        self.assertEqual({"не начато"}, {row[1] for row in read_table(self.task / "task.md", DIVE)})

    def test_human_is_not_told_before_dive_and_levels(self):
        output = self.refuse("человеку о задаче ещё не пиши", "next", self.task, "--stage", "ask")
        for name in TASK_DIVE:
            self.assertIn(f"не отмечено «{name}»", output)
        self.assertIn("нет уровней", output)
        self.dive()
        self.answer(yes=(3,))
        self.ok("levels", self.task)
        self.refuse("«Требования»: не записано, что нужно", "next", self.task, "--stage", "ask")

    def test_mark_without_place_is_a_guess(self):
        self.refuse("Без места отметка — догадка", "mark", self.task, "Посмотрел проект", "--result", "всё ясно")
        self.refuse("Без места отметка — догадка", "mark", self.task, "Посмотрел проект", "--result", "всё ясно", "--where", "<файл>")
        self.refuse("ровно одно", "mark", self.task, "Посмотрел проект", "--result", "<что есть>", "--where", "main.py")
        self.refuse("пропустить нельзя", "mark", self.task, "Посмотрел проект", "--skip", "некогда")
        self.refuse("в карточке нет строки", "mark", self.task, "Подумал", "--result", "да", "--where", "голова")
        self.assertEqual("не начато", self.state("Посмотрел проект")[1])

    def test_verdict_follows_facts_not_impression(self):
        def judge(*args):
            return self.ok("judge", self.task, "--solution", "Заказ по номеру", "--where", "main.py", *args)

        self.assertIn("Вывод: архитектурное", judge(*FOUND_AT))
        self.assertIn("Вывод: не уверен", judge(*FOUND_AT[:-1], "нет"))
        self.assertIn("Вывод: костыль, падает с 500", judge(*FOUND_AT[:-1], "нет", "--proof", "падает с 500"))
        self.assertEqual(1, len(read_table(self.task / "task.md", "Найденные решения")))
        self.refuse("Места нет — значит «нет»", "judge", self.task, "--solution", "Другое", "--where", "main.py", "--elsewhere", "да", *FOUND_AT[2:])
        self.refuse("начни ответ", "judge", self.task, "--solution", "Другое", "--where", "main.py", "--elsewhere", "кажется", *FOUND_AT[2:])
        self.refuse("ставится командой judge", "mark", self.task, "Оценил решения", "--result", "хорошее", "--where", "main.py")

    def test_research_is_mandatory_when_project_is_not_enough(self):
        self.dive(research=False)
        self.answer(yes=(6,))
        self.refuse("денег, доступа", "mark", self.task, "Ресерч", "--skip", "и так ясно")
        self.refuse("ссылка на первоисточник", "mark", self.task, "Ресерч", "--result", "я знаю", "--where", "по памяти")
        self.answer(yes=(2,))
        self.ok("mark", self.task, "Ресерч", "--skip", "есть хороший образец")
        self.ok("judge", self.task, "--solution", "Ещё одно", "--where", "main.py", *FOUND_AT[:-1], "нет")
        self.ok("levels", self.task)
        self.refuse("Ресерч обязателен: решение нельзя просто повторить: Ещё одно", "next", self.task, "--stage", "ask")
        self.ok("mark", self.task, "Ресерч", "--result", "проверить не смог: нет интернета", "--where", "WebSearch недоступен")
        self.assertNotIn("Ресерч", self.run_command("next", self.task, "--stage", "ask")[1])

    # уровни

    def test_levels_come_from_the_scale_table(self):
        scale = (METHOD / "skills" / "scale" / "SKILL.md").read_text(encoding="utf-8")
        for question in SCALE_LAYERS:
            self.assertRegex(scale, rf"(?m)^\s*\| {question}\. ")
            self.assertTrue(sections_for(question))
        self.assertEqual([1, 2], sections_for("1"))
        self.assertEqual([5, 9], sections_for("8"))
        self.assertIn(5, sections_for("6"), "риск требует technical-design")
        self.dive()
        self.answer(yes=(1, 3))
        self.ok("levels", self.task)
        states = {row[0]: row[1] for row in read_table(self.task / "task.md", LEVELS)}
        self.assertEqual(list(SECTIONS), list(states))
        self.assertEqual({"Бизнес", "Продукт", "Требования", "Код и ревью", "Сборка и тесты"}, {name for name, state in states.items() if state == "открыт"})
        self.assertEqual({"Экраны", "Архитектура"}, {name for name, state in states.items() if state == "не задевает"})
        self.assertEqual({"Стенд и приёмка", "Выкатка", "Наблюдение", "Сопровождение"}, {name for name, state in states.items() if state == "решить"})

    def test_small_bug_touches_code_and_tests_only(self):
        self.ok("holes", self.task)
        self.ok("mark", self.task, "Посмотрел проект", "--result", "проверки нет", "--where", "main.py")
        self.ok("mark", self.task, "Таск или эпик", "--result", "таск: одна правка")
        self.ok("mark", self.task, "Проверил запуском", "--result", "ошибка повторилась", "--where", "GET /orders/999")
        self.ok("judge", self.task, "--none", "main.py")
        self.ok("mark", self.task, "Ресерч", "--skip", "мелкая правка")
        self.answer()
        self.ok("levels", self.task)
        self.assertEqual(["Код и ревью", "Сборка и тесты"], [row[0] for row in read_table(self.task / "task.md", LEVELS) if row[1] == "открыт"])
        self.assertIn("мелкий баг — одной строкой", self.run_command("next", self.task, "--stage", "ask")[1])
        self.ok("mark", self.task, "Меняет функции", "--result", "С12, ввели чужой номер", "--where", "test_order.py")
        output = self.ok("next", self.task, "--stage", "ask")
        self.assertIn("одним коротким сообщением", output)
        self.assertEqual("анализ", read_index(self.project)[1][0]["Статус"])

    def test_card_with_old_level_names_goes_on(self):
        self.answer(yes=(3,))
        self.ok("levels", self.task)
        path = self.task / "task.md"
        text = path.read_text(encoding="utf-8")
        for old, new in OLD_SECTIONS.items():
            text = text.replace(f"| {new} |", f"| {old} |")
        path.write_text(text, encoding="utf-8")
        self.assertEqual("открыт", self.state("Требования")[1])
        self.ok("mark", self.task, "Системная аналитика", "--result", "правила записаны", "--where", "spec.md")
        self.assertEqual("закрыт", self.state("Требования")[1])
        self.assertNotIn("Системная аналитика", path.read_text(encoding="utf-8"))

    def test_levels_refuse_guessing_and_keep_work(self):
        self.refuse("нет ответа да/нет с доказательством на вопросы: 1, 2, 3, 4, 5, 6, 7, 8", "levels", self.task)
        self.answer(yes=(3,))
        self.ok("levels", self.task)
        self.ok("mark", self.task, "Требования", "--result", "правила записаны", "--where", "spec.md")
        self.answer(yes=(3, 5))
        output = self.run_command("next", self.task, "--stage", "ask")[1]
        self.assertIn("«Архитектура»: ответы на вопросы изменились", output)
        self.ok("levels", self.task)
        self.assertEqual("закрыт", self.state("Требования")[1])
        self.assertEqual("открыт", self.state("Архитектура")[1])

    def test_open_level_blocks_code(self):
        self.dive()
        self.answer(yes=(4,))
        self.ok("levels", self.task)
        for words in ("не нужно", "Не задевает.", "нет изменений", "не нужно для этой задачи", "наблюдение не требуется"):
            self.refuse("назови причину", "mark", self.task, "Наблюдение", "--skip", words)
        for name in ("Стенд и приёмка", "Выкатка", "Наблюдение", "Сопровождение"):
            self.ok("mark", self.task, name, "--skip", "не меняется: правка только в тексте ошибки")
        self.read_layer("Требования")
        self.ok("mark", self.task, "Меняет функции", "--result", "ФТ-3. Отмена заказа")
        self.ok("mark", self.task, "ФТ-3 С1-С13", "--skip", "проверяется только уровень")
        self.assertIn("Напиши".lower(), self.ok("next", self.task, "--stage", "ask", "--who", "Саша").lower())
        row = read_index(self.project)[1][0]
        self.assertEqual(("ждёт ответа", "Саша"), (row["Статус"], row["Кого ждём"]))
        card = self.task / "task.md"
        text = card.read_text(encoding="utf-8")
        for field in CARD_FIELDS:
            text = re.sub(rf"(?m)^- {re.escape(field)}:.*$", f"- {field}: нет", text)
        card.write_text(text, encoding="utf-8")
        output = self.run_command("next", self.task, "--stage", "after-a")[1]
        self.assertIn("«Требования» открыт: есть: ничего; нет: контракт ручки", output)
        self.assertIn("у «Решения человека» нет даты", output)

    # скилл слоя

    def test_touched_layer_is_read_without_asking_permission(self):
        self.dive()
        self.answer(yes=(3, 4))
        output = self.ok("levels", self.task)
        self.assertEqual(1, output.count("Скажи человеку сейчас"), "одно предупреждение на все слои")
        for words in (ABOUT[1], ABOUT[3], "какое-то время", "Ответа не жди"):
            self.assertIn(words, output)
        self.assertNotRegex(output.split("«Сначала")[1].split("»")[0], r"skills|\.md|минут")
        self.assertIn("сам выполни skills/product-analysis/SKILL.md в экспресс-режиме", output)
        self.assertIn("разрешения не спрашивай", output)

    def test_layer_without_trace_stops_the_message(self):
        self.answer(yes=(4,))
        self.ok("levels", self.task)
        name = "Требования"
        lack = lambda: next((error for error in check_levels(self.task, "ask") if f"«{name}»" in error), "")
        self.ok("mark", self.task, name, "--need", "контракт ручки", "--where", "Саша")
        self.assertIn("не видно, что в документе есть", lack())
        full = "есть: оформление; нет: отмены; спросить: до какого момента"
        self.ok("mark", self.task, name, "--need", full)
        self.assertIn("документ не назван", lack())
        (self.project / "conflicts.md").write_text("## К-1. Нет spec.md\n\nС подключения.\n", encoding="utf-8")
        self.ok("mark", self.task, name, "--need", full, "--where", "К-1")
        self.assertIn("в карточке «Нет spec.md» (К-1) не сказано, чего не хватает этой задаче: допиши и назови cancel", lack())
        self.ok("mark", self.task, name, "--need", "есть: ничего; нет: К-1, К-9; спросить: нечего", "--where", "К-1")
        self.assertIn("нет: «Нет spec.md» (К-1), К-9;", "\n".join(layers_report(self.task)))
        self.ok("mark", self.task, name, "--need", full, "--where", "К-1")
        (self.project / "conflicts.md").write_text("## К-1. Нет spec.md\n\nДля cancel не хватает правил отмены.\n", encoding="utf-8")
        self.assertEqual("", lack())
        (self.project / "spec.md").write_text("### ФТ-2. Отмена заказа\n", encoding="utf-8")
        self.ok("mark", self.task, name, "--need", full, "--where", "spec.md «Отмена заказа»")
        self.assertEqual("", lack())
        self.assertIn(f"- {name} — {full}", layers_report(self.task))

    def test_disabled_layer_and_small_bug_start_no_skill(self):
        self.answer(yes=(4,))
        (self.project / "AGENTS.md").write_text("| spec.md | нет | отключён | — | — |\n| Контракт | нет | отключён | — | — |\n", encoding="utf-8")
        self.assertNotIn("Скажи человеку сейчас", self.ok("levels", self.task))
        self.answer()
        self.assertNotIn("Скажи человеку сейчас", self.ok("levels", self.task))

    def close(self, where, name="Требования"):
        self.ok("mark", self.task, name, "--result", "отмена до передачи в доставку", "--where", where)
        return next((error for error in check_levels(self.task, "package") if f"«{name}»" in error), "")

    def test_closed_level_is_written_in_its_document(self):
        self.answer(yes=(4,))
        self.ok("levels", self.task)
        self.assertIn("документ не назван", self.close("Саша, 2026-12-26"))
        self.assertIn("файла spec.md нет", self.close("spec.md «Отмена заказа»"))
        (self.project / "spec.md").write_text("### ФТ-2. Отмена заказа\n\nДо передачи в доставку.\n", encoding="utf-8")
        self.assertIn("не названо место", self.close("spec.md"))
        self.assertIn("в spec.md нет «Возврат денег»", self.close("spec.md «Возврат денег»"))
        self.assertEqual("", self.close("spec.md «Отмена заказа»"))
        self.assertIn("документ не назван", self.close("product.md «Отмена заказа»"), "документ чужого слоя")
        self.assertIn("mark", self.close("Саша, 2026-12-26"))

    def test_refusal_and_open_question_replace_the_document(self):
        self.answer(yes=(4,))
        self.ok("levels", self.task)
        self.assertIn("документ не назван", self.close("не записывать"), "отказ без слов и даты — не отказ")
        self.assertEqual("", self.close("не записывать: «нам это не нужно», Саша, 2026-12-26"))
        self.assertIn("карточки К-5 нет", self.close("К-5"))
        (self.project / "conflicts.md").write_text("## К-5. Нет spec.md\n", encoding="utf-8")
        self.assertEqual("", self.close("К-5"))

    def test_disabled_and_foreign_documents_do_not_block(self):
        self.answer(yes=(4,))
        self.ok("levels", self.task)
        rows = "| spec.md | нет | {} | — | — |\n| Контракт | {} | {} | — | — |\n"
        (self.project / "AGENTS.md").write_text(rows.format("отключён", "нет", "отключён"), encoding="utf-8")
        self.assertEqual("", self.close("Саша, 2026-12-26"))
        (self.project / "AGENTS.md").write_text(rows.format("дыра", "репозиторий shop, api/openapi.yaml", "создан"), encoding="utf-8")
        self.assertEqual("", self.close("openapi.yaml, POST /orders/{id}/cancel"))
        self.assertIn("документ не назван", self.close("Саша, 2026-12-26"))

    def test_code_is_not_allowed_without_checked_dive(self):
        self.assertIn("ask: Разбор не проверен: сначала next --stage ask", self.run_command("next", self.task, "--stage", "after-a")[1])

    def test_failed_review_record_names_next_command(self):
        output = self.refuse("Файл доказательства не найден", "record-step", self.task, "J", self.task / "review.md")
        self.assertIn("Стоп: итог не собирай", output)
        self.assertIn("checks/run.py record-step", output)

    # эпик

    def test_epic_keeps_every_part_and_waits_for_consent(self):
        output = self.split()
        self.assertIn("Эпик создан: Отмена заказа\n1. Отмена с проверкой — в очереди\n2. Страница — в очереди\n3. Возврат денег — в очереди", output)
        self.assertIn("дождись согласия", output)
        self.refuse("человек ещё не согласился с этой частью", "start", self.tasks / "check", "--epic", "cancel")
        self.assertFalse((self.tasks / "check").exists())
        self.agree()
        self.refuse("нет части", "start", self.tasks / "other", "--epic", "cancel")
        self.ok("start", self.tasks / "check", "--epic", "cancel")
        self.assertEqual("готово", self.state("Таск или эпик", self.tasks / "check")[1])
        self.refuse("«Страница» идёт после «Отмена с проверкой», а ту человек ещё не принял: сейчас «анализ»", "start", self.tasks / "page", "--epic", "cancel")
        self.assertFalse((self.tasks / "page").exists())
        self.ok("status", self.tasks / "refund", "отложено", "--next", "решил Саша, 2026-12-25")
        self.assertIn("3. Возврат денег — отложено, решил Саша, 2026-12-25", self.ok("tasks", self.project))
        self.refuse("Это эпик", "next", self.task, "--stage", "ask")
        self.refuse("части ещё не готовы: Отмена с проверкой, Страница", "mark", self.task, "Все части вместе", "--result", "прошёл", "--where", "протокол")
        self.refuse("только после итога", "status", self.tasks / "check", "слита")
        self.refuse("эпик закрывает отметка", "status", self.task, "закрыта")
        self.finish("check")
        self.ok("start", self.tasks / "page", "--epic", "cancel")
        self.finish("page")
        for name in ("check", "page"):
            self.ok("status", self.tasks / name, "у разработчика")
        self.assertIn("принято 0 из 3, у вас на проверке 2", self.ok("tasks", self.project))
        self.refuse("человек ещё не принял: Отмена с проверкой, Страница", "mark", self.task, "Все части вместе", "--result", "прошёл", "--where", "протокол")
        self.ok("status", self.tasks / "check", "слита")
        self.ok("status", self.tasks / "page", "MR открыт")
        self.refuse("человек ещё не принял: Страница", "mark", self.task, "Все части вместе", "--result", "прошёл", "--where", "протокол")
        self.ok("status", self.tasks / "page", "слита")
        self.assertIn("Эпик закрыт", self.ok("mark", self.task, "Все части вместе", "--result", "прошёл путь", "--where", "протокол"))
        self.assertIn("Эпик: Отмена заказа — закрыт", self.ok("tasks", self.project))

    def test_dependent_part_waits_for_acceptance_and_free_one_does_not(self):
        self.split()
        self.agree()
        self.ok("start", self.tasks / "check", "--epic", "cancel")
        self.finish("check")
        self.ok("status", self.tasks / "check", "у разработчика")
        offered = epic_progress(self.tasks / "check")[0]
        self.assertIn("принято 0 из 3, у вас на проверке 1. Покажи список и спроси про следующую часть: «Возврат денег»", offered)
        self.refuse("Можно взять: Возврат денег", "start", self.tasks / "page", "--epic", "cancel")
        self.ok("start", self.tasks / "refund", "--epic", "cancel")
        self.finish("refund")
        held = epic_progress(self.tasks / "refund")[0]
        self.assertIn("Следующие части опираются на то, что у него на проверке: Страница", held)
        self.assertIn("tasks/check слита --who", held)
        self.refuse("которые можно взять сейчас, нет", "start", self.tasks / "page", "--epic", "cancel")
        self.ok("status", self.tasks / "check", "слита")
        self.assertIn("«Страница»", epic_progress(self.tasks / "check")[0])
        self.ok("start", self.tasks / "page", "--epic", "cancel")
        self.finish("page")
        self.assertIn("Пройди весь путь целиком", epic_progress(self.tasks / "page")[0])

    def test_part_waiting_for_a_postponed_one_is_shown_to_the_human(self):
        self.split()
        self.agree()
        self.ok("status", self.tasks / "check", "отложено", "--next", "решил Саша, 2026-12-26")
        self.ok("start", self.tasks / "refund", "--epic", "cancel")
        self.finish("refund")
        self.assertIn("Ждут отложенную часть: Страница. Спроси человека", epic_progress(self.tasks / "refund")[0])
        self.assertIn("покажи список командой tasks", next_mark(self.task))

    def test_part_added_later_needs_its_own_consent(self):
        self.split()
        self.assertIn("Согласие записано: Отмена с проверкой, Страница, Возврат денег", self.agree())
        output = self.ok("epic", self.task, "--part", "extra: Новая часть")
        self.assertIn("Ждут согласия: Новая часть", output)
        self.refuse("не согласился с этой частью", "start", self.tasks / "extra", "--epic", "cancel")
        self.ok("start", self.tasks / "check", "--epic", "cancel")
        self.refuse("с датой", "epic", self.task, "--agreed", "Саша не против")
        self.refuse("отдельно", "epic", self.task, "--part", "more: Ещё", "--agreed", "Саша, 2026-12-26")
        self.ok("epic", self.task, "--agreed", "Саша, 2026-12-26")
        self.ok("start", self.tasks / "extra", "--epic", "cancel")
        decision = next(line for line in (self.task / "task.md").read_text(encoding="utf-8").splitlines() if line.startswith("- Решения человека:"))
        self.assertIn("Саша, 2026-12-25 — Отмена с проверкой, Страница, Возврат денег; Саша, 2026-12-26 — Новая часть", decision)

    def test_epic_is_not_closed_without_ready_parts(self):
        self.split()
        self.agree()
        parts = ("check", "page", "refund")
        self.refuse("кто и когда это решил", "status", self.tasks / "check", "отложено")
        self.refuse("кто и когда это решил", "status", self.tasks / "check", "отложено", "--next", "потом")
        for part in parts:
            self.ok("status", self.tasks / part, "отложено", "--next", "решил Саша, 2026-12-26")
        self.refuse("ни одна часть не готова", "mark", self.task, "Все части вместе", "--result", "прошёл", "--where", "протокол")

    def test_canceled_epic_is_not_closed_and_not_hanging(self):
        self.split()
        self.agree()
        self.ok("start", self.tasks / "check", "--epic", "cancel")
        self.finish("check")
        self.refuse("почему, кто и когда", "status", self.task, "отменена")
        self.refuse("почему, кто и когда", "status", self.task, "отменена", "--next", "2026-12-26")
        self.refuse("готовое не отменяют", "status", self.tasks / "check", "отменена", "--next", "не нужна, Саша, 2026-12-26")
        self.ok("status", self.task, "отменена", "--next", "Ольга передумала, сказал Саша, 2026-12-26")
        shown = self.ok("tasks", self.project)
        self.assertIn("Эпик: Отмена заказа — отменён, Ольга передумала, сказал Саша, 2026-12-26", shown)
        self.assertIn("2. Страница — отменена, Ольга передумала", shown)
        self.assertNotIn("1. Отмена с проверкой — отменена", shown)

    def test_canceled_part_does_not_hold_the_epic(self):
        self.split()
        self.agree()
        self.ok("status", self.tasks / "check", "отменена", "--next", "есть готовая, Саша, 2026-12-26")
        self.assertIn("опиралась на «Отмена с проверкой», а ту отменили", self.ok("start", self.tasks / "page", "--epic", "cancel"))
        self.ok("start", self.tasks / "refund", "--epic", "cancel")
        self.finish("page", "refund")
        self.assertIn("принято 2 из 2, отменено 1", self.ok("tasks", self.project))
        self.assertIn("Эпик закрыт", self.ok("mark", self.task, "Все части вместе", "--result", "прошёл путь", "--where", "протокол"))

    def test_epic_needs_look_and_at_least_two_parts(self):
        arguments = ("--done", "готово", "--together", "путь")
        self.refuse("сначала отметь «Посмотрел проект»", "epic", self.task, *arguments, "--part", "a: А", "--part", "b: Б")
        self.ok("mark", self.task, "Посмотрел проект", "--result", "нет", "--where", "main.py")
        self.ok("mark", self.task, "Ресерч", "--skip", "части видны")
        self.refuse("не меньше двух частей", "epic", self.task, *arguments, "--part", "a: А")
        self.refuse("такой части выше в списке нет", "epic", self.task, *arguments, "--part", "a: А; после b", "--part", "b: Б")
        self.refuse("уже занято", "epic", self.task, *arguments, "--part", "a: А", "--part", "a: Б")
        self.assertNotIn("Эпик", (self.task / "task.md").read_text(encoding="utf-8").splitlines()[0])

    # список и карта

    def test_tasks_show_levels_of_the_part_in_work(self):
        self.split()
        self.agree()
        part = self.tasks / "check"
        self.ok("start", part, "--epic", "cancel")
        self.assertIn("☐ Проверил запуском", self.ok("tasks", self.project))
        self.answer(yes=(3,), task=part)
        self.ok("levels", part)
        self.ok("mark", part, "Требования", "--result", "правила записаны", "--where", "spec.md")
        output = self.ok("tasks", self.project)
        self.assertIn("Эпик: Отмена заказа — принято 0 из 3", output)
        self.assertIn("☑ Требования: правила записаны", output)
        self.assertIn("☐ Код и ревью", output)
        self.assertIn("2. Страница — в очереди, после части 1", output)
        self.assertNotIn("check", output)
        self.assertIn("check: Отмена с проверкой — анализ", self.ok("rules", self.project))

    def test_closed_level_changes_project_map(self):
        from tracking import on_stage

        rows = [[f"{number}. {name}", "—", "—", "—", "есть" if number == 5 else "открытый вопрос"] for number, name in enumerate(SECTIONS, 1)]
        agents = self.project / "AGENTS.md"
        agents.write_text("## Карта проекта\n\n" + table(("Раздел", "Как у вас", "Кто", "Как узнаёт", "Пометка"), rows) + "\n\n## Дальше\n", encoding="utf-8")
        self.answer(yes=(3, 5))
        self.ok("levels", self.task)
        self.ok("mark", self.task, "Требования", "--result", "правила отмены записаны", "--where", "spec.md")
        self.ok("mark", self.task, "Архитектура", "--result", "ключ в ссылке", "--where", "Саша, 2026-12-25")
        self.ok("mark", self.task, "Продукт", "--result", "открытый вопрос: возврат", "--where", "conflicts.md, К-3")
        notes = "\n".join(on_stage(self.task, "package"))
        self.assertIn("Требования: был «открытый вопрос», стало «частично, правила отмены записаны»", notes)
        self.assertNotIn("Продукт", notes)
        output = self.ok("map", self.project)
        self.assertRegex(output, rf"\[~\]  ТРЕБОВАНИЯ +{ABOUT[3]} +правила отмены записаны\n")
        self.assertRegex(output, rf"\[x\]  АРХИТЕКТУРА +{ABOUT[4]} +есть\n")
        self.assertRegex(output, rf"\[ \]  ПРОДУКТ +{ABOUT[1]} +не описано\n")
        self.assertIn("## Дальше", agents.read_text(encoding="utf-8"))

    def test_old_index_and_old_card_are_upgraded(self):
        index = self.tasks / "index.md"
        index.write_text("# Задачи\n\nПояснение.\n\n| Задача | Статус | Дата | Следующее действие |\n|---|---|---|---|\n| old: Старая | разработка | 2026-12-01 | код |\n", encoding="utf-8")
        old = self.tasks / "old"
        old.mkdir()
        (old / "task.md").write_text("# Задача old: Старая\n\n- Маршрут: мелочь\n", encoding="utf-8")
        self.ok("start", old, "--request", "Старая задача.")
        self.assertEqual("не начато", self.state("Посмотрел проект", old)[1])
        self.assertIn("- Маршрут: мелочь", (old / "task.md").read_text(encoding="utf-8"))
        self.ok("status", old, "разработка")
        row = read_index(self.project)[1][0]
        self.assertEqual(("разработка", "—"), (row["Статус"], row["Эпик"]))
        self.assertIn("Пояснение.", index.read_text(encoding="utf-8"))
        self.refuse("нет статуса", "status", old, "почти готово")

    # тексты и код говорят одно и то же

    def test_texts_match_commands(self):
        template = METHOD / "templates" / "task.md"
        self.assertEqual(list(TASK_DIVE), [row[0] for row in read_table(template, DIVE)])
        self.assertEqual(list(SECTIONS), [row[0] for row in read_table(template, LEVELS)])
        statuses = (METHOD / "templates" / "statuses.md").read_text(encoding="utf-8")
        self.assertEqual(list(STATUSES), re.findall(r"(?m)^\| ([^|]+?) \|", statuses)[1:])
        change = (METHOD / "pipelines" / "change.md").read_text(encoding="utf-8")
        self.assertEqual([f"А{number}" for number in range(1, 9)], re.findall(r"(?m)^### (А\d)\.", change))
        self.assertEqual(len(FACTS), len(re.findall(r"(?m)^\d\. .+\?$", change[change.index("### А4"):change.index("### А5")])))
        self.assertEqual(len(HEADERS[DIVE]), len(HEADERS[LEVELS]))

    def test_every_command_in_agents_exists(self):
        agents = (METHOD / "AGENTS.md").read_text(encoding="utf-8")
        names = set(re.findall(r"checks/run\.py ([a-z-]+)", agents))
        self.assertTrue({"start", "holes", "mark", "epic", "judge", "levels", "next", "record-step", "tasks", "status", "map", "rules"} <= names)
        for name in names:
            self.assertEqual(0, self.run_command(name, "--help")[0], name)


if __name__ == "__main__":
    unittest.main()
