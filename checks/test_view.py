"""Карта проекта: что на ней видно, в каком порядке и что она не прячет."""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

METHOD = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(METHOD / "checks"), str(METHOD / "scripts"), str(METHOD / "skills" / "nfr" / "scripts")]

from checks_core import ANY_DAY, SECTIONS
from security import CHECKLIST
from test_check_nfr import journal, spec
from view import DEEP_STEP, DEEP_WORDS, FILES, STEPS, WIDTH, day, plain, section_number, show, stages

LONG = "Продукт — интернет-магазин, один репозиторий, бэкенд, сайта пока нет; сборка, один тест и миграции проходят на временной базе"
SOON = date.today() + timedelta(days=10)


def card(number, title="Вопрос", undo="нет", when=ANY_DAY, weight="обычная", risk="", status="открыт", close="человек", more=""):
    fields = [f"Критичность: {weight}", f"Чем грозит: {risk or title.lower()}", f"Можно вернуть: {undo}", f"Когда: {when}"] if undo else [f"Критичность: {weight}"]
    return "\n".join([f"## К-{number}. {title}", "", more, "Тип: дыра", *fields, "Дата открытия: 2026-12-26", "Владелец: Саша", "Следующий шаг: решить (К-1)", f"Чем закрыть: {close}", "Срок: 2099-01-15", f"Статус: {status}", "Решение: ожидается", "", ""])


class ViewTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name) / "projects" / "demo"
        self.init = self.project / "tasks" / "init"
        self.init.mkdir(parents=True)
        self.agents()

    def tearDown(self):
        self.temp.cleanup()

    def write(self, name, text):
        path = self.project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def agents(self, documents="", marks=None, more="", who="Саша"):
        rows = "\n".join(f"| {number}. {name} | как у вас | {who if number == 6 else 'кто'} | видно | {(marks or {}).get(number, 'открытый вопрос')} |" for number, name in enumerate(SECTIONS, 1))
        self.write("AGENTS.md", f"{more}\n## Карта документов\n\n{documents}\n\n## Карта проекта\n\n{rows}\n")

    def items(self, *items):
        self.write("tasks/init/stages.json", json.dumps([{"name": name, "status": status, "result": result, "date": "2026-12-26"} for name, status, result in items], ensure_ascii=False))

    def shown(self, view=None, section=None):
        """То, что видит человек: без подсказки агенту."""
        text = show(self.project, view, section)
        self.assertLessEqual(max(map(len, text.split("\nДля тебя")[0].splitlines())), WIDTH)
        return text.split("\nДля тебя")[0]

    def block(self, start):
        return self.shown().split(start, 1)[1].split("\n---", 1)[0]


