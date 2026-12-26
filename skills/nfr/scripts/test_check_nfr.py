import contextlib
import io
import re
import tempfile
import unittest
from pathlib import Path

import check_nfr as c

SKILL = Path(__file__).resolve().parents[1]
FULL = "| ФТ-1. Запись на приём | С6 → Н-1; С8, С9 → Н-2 | С1–С5, С7, С10, С11 → Н-3 | С12 — полей ввода нет; С13 — внешних систем нет |"
NEEDS = [
    "| Н-1 | ФТ-1 | Если человек нажал дважды, то для него дублей не больше | 0 | 0 | доля операций с дублем, RMa-3 | предложение, подтвердила Анна, 2026-12-26 | тест двойной отправки | не выполнено: второй запрос создаёт вторую запись, app/visits.py:40 |",
    "| Н-2 | ФТ-1 | Если чужой меняет запись, то успешных попыток не больше | 0 | 0 | SIn-1 | закон, 152-ФЗ, ст. 19 | тест от чужого | выполнено: tests/test_rights.py |",
    "| Н-3 | вся система | Если погиб сервер, то для клиники потеряно данных не больше | [?] | [?] | RRe-2 | вопрос В-1 | учение | не проверено: копий нет |",
]


def spec(needs=NEEDS, limits=None):
    text = (SKILL / "assets" / "spec-quality.md").read_text(encoding="utf-8")
    text = re.sub(r"(?m)^\| Н-1 \|.*$", lambda _: needs[2], text)
    text = re.sub(r"(?m)^\| Н-2 \| <.*$", lambda _: "\n".join(needs[:2]), text)
    return re.sub(r"(?m)^\| Р-1 .*\n\| Р-2 .*$", lambda _: limits or "| Р-1 | Бюджет в месяц | 15 тыс. ₽ | Анна, 2026-12-26 |\n| Р-2 | Законы | 152-ФЗ | Анна, 2026-12-26 |", text)


def journal(function=FULL, system="не нужно: к системе не относится, проверено", signs=None,
            questions="| В-1 | Что теряете, если пропал час данных? | Н-3 | ждёт |", conflicts="| нет | — | проверено 2026-12-26 |"):
    text = (SKILL / "assets" / "nfr.md").read_text(encoding="utf-8")
    text = re.sub(r"(?m)^\| <ФТ-1.*$", lambda _: function, text)
    text = re.sub(r"(?m)^(\| С\d+ \|.*\|) открытый вопрос \|$", lambda m: f"{m[1]} {system} |", text)
    signs = {"14": "Н-1", "19": "Н-2", "17": "Н-3", **(signs or {})}
    text = re.sub(r"(?m)^(\| (\d+) \|.*\|) открытый вопрос \|$", lambda m: f"{m[1]} {signs.get(m[2], 'не нужно: этой системе не подходит, проверено')} |", text)
    text = re.sub(r"(?m)^\| В-1 \|.*$", lambda _: questions, text)
    return re.sub(r"(?m)^\| <Н-1 и Н-2.*$", lambda _: conflicts, text)


