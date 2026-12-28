import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "checks"), str(ROOT / "scripts")]

from card_fixture import review_text
from security import ANSWERS, CHECKLIST, TEMPLATE, check_report, check_security

SKILL = ROOT / "skills" / "security"


class ChecklistTest(unittest.TestCase):
    """Десять проверок названы одинаково везде, где их читают."""

    def names(self, path, pattern):
        return tuple(re.findall(pattern, (SKILL / path).read_text(encoding="utf-8"), re.M))

    def test_skill_reference_and_template_name_the_same_checks(self):
        self.assertEqual(CHECKLIST, self.names("SKILL.md", r"^\| \d+ \| ([^|]+) \|"))
        self.assertEqual(CHECKLIST, self.names("references/checks.md", r"^## \d+\. (.+)$"))
        self.assertEqual(CHECKLIST, self.names("assets/security-review.md", r"^\| \d+ \| ([^|]+) \|"))
        self.assertTrue((ROOT / TEMPLATE).is_file())

    def test_skill_names_the_same_answers(self):
        self.assertEqual(ANSWERS, self.names("SKILL.md", r"^- `([а-я ]+)` — "))

    def test_every_check_says_what_to_look_at_how_to_prove_and_where_from(self):
        text = (SKILL / "references" / "checks.md").read_text(encoding="utf-8")
        for name, body in zip(CHECKLIST, re.split(r"(?m)^## \d+\. .+$", text)[1:]):
            for part in ("**Смотри", "**Докажи", "**Источник:**", "**Неприменимо"):
                self.assertIn(part, body, name)


class ReportTest(unittest.TestCase):
    def test_full_table_passes(self):
        for answer in ANSWERS:
            self.assertEqual([], check_report(review_text("abc1234", answer)))

    def test_report_without_table_is_refused(self):
        errors = check_report("abc1234 — независимая проверка\n\nБезопасность проверил, всё хорошо.\n")
        self.assertEqual(1, len(errors))
        self.assertIn(TEMPLATE, errors[0])

    def test_copied_template_is_not_an_answer(self):
        errors = check_report((SKILL / "assets" / "security-review.md").read_text(encoding="utf-8"))
        self.assertEqual(len(CHECKLIST), len(errors))

    def test_missing_row_is_named(self):
        text = "\n".join(line for line in review_text("abc1234").splitlines() if "| Библиотеки |" not in line)
        self.assertEqual(["Безопасность, «Библиотеки»: нет ответа. Подходит одно из: " + ", ".join(ANSWERS)], check_report(text))

    def test_answer_outside_the_list_is_refused(self):
        self.assertIn("«Права»: нет ответа", check_report(review_text("abc1234").replace("| Права | пройдено |", "| Права | вроде ок |"))[0])

    def test_answer_without_place_or_reason_is_refused(self):
        for answer, asked in (("пройдено", "где это видно"), ("неприменимо", "почему"), ("не проверено", "почему")):
            for place in ("—", "", "<файл:строка>"):
                errors = check_report(review_text("abc1234", answer, place))
                self.assertEqual(len(CHECKLIST), len(errors), (answer, place))
                self.assertIn(asked, errors[0])


class ChangedCodeTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.workspace, self.repo = Path(temp.name) / "task", Path(temp.name) / "repo"
        self.workspace.mkdir()
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.email", "dev@example.test")
        self.git("config", "user.name", "Developer")
        self.base = self.commit("README.md")

    def git(self, *arguments):
        return subprocess.run(["git", "-C", str(self.repo), *arguments], check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, name):
        (self.repo / name).write_text("текст\n", encoding="utf-8")
        self.git("add", "--", name)
        self.git("commit", "-qm", "Change")
        return self.git("rev-parse", "HEAD")

    def review(self, text):
        (self.workspace / "review.md").write_text(text, encoding="utf-8")
        return check_security(self.workspace, self.repo, self.base)

    def test_documents_do_not_need_the_table(self):
        self.commit("описание.md")
        self.assertEqual([], self.review("abc1234 — проверка"))

    def test_code_and_library_lists_need_the_table(self):
        for name in ("main.py", "Dockerfile", "настройки.yml", "requirements.txt"):
            self.base = self.git("rev-parse", "HEAD")
            self.commit(name)
            self.assertTrue(self.review("abc1234 — проверка"), name)
            self.assertEqual([], self.review(review_text("abc1234")), name)

    def test_review_not_written_yet_is_not_a_security_error(self):
        self.commit("main.py")
        self.assertEqual([], check_security(self.workspace, self.repo, self.base))


class LibrariesTest(unittest.TestCase):
    """Сканер подставной: проверяется, что обёртка честно пересказывает его ответ."""

    def run_wrapper(self, code=None, repo=None):
        with tempfile.TemporaryDirectory() as folder:
            if code is not None:
                tool = Path(folder) / "osv-scanner"
                tool.write_text(f"#!/bin/sh\necho \"$@\"\nexit {code}\n", encoding="utf-8")
                tool.chmod(0o755)
            result = subprocess.run([sys.executable, str(ROOT / "checks" / "libraries.py"), repo or folder], env={"PATH": folder}, capture_output=True, encoding="utf-8")
            return result.returncode, result.stdout

    def test_no_tool_means_not_checked(self):
        code, output = self.run_wrapper()
        self.assertEqual(2, code)
        self.assertIn("НЕ ПРОВЕРЕНО: osv-scanner не установлен", output)
        self.assertIn("Сам не ставь", output)

    def test_scanner_answers(self):
        for scanner, wrapper, text in ((0, 0, "ПРОВЕРЕНО"), (1, 1, "НАЙДЕНЫ"), (128, 2, "НЕ ПРОВЕРЕНО"), (127, 2, "НЕ ПРОВЕРЕНО")):
            code, output = self.run_wrapper(scanner)
            self.assertEqual(wrapper, code, output)
            self.assertIn("scan source -r", output)
            self.assertTrue(output.splitlines()[-1].startswith(text), output)

    def test_wrong_folder_means_not_checked(self):
        code, output = self.run_wrapper(0, "/нет/такой/папки")
        self.assertEqual(2, code)
        self.assertIn("НЕ ПРОВЕРЕНО", output)


if __name__ == "__main__":
    unittest.main()