class SectionsTest(ViewTest):
    def test_every_section_has_files(self):
        self.assertEqual(list(range(1, 12)), sorted(FILES))

    def test_file_icons(self):
        self.write("architecture.md", "Части")
        self.write("spec.md", "Только нормы")
        self.agents(
            "| spec.md | — | дыра | — | — |\n| architecture.md | код | создан | — | — |\n| design.md | — | отключён | — | — |\n| Контракт | — | создан | — | — |\n"
            "| product.md | https://wiki.example.test/p | создан | — | — |\n| ADR | docs/adr в репозитории | создан | — | — |", {3: "не нужно, сайта нет"},
        )
        shown = self.shown()
        for row in ("[~] spec.md                правила", "[x] architecture.md        части", "[ ] контракт               записан, но файла нет", "[x] product.md             документ команды", "[x] adr/                   документ команды", "[ ] vision.md"):
            self.assertIn(row, shown)
        self.assertNotIn("design.md", shown, "экранов нет — нет и файла")

    def test_contract_depends_on_what_project_gives_to_others(self):
        row = "| Контракт | {} | {} | — | — |"
        self.agents(row.format("нет", "не нужен, сервер сам отдаёт страницы"))
        self.assertNotIn("контракт", self.shown().lower())
        self.assertNotIn("API", self.shown())
        for place, name, about in (("API; /openapi.json", "контракт: API", "запросы и ответы"), ("чужой API, https://api.example.test/docs", "контракт: чужой API", "документ команды"), ("команды: --help", "контракт: команды", "команды и ключи"), ("события, очередь", "контракт: события", "что приходит и уходит")):
            with self.subTest(place=place):
                self.agents(row.format(place, "создан" if "http" in place else "дыра"))
                self.assertRegex(self.shown(), rf"{name} +{about}")
        self.agents(row.format("нет", "позже"))
        self.assertRegex(self.shown(), r"\[ \] контракт +обмен с другими системами")
        self.write("contract.md", "GET /orders")
        self.agents(row.format("нет", "не нужен, сервер сам отдаёт страницы"))
        self.assertIn("[~] контракт", self.shown(), "файл есть, а записан ненужным: молча не прячем")

    def test_team_document_with_our_file(self):
        self.write("spec.md", "# Документ ведёт команда\n\n- Где лежит: Notion\n")
        self.agents("| spec.md | Notion, v3 | создан | — | — |")
        self.assertIn("[x] spec.md                документ команды", self.shown())

    def test_runbook_stands_under_three_sections(self):
        self.assertEqual(3, self.shown().count("[ ] runbook.md"))

    def test_reviewers_file_only_when_it_exists(self):
        repo = Path(self.temp.name) / "repo"
        repo.mkdir()
        self.agents(more=f"## Репозитории продукта\n\n| Репозиторий | Путь |\n|---|---|\n| api | `{repo}` |\n")
        self.assertNotIn("CODEOWNERS", self.shown())
        (repo / "CODEOWNERS").write_text("* @pavel\n", encoding="utf-8")
        self.assertIn("[x] CODEOWNERS", self.shown())

    def test_who_reviews_is_on_the_map(self):
        for who in ("пишет Саша, не смотрит никто", "смотрит любой другой"):
            self.agents(who=who, marks={6: "есть"})
            row = re.search(r"КОД И РЕВЬЮ .*\n(?: {50,}.*\n)*", self.shown()).group(0)
            self.assertIn(who, re.sub(r"\s+", " ", row))

    def test_long_reason_is_wrapped_not_cut(self):
        reason = "нет проверки перед выкаткой, отката и записки для того, кто выкатывает по пятницам"
        self.agents(marks={9: f"частично, {reason}"})
        lines = [line[53:] for line in self.block("ВЫКАТКА ").splitlines()]
        self.assertIn(reason, " ".join([self.shown().split("ВЫКАТКА ")[1].split("\n")[0][34:].strip(), *[line.strip() for line in lines[1:5]]]))


class StagesTest(ViewTest):
    def test_without_records_of_stages(self):
        self.assertIn("по шагам не записано", self.shown())

    def test_passed_skipped_and_not_reached(self):
        self.items(("пароли", "пройден", "нашёл, оставили до 2027-01-15 (К-1)"), ("чтение проекта", "пройден", "собирается"), ("документы", "пройден", "документов нет"), ("права", "пропущен", "потом"))
        found = {name: (icon, what) for icon, name, what, _ in stages(self.project)}
        self.assertEqual(("[x]", "нашёл, оставили до 15.01.2027"), found["Пароли"])
        self.assertEqual(("[x]", "собирается. документов нет"), found["Осмотр проекта"], "старое название этапа читается, документы стоят той же строкой")
        self.assertEqual(("[ ]", "только читаю код"), found["Права"])
        self.assertEqual(("[ ]", "ещё не дошли"), found["Команда"])
        self.assertEqual(("[ ]", "начну с первой задачи"), found[DEEP_STEP])
        shown = self.shown()
        for *_, back in STEPS:
            self.assertIn(back, shown)
        self.write("tasks/init/runs/init.json", '{"passed": true}')
        self.assertIn("обо всём спрашиваю вас", self.shown(), "проект подключён — «ещё не дошли» уже неправда")

    def test_long_result_is_named_and_shown_in_full_on_request(self):
        self.items(("осмотр", "пройден", LONG))
        self.assertIn("Осмотр проекта      записано подробно", self.shown())
        self.assertIn("скажите «покажи подключение»", self.shown())
        self.assertIn(LONG, re.sub(r"\s+", " ", self.shown("stages")))

    def test_part_of_deep_review(self):
        self.items(("подробный разбор", "включён", ""), ("тесты", "пройден", "есть"))
        self.assertEqual(("[~]", "разобрано: тесты"), stages(self.project)[-1][:1] + stages(self.project)[-1][2:3])


