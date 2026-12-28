"""Обязательный запуск задачи: без карточки задачи нет, а каждая команда называет следующий шаг."""
import json
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

METHOD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(METHOD / "checks"))
sys.path.insert(0, str(METHOD / "scripts"))

from card_fixture import filled_card, pass_ask
from checks_core import ABOUT, AGREEMENT_FIELDS, CARD_FIELDS, EXCEPTIONS, OLD_SECTIONS, SECTIONS, check_agreements, check_package_impact, check_project_map

REQUEST = "Кнопка «Сохранить» не работает, почини"
FILLED = filled_card()


def shown(number, icon, now):
    """Первая строка раздела на карте: значок, название, о чём он и что сейчас."""
    return f"  {icon}  {SECTIONS[number - 1].upper():<15}  {ABOUT[number - 1]:<27}  {now}\n"


class TaskLaunchTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo with space"
        self.repo.mkdir()
        for args in (["init", "-q"], ["config", "user.name", "Developer"], ["config", "user.email", "dev@example.test"]):
            subprocess.run(["git", *args], cwd=self.repo, check=True)
        self.base = self.commit("x = 1\n")
        self.project = self.root / "projects" / "demo"
        self.task = self.project / "tasks" / "BUG-1"

    def tearDown(self):
        self.temp.cleanup()

    def commit(self, text):
        (self.repo / "main.py").write_text(text, encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-qm", "Update"], cwd=self.repo, check=True)
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.repo, text=True).strip()

    def checks(self, *args):
        result = subprocess.run([sys.executable, str(METHOD / "checks" / "run.py"), *map(str, args)], cwd=METHOD, capture_output=True)
        return result.returncode, (result.stdout + result.stderr).decode("utf-8", errors="replace")

    def connect(self):
        path = self.project / "tasks" / "init" / "runs" / "init.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"passed": True}), encoding="utf-8")

    def start(self, *args):
        return self.checks("start", self.task, *(args or ("--title", "Кнопка", "--request", REQUEST)))

    def after_a(self):
        return self.checks("next", self.task, "--stage", "after-a", "--repo", self.repo, "--base", self.base)

    def fill(self, card=FILLED):
        (self.task / "task.md").write_text(card, encoding="utf-8")
        pass_ask(self.task)
        (self.task / "requirements.json").write_text(json.dumps([{"id": "T-1", "source": REQUEST, "criterion": "Сохраняет", "result": "готово"}], ensure_ascii=False), encoding="utf-8")
        (self.task / "mode.json").write_text(json.dumps({"mode": "closed", "work_mode": "пачкой"}, ensure_ascii=False), encoding="utf-8")
        (self.task / "impact.json").write_text(json.dumps({"answers": [{"question": str(n), "answer": "no", "evidence": "проверено"} for n in range(1, 9)], "files": ["main.py"]}, ensure_ascii=False), encoding="utf-8")

    def test_task_is_not_created_before_onboarding(self):
        code, output = self.start()
        self.assertEqual(2, code, output)
        self.assertIn("проект не подключён", output)
        self.assertIn("--stage init", output)
        self.assertFalse(self.task.exists())

    def test_failed_onboarding_does_not_count(self):
        self.connect()
        (self.project / "tasks" / "init" / "runs" / "init.json").write_text(json.dumps({"passed": False}), encoding="utf-8")
        self.assertEqual(2, self.start()[0])
        self.assertFalse(self.task.exists())

    def test_folder_without_card_is_not_created(self):
        self.connect()
        for args, missing in ((("--title", "Кнопка"), "--request"), (("--request", REQUEST), "--title"), (("--title", " ", "--request", " "), "--title и --request")):
            with self.subTest(missing=missing):
                code, output = self.start(*args)
                self.assertEqual(2, code, output)
                self.assertIn(missing, output)
                self.assertFalse(self.task.exists())
        self.assertEqual(2, self.checks("start", self.task)[0])
        self.assertFalse(self.task.exists())

    def test_start_creates_card_request_and_index(self):
        self.connect()
        code, output = self.start()
        self.assertEqual(0, code, output)
        self.assertIn("Карточка задачи создана", output)
        self.assertIn("run.py holes", output)
        self.assertEqual(REQUEST, (self.task / "request.txt").read_text(encoding="utf-8").strip())
        card = (self.task / "task.md").read_text(encoding="utf-8")
        for field in CARD_FIELDS:
            self.assertIn(f"- {field}:", card)
        self.assertIn("| BUG-1: Кнопка | анализ |", (self.project / "tasks" / "index.md").read_text(encoding="utf-8"))

    def test_repeated_start_keeps_work(self):
        self.connect()
        self.start()
        self.fill()
        self.assertEqual(0, self.checks("start", self.task)[0])
        self.assertEqual(FILLED, (self.task / "task.md").read_text(encoding="utf-8"))
        self.assertEqual(1, (self.project / "tasks" / "index.md").read_text(encoding="utf-8").count("BUG-1"))

    def test_handmade_card_does_not_replace_start(self):
        self.task.mkdir(parents=True)
        (self.task / "task.md").write_text(FILLED, encoding="utf-8")
        self.assertIn("проект не подключён", self.checks("start", self.task)[1])
        self.connect()
        code, output = self.checks("start", self.task)
        self.assertEqual(2, code, output)
        self.assertIn("--title и --request", output)
        self.assertEqual(0, self.start()[0])
        self.assertEqual(FILLED, (self.task / "task.md").read_text(encoding="utf-8"))
        self.assertIn("| BUG-1: Кнопка |", (self.project / "tasks" / "index.md").read_text(encoding="utf-8"))

    def test_existing_index_rows_are_kept(self):
        self.connect()
        index = self.project / "tasks" / "index.md"
        index.write_text("# Задачи\n\n| Задача | Статус | Дата | Следующее действие |\n|---|---|---|---|\n| BUG-10: другая | закрыта | 2026-12-01 | — |", encoding="utf-8")
        self.assertEqual(0, self.start()[0])
        text = index.read_text(encoding="utf-8")
        self.assertIn("| BUG-10: другая | закрыта |", text)
        self.assertIn("\n| BUG-1: Кнопка |", text)

    def test_long_request_can_be_prepared_in_file(self):
        self.connect()
        self.task.mkdir(parents=True)
        (self.task / "request.txt").write_text("Первая строка\nВторая `строка`\n", encoding="utf-8")
        self.assertEqual(0, self.start("--title", "Длинная | задача")[0])
        self.assertEqual("Первая строка\nВторая `строка`\n", (self.task / "request.txt").read_text(encoding="utf-8"))
        row = (self.project / "tasks" / "index.md").read_text(encoding="utf-8").splitlines()[-1]
        self.assertEqual(7, row.count("|"))

    def test_onboarding_folder_needs_no_card(self):
        init = self.project / "tasks" / "init"
        code, output = self.checks("start", init)
        self.assertEqual(0, code, output)
        self.assertIn("Шаг 1 из 5: пароли", output)
        self.assertFalse((init / "task.md").exists())
        self.assertFalse((self.project / "tasks" / "index.md").exists())

    def test_code_is_not_allowed_with_empty_card(self):
        self.connect()
        self.start()
        empty = (self.task / "task.md").read_text(encoding="utf-8")
        self.checks("holes", self.task)
        self.fill(empty)
        code, output = self.after_a()
        self.assertEqual(1, code, output)
        for field in CARD_FIELDS:
            self.assertIn(f"не заполнено «{field}»", output)
        self.assertIn("Стоп: тесты и код не пиши", output)
        (self.task / "task.md").unlink()
        self.assertIn("Нет карточки task.md", self.after_a()[1])

    def test_each_command_names_next_mandatory_step(self):
        self.connect()
        self.start()
        code, output = self.checks("holes", self.task)
        self.assertIn("«Посмотрел проект»", output)
        self.fill()
        code, output = self.checks("next", self.task, "--stage", "ask")
        self.assertEqual(0, code, output)
        self.assertIn("--stage after-a", output)
        self.assertIn("тесты и код не пиши", output)
        code, output = self.after_a()
        self.assertEqual(0, code, output)
        line = next(line for line in output.splitlines() if "--stage after-e" in line)
        arguments = shlex.split(line)
        self.assertEqual(str(self.repo), arguments[arguments.index("--repo") + 1])
        self.assertEqual(self.base, arguments[arguments.index("--base") + 1])
        code, output = self.checks(*arguments[2:])
        self.assertEqual(1, code, output)
        self.assertIn("Стоп: на ревью не отдавай", output)
        review = self.task / "review.md"
        review.write_text(f"{self.base} — проверка", encoding="utf-8")
        _, output = self.checks("record-step", self.task, "J", review, "--repo", self.repo, "--base", self.base)
        self.assertIn("--stage package", output)
        _, output = self.checks("next", self.task, "--stage", "package", "--repo", self.repo, "--base", self.base)
        self.assertIn("не говори «готово»", output)

    def agree(self, push="push и MR"):
        values = ("ветки и коммиты", "прод", push, "чужие пароли", "о правилах — Марину", "по пятницам не выкатываем", "владелец, 2026-12-25")
        lines = "\n".join(f"- {field}: {value}" for field, value in zip(AGREEMENT_FIELDS, values))
        (self.project / "AGENTS.md").write_text(f"# Проект\n\n## Договорённости\n\n{lines}\n\n## Репозитории\n\n- Делаю сам: не отсюда\n", encoding="utf-8")

    def test_every_command_repeats_agreements(self):
        self.connect()
        self.agree()
        code, output = self.checks("rules", self.project)
        self.assertEqual(0, code, output)
        self.assertIn("- Готовлю, отправляет человек: push и MR", output)
        self.assertIn("- Никогда: чужие пароли", output)
        self.assertIn("Чего нет в списке: нельзя отменить", output)
        self.assertNotIn("не отсюда", output)
        outputs = [self.start()[1], self.checks("holes", self.task)[1], self.after_a()[1]]
        review = self.task / "review.md"
        review.write_text(f"{self.base} — проверка", encoding="utf-8")
        outputs.append(self.checks("record-step", self.task, "J", review, "--repo", self.repo, "--base", self.base)[1])
        outputs.append(self.checks("merge-gate", self.task, "--repo", self.repo, "--base", self.base)[1])
        for output in outputs:
            self.assertIn("- Правила компании: по пятницам не выкатываем", output)

    def test_exception_lives_in_one_task_only(self):
        self.connect()
        self.agree()
        self.start()
        self.checks("holes", self.task)
        allowed = "один раз прочитать журнал на проде — разрешил владелец"
        self.fill(FILLED.replace(f"{EXCEPTIONS}: нет", f"{EXCEPTIONS}: {allowed}"))
        self.assertIn("нет даты", self.after_a()[1])
        self.fill(FILLED.replace(f"{EXCEPTIONS}: нет", f"{EXCEPTIONS}: {allowed}, 2026-12-25"))
        code, output = self.after_a()
        self.assertEqual(0, code, output)
        self.assertIn(f"Исключение только для этой задачи: {allowed}", output)
        other = self.task.parent / "BUG-2"
        self.assertNotIn("Исключение только", self.checks("start", other, "--title", "Другая", "--request", "Почини другое")[1])
        self.assertNotIn("Исключение только", self.checks("rules", self.project)[1])
        package = self.task / "package.md"
        package.write_text("- Исключения из договорённостей: <что было разрешено>\n", encoding="utf-8")
        self.assertTrue(any("Исключения" in error for error in check_package_impact(self.task)))
        package.write_text("- Исключения из договорённостей: журнал прочитан один раз\n", encoding="utf-8")
        self.assertEqual([], check_package_impact(self.task))

    def test_missing_agreement_is_named(self):
        self.connect()
        self.assertIn("не записаны", self.checks("rules", self.project)[1])
        self.agree(push="<push, MR>")
        self.assertIn("НЕ ЗАПИСАНО", self.checks("rules", self.project)[1])
        self.assertEqual(["AGENTS.md проекта, «Договорённости»: не заполнено «Готовлю, отправляет человек»"], check_agreements(self.project / "tasks" / "init"))
        self.assertEqual(2, self.checks("rules", self.project / "нет-такой")[0])

    def test_section_list_is_the_same_everywhere(self):
        numbered = [f"{number}. {name}" for number, name in enumerate(SECTIONS, 1)]
        for path in ("METHOD.md", "templates/project-AGENTS.md", "skills/scale/assets/scale-record.md"):
            text = (METHOD / path).read_text(encoding="utf-8")
            self.assertEqual(numbered, [row for row in re.findall(r"(?m)^\| (\d+\. [^|]+?) \|", text)], path)
        self.assertEqual(len(SECTIONS), len(ABOUT), "у каждого раздела есть пояснение в отчёте")

    def test_old_section_name_is_reported(self):
        self.project.mkdir(parents=True)
        (self.project / "AGENTS.md").write_text("| 5. План | есть | кто | как | есть |\n", encoding="utf-8")
        self.assertTrue(any("называется «Архитектура»" in error for error in check_project_map(self.project / "tasks" / "init")))

    def test_records_with_old_names_are_read(self):
        self.write_map(s4="частично, нет сроков")
        agents = self.project / "AGENTS.md"
        text = agents.read_text(encoding="utf-8")
        for old, new in OLD_SECTIONS.items():
            text = text.replace(f". {new} |", f". {old} |")
        agents.write_text(text, encoding="utf-8")
        self.assertEqual([], check_project_map(self.project / "tasks" / "init"))
        self.assertIn(shown(4, "[~]", "нет сроков"), self.checks("map", self.project)[1])

    def write_map(self, documents="создан", **marks):
        self.project.mkdir(parents=True, exist_ok=True)
        names = ("business-analysis.md", "vision.md", "product.md", "design.md", "spec.md", "Контракт", "architecture.md")
        rows = [f"| {name} | источник | {documents} | да | да |" for name in names]
        rows += [f"| {number}. {name} | правило | роль | результат | {marks.get(f's{number}', 'есть')} |" for number, name in enumerate(SECTIONS, 1)]
        (self.project / "AGENTS.md").write_text("\n".join(rows) + "\n", encoding="utf-8")
        return check_project_map(self.project / "tasks" / "init")

    def test_map_shows_every_section_with_its_mark(self):
        self.write_map(s1="открытый вопрос", s2="частично, нет сценариев", s3="не нужно, интерфейса нет", s11="<пометка>")
        code, output = self.checks("map", self.project)
        self.assertEqual(0, code)
        self.assertEqual([name.upper() for name in SECTIONS], re.findall(r"(?m)^  \[.\]  ([А-ЯЁ][А-ЯЁ ]+?)  ", output))
        for row in (shown(1, "[ ]", "не описано"), shown(2, "[~]", "нет сценариев"), shown(3, "[-]", "не нужно, интерфейса нет"), shown(4, "[x]", "есть"), shown(11, "[?]", "НЕ ЗАПОЛНЕНО")):
            self.assertIn(row, output)
        self.assertIn("[?] не заполнено", output)

    def test_missing_local_document_is_reported(self):
        self.write_map()
        agents = self.project / "AGENTS.md"
        text = agents.read_text(encoding="utf-8")
        for place, missing in (("business-analysis.md", True), ("—", True), ("https://wiki.example.test/business-analysis.md", False), ("docs/business-analysis.md в репозитории", False), ("Confluence, v3", False)):
            with self.subTest(place=place):
                agents.write_text(text.replace("| business-analysis.md | источник |", f"| business-analysis.md | {place} |"), encoding="utf-8")
                errors = [error for error in check_project_map(self.project / "tasks" / "init") if "записан созданным" in error]
                self.assertEqual(missing, bool(errors), errors)
                self.assertIn("[ ] business-analysis.md   записан, но файла нет" if missing else "[x] business-analysis.md   документ команды", self.checks("map", self.project)[1])
        agents.write_text(text.replace("| business-analysis.md | источник |", "| business-analysis.md | business-analysis.md |"), encoding="utf-8")
        (self.project / "business-analysis.md").write_text("Цели.", encoding="utf-8")
        self.assertIn("[x] business-analysis.md   зачем, кому, какая польза", self.checks("map", self.project)[1])

    def test_map_without_project_records(self):
        self.project.mkdir(parents=True)
        self.assertIn("Карты проекта ещё нет", self.checks("map", self.project)[1])
        self.assertEqual(2, self.checks("map", self.project / "нет-такой")[0])

    def test_old_section_is_not_shown_as_new(self):
        self.project.mkdir(parents=True)
        (self.project / "AGENTS.md").write_text("| 5. План | да | кто | как | есть |\n", encoding="utf-8")
        self.assertIn("Карты проекта ещё нет", self.checks("map", self.project)[1])
        (self.project / "AGENTS.md").write_text("| 1. Бизнес | да | кто | как | есть |\n| 5. План | да | кто | как | есть |\n", encoding="utf-8")
        output = self.checks("map", self.project)[1]
        self.assertIn(shown(1, "[x]", "есть"), output)
        self.assertIn(shown(5, "[?]", "НЕ ЗАПОЛНЕНО"), output)

    def test_only_four_marks(self):
        self.assertEqual([], self.write_map(s1="Частично — нет метрик", s3="не нужно, интерфейса нет", s10="открытый вопрос"))
        for mark in ("дыра", "не нашёл", "принята как факт", "есть / частично", "естьли", "", "не нужно", "не нужно,", "<пометка>"):
            with self.subTest(mark=mark):
                self.assertEqual(1, len([error for error in self.write_map(s10=mark) if error.startswith("Раздел 10.")]))

    def test_mark_does_not_hide_missing_document(self):
        errors = self.write_map(documents="дыра", s1="частично, нет метрик", s2="открытый вопрос", s3="открытый вопрос", s4="открытый вопрос")
        self.assertEqual(["Раздел 5. Архитектура"], [error.split(":")[0] for error in errors if error.startswith("Раздел")])

    def test_project_template_has_agreements(self):
        template = (METHOD / "templates" / "project-AGENTS.md").read_text(encoding="utf-8")
        for field in AGREEMENT_FIELDS:
            self.assertRegex(template, rf"(?m)^- {re.escape(field)}: <.+>$")

    def test_template_has_card_fields(self):
        template = (METHOD / "templates" / "task.md").read_text(encoding="utf-8")
        for field in CARD_FIELDS:
            self.assertRegex(template, rf"(?m)^- {re.escape(field)}: <.+>$")


if __name__ == "__main__":
    unittest.main()