class JournalTests(unittest.TestCase):
    def errors(self, only=None, **changes):
        written = {name: changes.pop(name) for name in ("needs", "limits") if name in changes}
        return c.check(journal(**changes), spec(**written), only)[0]

    def assertProblem(self, fragment, **changes):
        errors = self.errors(**changes)
        self.assertTrue(any(fragment in error for error in errors), f"нет «{fragment}» в {errors}")

    def test_full_journal_passes_and_counts(self):
        errors, summary = c.check(journal(), spec())
        self.assertEqual([], errors)
        self.assertIn("- Надёжность: требования записаны по 2 из 2 нужных признаков; держится 0, не держится 1, не проверено 1", summary)
        self.assertIn("- Безопасность (физическая): не нужно", summary)
        self.assertIn("Всего требований 3: держится 1, не держится 1, не проверено 1", summary)

    def test_empty_template_fails_everywhere(self):
        errors = c.check(*((SKILL / "assets" / name).read_text(encoding="utf-8") for name in ("nfr.md", "spec-quality.md")))[0]
        self.assertEqual(37, sum(error.startswith("Признак ") for error in errors))
        self.assertEqual(23, sum(bool(re.match(r"С\d+ ", error)) for error in errors))

    def test_missed_event_is_named(self):
        self.assertProblem("пропущены события С6", function=FULL.replace("С6 → Н-1; ", ""))

    def test_refused_event_needs_reason(self):
        self.assertProblem("нет причины", function=FULL.replace("С12 — полей ввода нет", "С12"))

    def test_event_cannot_be_both(self):
        self.assertProblem("и подходит, и не подходит", function=FULL.replace("С12 —", "С6, С12 —"))

    def test_latin_c_is_accepted(self):
        self.assertEqual([], self.errors(function=FULL.replace("С", "C")))

    def test_empty_sign_and_removed_sign_fail(self):
        self.assertProblem("Признак 21 «Подотчётность»: нет итога", signs={"21": ""})
        text = re.sub(r"(?m)^\| 21 \|.*\n", "", journal())
        self.assertIn("Признак 21 «Подотчётность» пропущен", c.check(text, spec())[0])

    def test_decision_needs_person_and_date(self):
        self.assertProblem("решение без человека", signs={"21": "не нужно: решили позже"})
        self.assertEqual([], self.errors(signs={"21": "не нужно: решила Анна, 2026-12-26, журнал в этом выпуске не делаем"}))

    def test_free_text_outcome_is_refused(self):
        self.assertProblem("не понят", signs={"21": "неприменимо"})

    def test_question_is_counted_in_its_group(self):
        errors, summary = c.check(journal(signs={"15": "открытый вопрос В-1"}), spec())
        self.assertEqual([], errors)
        self.assertTrue(any(line.startswith("- Надёжность") and "ждёт ответа 1" in line for line in summary))

    def test_unknown_references_fail(self):
        self.assertProblem("требования Н-9 нет", signs={"21": "Н-9"})
        self.assertProblem("вопроса В-9 нет", signs={"21": "открытый вопрос В-9"})

    def test_need_without_sign_fails(self):
        self.assertProblem("Н-2: нет ссылки", signs={"19": "не нужно: проверено"})
        self.assertProblem("Н-2: нет ссылки", only=["ФТ-1"], signs={"19": "открытый вопрос"})

    def test_open_row_is_not_done(self):
        self.assertProblem("ещё не разобран", signs={"21": "открытый вопрос"})
        self.assertProblem("нет причины", signs={"21": "не нужно"})

    def test_sign_can_have_general_and_own_need(self):
        self.assertEqual([], self.errors(signs={"19": "Н-2, Н-3"}))

    def test_shared_event_names_its_rule(self):
        self.assertProblem("не назван номер требования", function=FULL.replace("С11 → Н-3", "С11"))

    def test_need_stands_next_to_its_function(self):
        written = spec()
        self.assertLess(written.index("### ФТ-1."), written.index("| Н-1 |"))
        moved = written.replace("## Функции\n", "").replace("### ФТ-1.", "## Запись\n\n### ФТ-1.")
        self.assertEqual([], c.check(journal(), moved)[0], "важно место рядом с функцией, а не название раздела")

    def test_number_needs_real_source(self):
        self.assertProblem("источник числа", needs=[NEEDS[0].replace("предложение, подтвердила Анна, 2026-12-26", "обычно так делают"), *NEEDS[1:]])
        self.assertProblem("никем не подтверждено", needs=[NEEDS[0].replace(", подтвердила Анна, 2026-12-26", ""), *NEEDS[1:]])

    def test_words_instead_of_number_fail(self):
        self.assertProblem("нет числа", needs=[NEEDS[0].replace("| 0 | 0 |", "| быстро | быстро |"), *NEEDS[1:]])

    def test_unknown_number_needs_question(self):
        self.assertProblem("Н-3: число неизвестно", questions="| В-1 | Что теряете? | Н-1 | ждёт |")

    def test_extra_question_fails(self):
        self.assertProblem("не видно, что закрывает", questions="| В-1 | Что теряете? | Н-3 | ждёт |\n| В-2 | Нравится ли цвет? | общее | ждёт |")

    def test_now_needs_proof(self):
        self.assertProblem("без доказательства", needs=[NEEDS[0], NEEDS[1].replace("выполнено: tests/test_rights.py", "выполнено:"), NEEDS[2]])
        self.assertProblem("«Сейчас» начни", needs=[NEEDS[0], NEEDS[1].replace("выполнено: tests/test_rights.py", "всё хорошо"), NEEDS[2]])

    def test_budget_is_always_asked(self):
        self.assertProblem("нет бюджета", limits="| Р-2 | Законы | 152-ФЗ | Анна, 2026-12-26 |")

    def test_conflicts_must_be_considered(self):
        self.assertProblem("Споры требований", conflicts="| <...> | <...> | <...> |")

    def test_only_checks_named_function(self):
        second = FULL.replace("ФТ-1. Запись", "ФТ-11. Отмена").replace("С6 → Н-1; ", "")
        text = journal(function=f"{FULL}\n{second}", system="открытый вопрос")
        self.assertEqual([], c.check(text, spec(), ["ФТ-1"])[0])
        self.assertTrue(any("ФТ-11" in error and "С6" in error for error in c.check(text, spec(), ["ФТ-11"])[0]))
        self.assertTrue(any("нет в разделе" in error for error in c.check(text, spec(), ["ФТ-7"])[0]))

    def test_command_exit_codes(self):
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()) as output:
            path = Path(folder) / "nfr.md"
            self.assertEqual(2, c.main([str(path)]))
            path.write_text(journal(), encoding="utf-8")
            self.assertEqual(1, c.main([str(path)]), "без spec.md требований нет")
            path.with_name("spec.md").write_text(spec(), encoding="utf-8")
            self.assertEqual(0, c.main([str(path)]))
            path.write_text(journal(signs={"21": ""}), encoding="utf-8")
            self.assertEqual(1, c.main([str(path)]))
        self.assertIn("Прогон полный", output.getvalue())