class QuestionsTest(ViewTest):
    TITLE = "НЕ ВЕРНУТЬ, ЕСЛИ СЛУЧИТСЯ: "

    def questions(self, *cards):
        self.items(("осмотр", "пройден", "собирается"))
        self.write("conflicts.md", "# Реестр\n\n" + "".join(cards))

    def test_all_irreversible_are_shown_in_order(self):
        self.questions(
            card(1, "Обычное"), card(2, "Данные", weight="критические данные"), card(3, "Прод", weight="production"), card(4, "Чистка", when=SOON.isoformat()),
            card(5, "Пятое"), card(6, "Починим", undo="да"), card(7, "Решено", status="разрешён"), card(8, "Принято", status="принят как факт"),
        )
        block = self.block(self.TITLE)
        self.assertTrue(block.startswith("5 из 6 открытых вопросов\n"), block)
        self.assertEqual(["чистка", "прод", "данные", "обычное", "пятое"], re.findall(r"(?m)^  (?:в любой день|\d+ [а-я]+(?: \d{4})?) +(.+)$", block))
        self.assertIn(day(SOON), block)
        self.assertIn("Ещё один можно починить потом", block)
        self.assertNotIn("решено", block)

    def test_unrated_are_counted_not_hidden(self):
        self.questions(card(1, undo=""), card(2, undo=""), card(3, undo="да"))
        block = self.block(self.TITLE)
        self.assertTrue(block.startswith("не оценено, открытых вопросов 3\n"))
        self.assertIn("У 2 вопросов не записано, можно ли это вернуть", block)
        self.assertIn("К-1, К-2", show(self.project).split("Для тебя")[1])

    def test_task_questions_are_counted_too(self):
        self.questions(card(1))
        self.write("tasks/cancel/conflicts.md", card(2, "Из задачи"))
        self.assertIn("из задачи", self.block(self.TITLE))

    def test_past_date_is_said(self):
        self.questions(card(1, "Чистка", when="2020-01-05"))
        self.assertIn("срок уже прошёл: чистка", self.block(self.TITLE))

    def test_unread_project_does_not_look_safe(self):
        self.items(("осмотр", "пропущен", "потом"))
        self.assertIn(self.TITLE + "не знаю, проект не читал", self.shown())

    def test_full_list_has_no_card_numbers_for_the_person(self):
        self.questions(card(1, "Первое", undo="да", more="Чем важно (К-9)."), card(2, "Второе (К-1)"))
        shown = self.shown("questions")
        self.assertNotRegex(shown, r"К-\d")
        self.assertLess(shown.index("Второе"), shown.index("Первое"))
        self.assertIn("Предлагаю    решить\n", shown)
        self.assertIn("1 — К-2, 2 — К-1", show(self.project, "questions"))


class QualityTest(ViewTest):
    def test_worst_group_first(self):
        self.write("nfr.md", journal())
        self.write("spec.md", spec())
        block = self.block("КАЧЕСТВО: ")
        self.assertEqual(["Надёжность", "Защита от чужих"], re.findall(r"(?m)^  (Надёжность|Защита от чужих) ", block))
        self.assertIn("Ждут вашего ответа: 1 вопрос", block)
        self.assertNotIn("не закончена", block)
        shown = self.shown("quality")
        self.assertLess(shown.index("НЕ ДЕРЖИТСЯ: 1"), shown.index("НЕ ПРОВЕРЕНО: 1"))
        self.assertLess(shown.index("НЕ ПРОВЕРЕНО: 1"), shown.index("\nДЕРЖИТСЯ: 1"))
        self.assertIn("Что теряете, если пропал час данных?", shown)

    def test_unfinished_run_is_said(self):
        self.write("nfr.md", journal(signs={"21": ""}))
        self.write("spec.md", spec())
        self.assertIn("Проверка не закончена", self.block("КАЧЕСТВО: "))
        self.assertIn("[~] nfr.md                 проверка не закончена", self.shown())


