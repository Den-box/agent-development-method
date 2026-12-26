"""Подключение по этапам: порядок, текст для человека и пропуск держит команда, а не память агента."""
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

METHOD = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(METHOD / "checks"), str(METHOD / "scripts")]

from checks_core import check_environment_init, check_quality, check_records_pushed
from onboarding import STAGES, check_stages, price, words_for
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
        for name in STAGES:
            with self.subTest(stage=name):
                self.assertTrue(price(name))
                if name != "пароли":
                    self.assertRegex(words_for(name), "(?i)пропустить")

    def test_stages_go_one_by_one(self):
        self.assertIn("Этап 1 из 8: пароли", self.run_command("stage")[1])
        self.assertIn("Этап 2 из 8: чтение проекта", self.done("нашёл два файла")[1])
        self.assertIn("Это даст вам вот что", self.run_command("stage")[1])

    def test_reading_needs_environment_file(self):
        self.done()
        code, output = self.done("прочитал")
        self.assertEqual(2, code)
        self.assertIn("environment.md", output)
        (self.project / "environment.md").write_text("pytest\n", encoding="utf-8")
        self.assertIn("Этап 3 из 8: документы", self.done("прочитал")[1])

    def test_skip_makes_card_and_tells_price(self):
        self.done()
        code, output = self.skip("потом")
        self.assertEqual(0, code, output)
        self.assertIn(price("чтение проекта"), output)
        card = (self.project / "conflicts.md").read_text(encoding="utf-8")
        self.assertIn("## К-1. Пропущен этап подключения: чтение проекта", card)
        self.assertIn(f"Решение: записать, «потом», Саша, {date.today().isoformat()}", card)
        self.assertNotIn("Нет команд", " ".join(check_environment_init(self.init)))

    def test_skip_is_decided_by_person(self):
        self.assertEqual(2, self.skip(words="")[0])
        self.assertEqual(2, self.skip(who="")[0])
        self.assertEqual(2, self.skip(until="потом")[0])
        self.assertFalse((self.init / "stages.json").exists())

    def test_all_stages_can_be_skipped_and_card_numbers_differ(self):
        for _ in STAGES:
            self.skip()
        self.assertEqual([], check_stages(self.init))
        self.assertEqual([], check_quality(self.init))
        self.assertIn(f"## К-{len(STAGES)}.", (self.project / "conflicts.md").read_text(encoding="utf-8"))
        self.assertIn("Все этапы", self.run_command("stage")[1])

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
        for _ in STAGES:
            self.skip()
        self.assertEqual(2, self.run_command("stage", "--back", "выкатка")[0])
        self.assertIn("Этап 6 из 8: права", self.run_command("stage", "--back", "права")[1])
        self.assertIn("права", check_stages(self.init)[0])
        self.assertIn("Все этапы", self.done("договорились")[1])
        card = (self.project / "conflicts.md").read_text(encoding="utf-8").split(": права\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("Статус: разрешён", card)
        self.assertEqual(7, (self.project / "conflicts.md").read_text(encoding="utf-8").count("Статус: открыт"))

    def test_scanner_sees_login_with_slash(self):
        for line in ("SSH: deploy / aB3dE5gH7j", "Вход: admin / qwerty12345", "пароль: s3cret99"):
            self.assertTrue(labelled(line), line)
        for line in ("вход: app/main.py", "база: PostgreSQL 15 / 16", "SSH: по ключу", "доступ — чтение/запись"):
            self.assertFalse(labelled(line), line)


if __name__ == "__main__":
    unittest.main()
