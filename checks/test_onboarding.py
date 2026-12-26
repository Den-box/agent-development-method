"""Подключение по этапам: порядок, текст для человека и пропуск держит команда, а не память агента."""
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

METHOD = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(METHOD / "checks"), str(METHOD / "scripts")]

from checks_core import check_environment_init, check_quality, check_records_pushed
from onboarding import ASKING, LAYERS, LAYERS_TEMPLATE, NOT_DONE, STAGES, check_layers, check_stages, price, skipped, words_for
from scan_secrets import labelled


class OnboardingTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name) / "projects" / "demo"
        self.init = self.project / "tasks" / "init"
        self.run_command("start")

    def tearDown(self):
        self.temp.cleanup()

    def run_command(self, name, *args):
        result = subprocess.run([sys.executable, str(METHOD / "checks" / "run.py"), name, str(self.init), *args], capture_output=True, encoding="utf-8")
        return result.returncode, result.stdout + result.stderr

    def done(self, words="сделано"):
        return self.run_command("stage", "--done", words)

    def skip(self, words="пропустим", who="Саша", until="2027-01-15"):
        return self.run_command("stage", "--skip", words, "--who", who, "--until", until)

    def test_every_stage_has_words_and_price(self):
        self.assertEqual(set(STAGES), set(NOT_DONE))
        for name in STAGES:
            with self.subTest(stage=name):
                self.assertTrue(price(name))
                if name != "пароли":
                    self.assertRegex(words_for(name), "(?i)пропустить")
                if name not in (*ASKING, "пароли"):
                    self.assertTrue(words_for(name).endswith("Делаем?"))

    def test_stages_go_one_by_one(self):
        self.assertIn("Этап 1 из 15: пароли", self.run_command("stage")[1])
        self.assertIn("Этап 2 из 15: осмотр", self.done("нашёл два файла")[1])
        self.assertIn("Это даст вам вот что", self.run_command("stage")[1])

    def test_look_needs_environment_file_and_tells_time(self):
        self.done()
        code, output = self.done("прочитал")
        self.assertEqual(2, code)
        self.assertIn("environment.md", output)
        (self.project / "environment.md").write_text("pytest\n", encoding="utf-8")
        output = self.done("прочитал")[1]
        self.assertIn("Этап 3 из 15: документы", output)
        self.assertIn("На осмотр ушло меньше минуты вместе с ожиданием ответа", output)

    def to_layers(self):
        self.done()
        (self.project / "environment.md").write_text("pytest\n", encoding="utf-8")
        self.done("осмотрел")
        return self.done("прислал всё")[1]

    def test_all_layers_are_named_before_the_first(self):
        output = self.to_layers()
        self.assertIn("Этап 4 из 15: бизнес", output)
        self.assertIn("Пройду проект по слоям", output)
        self.assertIn("сразу к задаче?", output)
        self.assertIn("Первый слой — бизнес", output)
        self.write("business-analysis.md", "vision.md")
        self.assertNotIn("Пройду проект по слоям", self.done("собрал")[1])

    def write(self, *names):
        for name in names:
            (self.project / name).write_text(f"# {name}\n\nСейчас в коде: заказ. main.py\n", encoding="utf-8")

    def card(self, number, kind="дыра", text="нет нигде"):
        path = self.project / "conflicts.md"
        old = path.read_text(encoding="utf-8") if path.is_file() else "# Реестр\n"
        path.write_text(old + f"\n## К-{number}. {text}\n\nТип: {kind}\nКритичность: обычная\nДата открытия: 2026-12-26\nВладелец: Саша\nСледующий шаг: спросить\nЧем закрыть: product-analysis\nСрок: 2027-01-15\nСтатус: открыт\nРешение: ожидается\n", encoding="utf-8")

    def test_layer_needs_document_card_or_reason(self):
        self.to_layers()
        self.assertIn("vision.md", self.done("собрал")[1])
        (self.project / "business-analysis.md").write_text("# Бизнес\n", encoding="utf-8")
        self.assertIn("пустой", self.done("собрал")[1])
        self.write("business-analysis.md", "vision.md")
        self.assertIn("Этап 5 из 15: продукт", self.done("собрал")[1])
        self.assertEqual(2, self.done("ничего нет")[0])
        self.card(1, text="нет product.md: сценарии не описаны нигде")
        self.assertIn("Этап 6 из 15: экраны", self.done("не нашёл нигде")[1])
        self.assertEqual(2, self.done("не нужно")[0])
        self.assertIn("Этап 7 из 15: правила", self.done("не нужно: интерфейса нет")[1])

    def layers(self, *rows, questions=(), source="product.md и маршруты main.py"):
        text = LAYERS_TEMPLATE.read_text(encoding="utf-8")
        text = text.replace("<сценарии из product.md; какие точки входа кода просмотрены>", source)
        lines = []
        for line in text.splitlines():
            if line.startswith("| <что делает"):
                lines += ["| " + " | ".join(row) + " |" for row in rows]
            elif line.startswith("| <К-N"):
                lines += ["| " + " | ".join(row) + " |" for row in questions]
            else:
                lines.append(line)
        (self.project / "layers.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return " ".join(check_layers(self.init))

    def test_cross_check_leaves_no_empty_cell(self):
        self.assertIn("layers.md", check_layers(self.init)[0])
        place = "spec.md, «Отмена»"
        self.assertIn("нет ни одного сценария", self.layers())
        self.assertIn("откуда строки", self.layers(["Отмена", *[place] * 6], source="<откуда>"))
        self.assertEqual("", self.layers(["Отмена", *[place] * 6]))
        for bad in ("", "—", "есть", "не нужно", "<место>", "пропущен"):
            with self.subTest(cell=bad):
                self.assertIn("«Отмена», Тесты", self.layers(["Отмена", *[place] * 5, bad]))
        self.assertEqual("", self.layers(["Отмена", *[place] * 5, "не нужно: кода ещё нет"]))
        self.assertIn("карточки К-7 нет", self.layers(["Отмена", *[place] * 5, "К-7"]))

    def test_skipped_layer_is_allowed_in_cross_check(self):
        self.to_layers()
        self.run_command("stage", "--skip", "экраны не надо", "--which", "экраны", "--who", "Саша", "--until", "2027-01-15")
        place = "spec.md, «Отмена»"
        self.assertEqual("", self.layers(["Отмена", place, place, "пропущен", place, place, place]))

    def test_dispute_is_shown_to_person_and_hole_is_not_required(self):
        place = "spec.md, «Отмена»"
        self.card(1, "противоречие", "срок отмены разный")
        self.card(2, "дыра", "тестов на отмену нет")
        row = ["Отмена", place, place, place, "К-1", place, "К-2"]
        self.assertIn("противоречие К-1 человеку не показано", self.layers(row))
        self.assertNotIn("К-2", self.layers(row))
        self.assertIn("человеку не задан", self.layers(row, questions=[["К-1", "Час или полчаса?", "ждёт"]]))
        self.assertEqual("", self.layers(row, questions=[["К-1", "Час или полчаса?", "спросил, ждёт, 2026-12-26"]]))

    def test_skip_makes_card_and_tells_price(self):
        self.done()
        code, output = self.skip("потом")
        self.assertEqual(0, code, output)
        self.assertIn(price("осмотр"), output)
        card = (self.project / "conflicts.md").read_text(encoding="utf-8")
        self.assertIn("## К-1. Пропущен этап подключения: осмотр", card)
        self.assertIn(f"Решение: записать, «потом», Саша, {date.today().isoformat()}", card)
        self.assertNotIn("Нет команд", " ".join(check_environment_init(self.init)))

    def test_skip_is_decided_by_person(self):
        self.assertEqual(2, self.skip(words="")[0])
        self.assertEqual(2, self.skip(who="")[0])
        self.assertEqual(2, self.skip(until="потом")[0])
        self.assertEqual([], skipped(self.init))

    def test_any_stage_can_be_skipped(self):
        while "Все этапы" not in self.run_command("stage")[1]:
            self.assertEqual(0, self.skip()[0])
        self.assertEqual(set(STAGES), {item["name"] for item in skipped(self.init)})
        self.assertEqual([], check_stages(self.init))
        self.assertEqual([], check_quality(self.init))

    def test_several_stages_make_one_card_with_documents(self):
        self.to_layers()
        code, output = self.run_command("stage", "--skip", "это не надо", "--which", "экраны, тесты", "--who", "Саша", "--until", "2027-01-15")
        self.assertEqual(0, code, output)
        card = (self.project / "conflicts.md").read_text(encoding="utf-8")
        self.assertEqual(1, card.count("## К-"))
        self.assertIn("Не собраны: design.md, testing.md", card)
        self.assertIn("- не собрал экраны: вид и тексты", output)
        self.assertIn("Этап 4 из 15: бизнес", output)
        self.assertEqual(2, self.run_command("stage", "--skip", "нет", "--which", "вкусы", "--who", "Саша", "--until", "2027-01-15")[0])

    def test_without_layers_there_is_nothing_to_cross_check(self):
        self.to_layers()
        self.run_command("stage", "--skip", "слои не надо", "--which", ", ".join(LAYERS), "--who", "Саша", "--until", "2027-01-15")
        self.assertIn("сверка", {item["name"] for item in skipped(self.init)})
        self.assertIn("Этап 11 из 15: команда и процесс", self.run_command("stage")[1])

    def test_pace_is_chosen_by_person(self):
        self.assertEqual(2, self.run_command("stage", "--pace", "всё подряд")[0])
        self.assertEqual(2, self.run_command("stage", "--pace", "быстро", "--said", "давай")[0])
        self.assertIn("и дождись ответа", self.done()[1])
        output = self.run_command("stage", "--pace", "Все подряд", "--said", "делай всё")[1]
        self.assertIn("ответа не жди", output)
        self.assertNotIn("Делаем?", output)
        (self.project / "environment.md").write_text("pytest\n", encoding="utf-8")
        self.assertIn("и дождись ответа", self.done("осмотрел")[1])  # вопросы о документах
        output = self.done("всё прислал")[1]
        self.assertIn("Пройду проект по слоям", output)
        self.assertNotIn("сразу к задаче?", output)
        self.assertNotIn("Делаем", output)

    def connect(self):
        repo = Path(self.temp.name) / "repo"
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        return subprocess.run([sys.executable, str(METHOD / "checks" / "run.py"), "next", str(self.init), "--stage", "init", "--repo", str(repo)], capture_output=True, encoding="utf-8")

    def skip_all(self):
        return self.run_command("stage", "--skip-all", "давай сразу задачу", "--who", "Саша", "--until", "2027-01-15")

    def new_task(self):
        task = self.project / "tasks" / "cancel"
        result = subprocess.run([sys.executable, str(METHOD / "checks" / "run.py"), "start", str(task), "--title", "Отмена заказа", "--request", "Пусть покупатель сам отменяет заказ"], capture_output=True, encoding="utf-8")
        return task, result

    def report(self):
        return subprocess.run([sys.executable, str(METHOD / "checks" / "run.py"), "map", str(self.project)], capture_output=True, encoding="utf-8").stdout

    def test_straight_to_task_from_the_very_start(self):
        code, output = self.skip_all()
        self.assertEqual(0, code, output)
        self.assertIn("Хорошо, подключение пропускаем. Не сделано:", output)
        for line in ("- пароли и личные данные не искал:", "- проект не читал: в каждой задаче буду разбираться заново", "- о правах не договорились: только читаю", "Какая задача?"):
            self.assertIn(line, output)
        self.assertEqual(1, (self.project / "conflicts.md").read_text(encoding="utf-8").count("## К-"))
        result = self.connect()
        self.assertEqual(0, result.returncode, result.stdout)
        task, result = self.new_task()
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertTrue((task / "task.md").is_file())
        self.assertIn("Делаю сам: только читаю", result.stdout)
        self.assertIn("Никогда: применять найденные пароли", result.stdout)
        self.assertIn("Проект подключён, пропущено: пароли, осмотр", self.report())
        self.assertIn("- не проверил, что система выдерживает:", self.report())

    def test_straight_to_task_from_layers_keeps_what_is_done(self):
        self.to_layers()
        (self.init / "environment.json").write_text('{"commands": [{"name": "test", "command": "true"}]}', encoding="utf-8")
        output = self.skip_all()[1]
        self.assertIn("Хорошо, остальное пропускаем", output)
        self.assertNotIn("пароли и личные данные не искал", output)
        self.assertIn("- не собрал сценарии:", output)
        result = self.connect()
        self.assertEqual(0, result.returncode, result.stdout)
        self.assertEqual(0, self.new_task()[1].returncode)

    def test_agreed_rights_are_not_overwritten(self):
        agents = self.project / "AGENTS.md"
        agents.write_text("# Проект\n\n## Договорённости\n\n- Делаю сам: коммиты\n", encoding="utf-8")
        self.assertIn("уже есть", self.skip_all()[1])
        self.assertIn("Делаю сам: коммиты", agents.read_text(encoding="utf-8"))

    def test_return_to_one_stage_after_skipping_all(self):
        self.skip_all()
        self.assertIn("Этап 5 из 15: продукт", self.run_command("stage", "--back", "продукт")[1])
        self.write("product.md")
        self.assertIn("Все этапы", self.done("собрал")[1])
        card = (self.project / "conflicts.md").read_text(encoding="utf-8")
        self.assertIn("Этап «продукт» пройден", card)
        self.assertIn("Статус: открыт", card)
        self.assertNotIn("Проект подключён, пропущено: продукт", self.report())

    def test_time_of_every_stage_is_recorded(self):
        self.done()
        items = json.loads((self.init / "stages.json").read_text(encoding="utf-8"))
        self.assertEqual("пароли", items[-1]["name"])
        self.assertLessEqual(items[-1]["started"], items[-1]["finished"])

    def test_forgotten_stage_is_named(self):
        self.done()
        self.assertIn("права", check_stages(self.init)[0])

    def test_records_must_reach_storage(self):
        store = Path(self.temp.name) / "notes.git"
        subprocess.run(["git", "init", "-q", "--bare", str(store)], check=True)
        self.assertIn("нет своего git", check_records_pushed(self.project, str(store))[0])
        git = ["git", "-C", str(self.project), "-c", "user.name=t", "-c", "user.email=t@example.test", "-c", "commit.gpgsign=false"]
        subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run([*git, "commit", "-qm", "x"], check=True)
        self.assertIn("не отправлены", check_records_pushed(self.project, str(store))[0])
        subprocess.run([*git, "push", "-q", str(store), "HEAD:main"], check=True)
        self.assertEqual([], check_records_pushed(self.project, str(store)))
        (self.project / "spec.md").write_text("новое", encoding="utf-8")
        self.assertIn("не закоммичены: spec.md", check_records_pushed(self.project, str(store))[0])

    def test_return_to_skipped_stage_closes_its_card(self):
        while "Все этапы" not in self.run_command("stage")[1]:
            self.skip()
        opened = (self.project / "conflicts.md").read_text(encoding="utf-8").count("Статус: открыт")
        self.assertEqual(2, self.run_command("stage", "--back", "выкатка")[0])
        self.assertIn("Этап 13 из 15: права", self.run_command("stage", "--back", "права")[1])
        self.assertIn("права", check_stages(self.init)[0])
        self.assertIn("Все этапы", self.done("договорились")[1])
        card = (self.project / "conflicts.md").read_text(encoding="utf-8").split(": права\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("Статус: разрешён", card)
        self.assertEqual(opened - 1, (self.project / "conflicts.md").read_text(encoding="utf-8").count("Статус: открыт"))

    def test_scanner_sees_login_with_slash(self):
        for line in ("SSH: deploy / aB3dE5gH7j", "Вход: admin / qwerty12345", "пароль: s3cret99"):
            self.assertTrue(labelled(line), line)
        for line in ("вход: app/main.py", "база: PostgreSQL 15 / 16", "SSH: по ключу", "доступ — чтение/запись"):
            self.assertFalse(labelled(line), line)


if __name__ == "__main__":
    unittest.main()