class SecurityTest(ViewTest):
    LEVEL = "- Уровень защиты: 2 по OWASP ASVS 5.0.0; в заказах телефоны и адреса; 2026-12-26\n- Библиотеки: не проверены: инструмента нет\n"

    def report(self, answers, worst=""):
        rows = "\n".join(f"| {number} | {name} | {answers.get(name, 'пройдено')} | `app/main.py:9` {name.lower()} |" for number, name in enumerate(CHECKLIST, 1))
        self.write("security.md", f"## Безопасность\n\n{worst}\n\n| № | Проверка | Ответ | Где видно или почему |\n|---|---|---|---|\n{rows}\n")

    def test_nothing_is_known(self):
        self.agents(more="- Уровень защиты: <2 по OWASP ASVS 5.0.0, если есть личные данные>\n- Библиотеки: <проверены>\n")
        block = self.block("БЕЗОПАСНОСТЬ: ")
        self.assertTrue(block.startswith("уровень защиты не определён\n"))
        self.assertIn("Проект целиком не проверяли", block)
        self.assertIn("не записано, проверяли ли их", block)

    def test_level_answers_and_worst(self):
        self.agents(more=self.LEVEL)
        self.report({"Права": "замечание", "Чужие данные": "замечание", "Библиотеки": "не проверено", "Файлы и внешние адреса": "неприменимо"}, "Опаснее всего: любой увидит чужой заказ")
        block = self.block("БЕЗОПАСНОСТЬ: ")
        self.assertTrue(block.startswith("уровень 2 из 3, в заказах телефоны и адреса\n"))
        self.assertIn("Проверено по 10 вопросам: 2 замечания, 6 в порядке, 1 не нужен, 1 не\n  проверено", block)
        self.assertIn("Опаснее всего  любой увидит чужой заказ", block)
        self.assertIn("Библиотеки     не проверены: инструмента нет", block)

    def test_first_remark_when_worst_is_not_named(self):
        self.report({"Права": "замечание", "Вход": "неприменимо"}, "Опаснее всего: <что может случиться>")
        self.assertIn("Опаснее всего  Права: app/main.py:9 права", self.shown())

    def test_full_table(self):
        self.report({"Настройки прода": "замечание", "Вход": "потом"})
        shown = self.shown("security")
        self.assertEqual(set(CHECKLIST), {name for name in CHECKLIST if name in shown})
        self.assertLess(shown.index("Настройки прода"), shown.index("Права"), "замечания сверху")
        self.assertIn("1 без ответа", self.shown())


class DetailsTest(ViewTest):
    def test_section_is_found_by_word_number_and_old_name(self):
        for name, number in (("Тесты", 7), ("«сборка и тесты»", 7), ("9", 9), ("Дизайн-макеты", 3), ("код", 6)):
            self.assertEqual(number, section_number(name), name)
        for name in ("", "и", "нет такого"):
            with self.assertRaises(ValueError):
                section_number(name)

    def test_section_shows_its_files_and_questions(self):
        self.agents("| testing.md | код | дыра | К-1 | — |", {7: "частично, один тест"})
        self.write("conflicts.md", card(1, "По карте документов") + card(2, "По скиллу", close="testing") + card(3, "Другое", close="acceptance"))
        shown = self.shown(section="Тесты")
        for text in ("РАЗДЕЛ: Сборка и тесты", "[~] частично", "Как у вас     как у вас", "testing.md", "По карте документов", "По скиллу", "Все 3: скажите «открытые вопросы»"):
            self.assertIn(text, shown)
        self.assertNotIn("Другое", shown)

    def test_command_prints_every_view(self):
        for flags in ((), ("--questions",), ("--quality",), ("--security",), ("--stages",), ("--section", "Выкатка")):
            result = subprocess.run([sys.executable, str(METHOD / "checks" / "run.py"), "map", str(self.project), *flags], capture_output=True, encoding="utf-8")
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            self.assertTrue(result.stdout.startswith("=" * WIDTH))

    def test_every_phrase_from_the_map_is_explained_to_the_agent(self):
        text = (METHOD / "AGENTS.md").read_text(encoding="utf-8").split("## Карта проекта", 1)[1].split("\n## ", 1)[0]
        said = ["открытые вопросы", "качество", "безопасность", "задачи", "покажи раздел", "покажи карту", "покажи подключение", "оцени открытые вопросы", "проверь безопасность", DEEP_WORDS]
        for words in (*said, *(name for _, names, *_ in STEPS for name in names[:1])):
            self.assertIn(words, text)
        for *_, back in STEPS:
            self.assertIn(back.split()[-1], text, back)

    def test_words_for_a_person(self):
        for text, expected in (
            ("пароли оставили (К-1, К-2) до 2027-01-15", "пароли оставили до 15.01.2027"), ("записаны К-3–К-8", "записаны открытые вопросы"), ("см. К-5", "см. открытый вопрос"),
            ("в `.env.prod` пароль", "в .env.prod пароль"), ("по Н-4 и дальше", "по и дальше"), ("разработчик (см. В-2)", "разработчик"),
        ):
            self.assertEqual(expected, plain(text))


if __name__ == "__main__":
    unittest.main()