class OverviewTests(unittest.TestCase):
    """Числа для карты проекта совпадают с итогом проверки."""

    def overview(self, **changes):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "nfr.md"
            path.write_text(journal(**changes), encoding="utf-8")
            path.with_name("spec.md").write_text(spec(), encoding="utf-8")
            return c.overview(path)

    def test_numbers_by_group(self):
        found = self.overview(signs={"15": "открытый вопрос В-1", "21": ""})
        groups = {group["name"]: group for group in found["groups"]}
        self.assertEqual(3, len(found["needs"]))
        self.assertEqual((0, 1, 1, 1), tuple(groups["Надёжность"][name] for name in ("held", "broken", "unknown", "waiting")))
        self.assertEqual((1, 0, 0, 1), tuple(groups["Защищённость"][name] for name in ("held", "broken", "unknown", "left")))
        self.assertEqual(groups["Безопасность (физическая)"]["signs"], groups["Безопасность (физическая)"]["refused"])

    def test_only_unanswered_questions_wait(self):
        self.assertEqual(["Что теряете, если пропал час данных?"], self.overview()["asked"])
        self.assertEqual([], self.overview(questions="| В-1 | Что теряете? | Н-3 | Саша, 2026-12-26: ничего |")["asked"])


class ReferenceTests(unittest.TestCase):
    """Список признаков и событий записан в справочнике и в шаблоне: они не должны разойтись."""

    def test_signs_match_template(self):
        text = (SKILL / "references" / "quality-model.md").read_text(encoding="utf-8")
        reference = re.findall(r"(?m)^\| (\d+) \| ([^|]+) \|", text)
        template = [(number, name) for number, _, name in c.template_rows(c.COVERAGE, 0, (1, 2))]
        self.assertEqual(reference, template)
        self.assertEqual([str(number) for number in range(1, 38)], [number for number, _ in reference])

    def test_group_sizes_follow_standard(self):
        sizes = {}
        for _, group, _ in c.template_rows(c.COVERAGE, 0, (1, 2)):
            sizes[group] = sizes.get(group, 0) + 1
        self.assertEqual([3, 2, 8, 4, 6, 5, 4, 5], list(sizes.values()))

    def test_events_match_template(self):
        text = (SKILL / "references" / "events.md").read_text(encoding="utf-8")
        reference = re.findall(r"(?m)^\| (С\d+) \|", text)
        self.assertEqual([f"С{number}" for number in range(1, 37)], reference)
        self.assertEqual(reference[13:], [code for code, _, _ in c.template_rows(c.SYSTEM, 0, (1, 2))])

    def test_example_stays_an_example(self):
        for path in SKILL.rglob("*.md"):
            if path.name != "examples.md":
                self.assertNotRegex(path.read_text(encoding="utf-8"), r"(?i)boardy|борди", path.name)


if __name__ == "__main__":
    unittest.main()
