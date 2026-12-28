"""Сквозная трассировка: номера, связь вверх, разрывы, строки «код» и «тест», проверка итога задачи."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

METHOD = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(METHOD / "checks"), str(METHOD / "scripts")]

from tracing import COLUMNS, KINDS, TEMPLATE, above, add, below, check_trace, gaps, identify, parents, read, show, show_of, sync

DOCUMENTS = {
    "vision.md": "| Ц-1 (решение) | Меньше пустых поездок |\n| М-1 (решение) | Отмены до курьера |\n",
    "product.md": "### С-1. Покупатель отменяет заказ\n### С-2. Покупатель смотрит заказ\n",
    "spec.md": "### ФТ-1. Отмена не позже часа\n### ФТ-2. Повтор не ошибка\n### ФТ-11. Другое\n| Н-1 | ФТ-1 | код не открыт |\n",
}


class TracingTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name) / "projects" / "demo"
        self.task = self.project / "tasks" / "cancel"
        (self.task / "tests").mkdir(parents=True)
        for name, text in DOCUMENTS.items():
            (self.project / name).write_text(text, encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def chain(self):
        add(self.project, "Ц-1", "Меньше пустых поездок")
        add(self.project, "М-1", "Отмены до курьера", "Ц-1")
        add(self.project, "С-1", "Покупатель отменяет заказ", "Ц-1")
        add(self.task, "ФТ-1", "Отмена не позже часа", "С-1")

    def adr(self):
        (self.project / "adr").mkdir()
        (self.project / "adr" / "0001-table.md").write_text("# ADR-0001: Отдельная таблица\n", encoding="utf-8")

    def criteria(self, *items):
        (self.task / "requirements.json").write_text(json.dumps([{"id": f"Т-{number}", "criterion": f"Критерий {number}", **item} for number, item in enumerate(items, 1)]), encoding="utf-8")

    def write_test(self, *names):
        (self.task / "tests" / "test_cancel.py").write_text("\n".join(f"def {name}(): pass" for name in names), encoding="utf-8")


class NumbersTest(TracingTest):
    def test_numbers_are_read_the_way_people_write_them(self):
        for written, expected in {"фт-01": "ФТ-1", "`ФТ-1`": "ФТ-1", "C-1": "С-1", "M-2": "М-2", "H-3": "Н-3", "ADR 1": "ADR-0001", "adr-0012": "ADR-0012", "Код  cancel": "код cancel"}.items():
            self.assertEqual(expected, identify(written), written)

    def test_events_criteria_and_cards_are_not_numbers_of_chain(self):
        for text in ("С6", "НФТ-1", "Т-1", "К-1", "код", ""):
            self.assertEqual("", identify(text), text)

    def test_template_has_the_columns_and_names_every_number(self):
        text = TEMPLATE.read_text(encoding="utf-8")
        self.assertIn(f"| {' | '.join(COLUMNS)} |", text)
        for name in tuple(KINDS)[:7]:
            self.assertRegex(text, rf"{name} — ")


class LinksTest(TracingTest):
    def refuse(self, part, *args, **kwargs):
        with self.assertRaises(ValueError) as caught:
            add(*args, **kwargs)
        self.assertIn(part, str(caught.exception))
        return str(caught.exception)

    def test_only_link_up_is_written_and_way_down_is_found(self):
        self.chain()
        rows = read(self.project)
        self.assertEqual("С-1", rows["ФТ-1"]["Откуда"])
        self.assertEqual("cancel", rows["ФТ-1"]["Задача"])
        self.assertEqual(["С-1", "Ц-1"], above(rows, "ФТ-1"))
        self.assertEqual({"М-1", "С-1", "ФТ-1"}, set(below(rows, "Ц-1")))

    def test_new_row_needs_parent_that_exists_and_stands_higher(self):
        self.refuse("скажи, откуда это взято", self.project, "С-1", "Отмена")
        text = self.refuse("С-1 в трассировке нет", self.project, "ФТ-1", "Отмена", "С-1")
        self.assertIn("--add 'С-1' --what", text)
        self.chain()
        self.refuse("не может стоять над", self.project, "С-2", "Просмотр", "ФТ-1")
        self.refuse("не может стоять над", self.project, "ФТ-2", "Повтор", "ФТ-1")
        self.refuse("не понимаю, откуда взято", self.project, "ФТ-2", "Повтор", "из головы")

    def test_goal_needs_no_parent_and_is_not_invented(self):
        self.assertEqual("—", add(self.project, "Ц-1", "Меньше пустых поездок")["Откуда"])
        self.refuse("сказать, почему", self.project, "С-1", "Отмена", "нет")
        self.assertEqual("нет: цель не назвали", add(self.project, "С-1", "Отмена", "нет: цель не назвали")["Откуда"])
        self.refuse("К-4 нет в conflicts.md", self.project, "С-2", "Просмотр", "нет: К-4")
        (self.project / "conflicts.md").write_text("# Дыры\n\n## К-4. Цель не названа\n\nСтатус: открыт\n", encoding="utf-8")
        self.assertEqual("нет: К-4", add(self.project, "С-2", "Просмотр", "нет: К-4")["Откуда"])

    def test_number_must_stand_in_our_document(self):
        self.chain()
        self.refuse("в spec.md нет номера ФТ-3", self.project, "ФТ-3", "Возврат", "С-1")
        (self.project / "spec.md").write_text("### ФТ-11. Другое\n", encoding="utf-8")
        self.refuse("в spec.md нет номера ФТ-1", self.project, "ФТ-1", where="spec.md")
        self.refuse("файла design.md в записях проекта нет", self.project, "Э-1", "Экран", "С-1")

    def test_team_document_is_not_changed_for_our_number(self):
        self.chain()
        add(self.project, "ФТ-3", "Возврат", "С-1", "https://wiki.example.test/refund")
        (self.project / "spec.md").write_text("# Документ ведёт команда\n\n- Где лежит: Notion\n", encoding="utf-8")
        add(self.project, "ФТ-4", "Скидка", "С-1", "spec.md")
        self.assertEqual("spec.md", read(self.project)["ФТ-4"]["Где"])

    def test_adr_is_found_by_number(self):
        self.chain()
        self.refuse("ADR-0001 в папке adr/ нет", self.project, "ADR-1", "Таблица", "ФТ-1")
        self.adr()
        self.assertEqual("adr/0001-table.md", add(self.project, "ADR-1", "Таблица", "ФТ-1")["Где"])

    def test_row_is_changed_in_place_and_text_around_stays(self):
        self.chain()
        path = self.project / "trace.md"
        path.write_text(path.read_text(encoding="utf-8") + "\nПриписка человека\n", encoding="utf-8")
        add(self.project, "ФТ-1", "Отмена не позже двух часов")
        text = path.read_text(encoding="utf-8")
        self.assertEqual(1, text.count("| ФТ-1 |"))
        self.assertIn("двух часов | С-1 | spec.md | cancel |", text)
        self.assertIn("Приписка человека", text)
        self.assertLess(text.index("| Ц-1 |"), text.index("| С-1 |"))


class TaskTest(TracingTest):
    def setUp(self):
        super().setUp()
        self.chain()
        self.write_test("test_hour")
        self.good = {"trace": "ФТ-1", "test": "tests/test_cancel.py::test_hour"}

    def errors(self, *items):
        self.criteria(*items)
        return check_trace(self.task)

    def test_every_criterion_names_requirement_or_reason(self):
        self.assertEqual([], self.errors(self.good, {"trace": "нет: возврат денег не входит"}))
        self.assertIn("не сказано, какое требование он проверяет", self.errors({"test": "tests/test_cancel.py::test_hour"})[0])
        self.assertIn("не сказано, какое требование", self.errors({"trace": "нет"})[0])

    def test_requirement_must_be_in_chain_up_to_goal(self):
        error = self.errors({**self.good, "trace": "ФТ-2"})[0]
        self.assertIn("ФТ-2 — нет в трассировке", error)
        self.assertIn(f"python3 checks/run.py trace {self.task} --add 'ФТ-2'", error)
        path = self.project / "trace.md"
        path.write_text(path.read_text(encoding="utf-8").replace("| Отмена не позже часа | С-1 |", "| Отмена не позже часа | — |"), encoding="utf-8")
        self.assertIn("ФТ-1 — не сказано, откуда взято", self.errors(self.good)[0])
        add(self.task, "ФТ-1", source="нет: просила Ольга, цель не назвала")
        self.assertEqual([], self.errors(self.good), "честное «нет» задачу не останавливает")

    def test_goal_itself_is_not_what_criterion_proves(self):
        self.assertIn("а не Ц-1", self.errors({**self.good, "trace": "Ц-1"})[0])

    def test_test_must_exist(self):
        self.assertIn("не назван тест", self.errors({"trace": "ФТ-1"})[0])
        for lost in ("tests/test_cancel.py::test_gone", "tests/none.py::test_hour", "test_hour", "tests/test_cancel.py"):
            self.assertIn("ни в репозитории, ни в папке задачи", self.errors({"trace": "ФТ-1", "test": lost})[0], lost)
        for fine in ("tests/test_cancel.py::test_hour[59]", "test_cancel.py::TestCancel::test_hour", ["tests/test_cancel.py::test_hour"]):
            self.assertEqual([], self.errors({"trace": "ФТ-1", "test": fine}), fine)
        self.assertIn("что увидел", self.errors({"trace": "ФТ-1", "test": "руками: ок"})[0])
        self.assertEqual([], self.errors({"trace": "ФТ-1", "test": "руками: отменил заказ через час, увидел отказ"}))

    def test_documentation_task_needs_no_test(self):
        (self.task / "evidence.json").write_text('{"change_type": "documentation"}', encoding="utf-8")
        self.assertEqual([], self.errors({"trace": "ФТ-1"}))

    def test_old_records_do_not_stop_the_task(self):
        self.assertIn("ФТ-11", str(gaps(self.project)))
        self.assertEqual([], self.errors(self.good))

    def repository(self):
        repo = Path(self.temp.name) / "repo"
        repo.mkdir()
        git = lambda *args: subprocess.run(["git", "-C", str(repo), "-c", "user.name=a", "-c", "user.email=a@example.test", *args], check=True, capture_output=True, text=True).stdout.strip()
        git("init", "-q")
        (repo / "main.py").write_text("1", encoding="utf-8")
        git("add", ".")
        git("commit", "-qm", "Начало")
        base = git("rev-parse", "HEAD")
        (repo / "cancel.py").write_text("2", encoding="utf-8")
        (repo / "test_unit.py").write_text("def test_unit(): pass", encoding="utf-8")
        git("add", ".")
        git("commit", "-qm", "Отмена")
        return repo, base, git("rev-parse", "--short=8", "HEAD"), git

    def test_code_and_tests_are_linked_by_command(self):
        repo, base, sha, git = self.repository()
        self.adr()
        add(self.task, "ADR-1", "Таблица", "ФТ-1")
        add(self.task, "ФТ-2", "Повтор не ошибка", "С-1")
        self.criteria(self.good, {"trace": "ФТ-2", "test": "test_unit.py::test_unit; tests/test_cancel.py::test_hour"}, {"trace": "ФТ-2", "test": "руками: нажал дважды, ответ тот же"}, {"trace": "нет: вне объёма"})
        for _ in range(2):
            sync(self.task, repo, base)
        rows = read(self.project)
        self.assertEqual("ФТ-1, ФТ-2, ADR-0001", rows["код cancel"]["Откуда"])
        self.assertEqual(f"{sha}; cancel.py, test_unit.py", rows["код cancel"]["Где"])
        self.assertEqual("ФТ-1, ФТ-2", rows["тест tests/test_cancel.py::test_hour"]["Откуда"])
        self.assertEqual("репозиторий проекта", rows["тест test_unit.py::test_unit"]["Где"])
        self.assertEqual(3, sum(name.startswith("тест ") for name in rows))
        self.assertNotIn("Требование, а теста нет", gaps(self.project))
        # Доработка: коммит другой, тест переименован — старая строка ушла, вторая не появилась.
        (repo / "test_unit.py").write_text("def test_other(): pass", encoding="utf-8")
        git("commit", "-qam", "Доработка")
        self.criteria(self.good, {"trace": "ФТ-2", "test": "test_unit.py::test_other"})
        sync(self.task, repo, base)
        rows = read(self.project)
        self.assertNotIn(sha, rows["код cancel"]["Где"])
        self.assertIn("тест test_unit.py::test_other", rows)
        self.assertNotIn("тест test_unit.py::test_unit", rows)

    def test_unknown_requirement_adds_nothing(self):
        before = (self.project / "trace.md").read_text(encoding="utf-8")
        self.criteria({**self.good, "trace": "ФТ-2"})
        sync(self.task)
        self.assertEqual(before, (self.project / "trace.md").read_text(encoding="utf-8"))

    def test_same_test_keeps_link_from_another_task(self):
        self.criteria(self.good)
        sync(self.task)
        add(self.project, "ФТ-2", "Повтор не ошибка", "С-1")
        other = self.project / "tasks" / "repeat"
        (other / "tests").mkdir(parents=True)
        (other / "tests" / "test_cancel.py").write_text("def test_hour(): pass", encoding="utf-8")
        (other / "requirements.json").write_text(json.dumps([{"id": "Т-1", "criterion": "Повтор", "trace": "ФТ-2", "test": "tests/test_cancel.py::test_hour"}]), encoding="utf-8")
        sync(other)
        self.assertEqual(["ФТ-1", "ФТ-2"], parents(read(self.project)["тест tests/test_cancel.py::test_hour"]["Откуда"]))


class ViewTest(TracingTest):
    def test_gaps_show_where_chain_breaks(self):
        self.chain()
        add(self.project, "С-2", "Покупатель смотрит заказ", "нет: цель не назвали")
        found = gaps(self.project)
        self.assertEqual(["М-1"], found["Метрику никто не смотрит"])
        self.assertEqual(["С-2"], found["Сценарий, а требования нет"])
        self.assertEqual(["ФТ-1"], found["Требование, а кода нет"])
        self.assertEqual(["ФТ-1"], found["Требование, а теста нет"])
        self.assertEqual(["С-2 (цель не назвали)"], found["Не сказано, зачем это нужно"])
        self.assertEqual(["ФТ-2", "ФТ-11", "Н-1"], found["Есть в spec.md, а связи нет"])
        self.assertNotIn("Цель, а метрики нет", found)

    def test_gaps_on_screen_keep_the_number(self):
        self.chain()
        add(self.project, "ФТ-2", "Повтор не ошибка", "нет: цель не назвали")
        path = self.project / "trace.md"
        path.write_text(path.read_text(encoding="utf-8").replace("| Отмена не позже часа | С-1 |", "| Отмена не позже часа | С-9 |"), encoding="utf-8")
        screen = show(self.project)
        self.assertIn("ФТ-2 (цель не назвали)", screen)
        self.assertIn("ФТ-1 → С-9", screen)

    def test_whole_chain_down_to_watching_has_no_gap(self):
        self.chain()
        for name, text in DOCUMENTS.items():
            (self.project / name).write_text("\n".join(line for line in text.splitlines() if not any(number in line for number in ("С-2", "ФТ-2", "ФТ-11", "Н-1"))), encoding="utf-8")
        (self.project / "runbook.md").write_text("# Эксплуатация\n", encoding="utf-8")
        add(self.task, "код cancel", "Отмена", "ФТ-1", "be05f02")
        add(self.task, "тест a.py::b", "Час", "ФТ-1", "репозиторий проекта")
        add(self.task, "наблюдение отмены", "Сколько отмен за день", "М-1")
        self.assertEqual({}, gaps(self.project))
        self.assertIn("РАЗРЫВОВ НЕТ", show(self.project))

    def test_screens_fit_terminal_and_cut_nothing(self):
        self.chain()
        long = "tests/deep/folder/with/many/parts/test_cancel.py::test_" + "very_long_name_" * 6
        add(self.task, f"тест {long}", "Очень длинный критерий " * 6, "ФТ-1", "репозиторий проекта")
        add(self.task, "код cancel", "Отмена", "ФТ-1", "be05f02; " + ", ".join(f"app/part_{number}/file.py" for number in range(12)))
        for text in (show(self.project), show_of(self.project, "ФТ-1"), show_of(self.project, "file.py")):
            self.assertLessEqual(max(map(len, text.splitlines())), 78)
            self.assertEqual([], [line for line in text.splitlines() if line != line.rstrip()])
        self.assertIn("app/part_11/file.py", show(self.project))
        self.assertIn(long.split("::")[1], "".join(line.split("  ↑")[0].strip() for line in show(self.project).splitlines()))

    def test_question_about_one_row_goes_both_ways(self):
        self.chain()
        self.write_test("test_hour")
        self.criteria({"trace": "ФТ-1", "test": "tests/test_cancel.py::test_hour"})
        sync(self.task)
        why, _, touched = show_of(self.project, "фт-1").partition("ЧТО ЗАДЕНЕТ")
        self.assertIn("Меньше пустых поездок", why)
        self.assertIn("test_hour", touched)
        self.assertNotIn("Меньше пустых поездок", touched)
        self.assertIn("Меньше пустых поездок", show_of(self.project, "test_hour"))
        self.assertIn("проверь по коду", show_of(self.project, "test_hour"))
        self.assertIn("проверь по коду", show_of(self.project, "ФТ-9"))
        self.assertIn("Это верх цепочки", show_of(self.project, "Ц-1"))

    def test_reason_instead_of_goal_is_shown(self):
        add(self.project, "С-1", "Отмена", "нет: цель не назвали")
        self.assertIn("выше связи нет, цель не назвали", show_of(self.project, "С-1"))

    def test_empty_project_says_how_to_begin(self):
        for name in DOCUMENTS:
            (self.project / name).unlink()
        self.assertIn("Связей ещё нет", show(self.project))


if __name__ == "__main__":
    unittest.main()
