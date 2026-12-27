import json
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from check_test_tree import write_snapshot
from checks_core import SCALE_LAYERS, SECTIONS, check_agents, check_conflicts, check_impact, check_invisible, check_package_impact, check_project_map, check_request, check_sensitive, has_secret, check_steps, check_storage_init, check_tests, run_checks


class ChecksTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp.name) / "ORD-1"
        self.workspace.mkdir()
        (self.workspace / "request.txt").write_text("Добавь поле комментария. Напиши тесты.", encoding="utf-8")
        (self.workspace / "requirements.json").write_text(json.dumps([
            {"id": "T-1", "source": "Добавь поле комментария", "result": "Поле и миграция готовы", "trace": "нет: мелкая правка, правила не меняет"},
            {"id": "T-2", "source": "Напиши тесты", "result": "Тесты добавлены", "trace": "нет: это сами тесты"},
        ], ensure_ascii=False), encoding="utf-8")
        (self.workspace / "package.md").write_text("T-1: поле готово. T-2: тесты зелёные.", encoding="utf-8")
        (self.workspace / "tests").mkdir()
        (self.workspace / "tests" / "test_comment.py").write_text("assert True\n", encoding="utf-8")
        write_snapshot(self.workspace / "tests", self.workspace / "test-manifest.json")
        steps = []
        for step in ("0", "A", "B", "V", "G", "D", "E", "J", "Z"):
            steps.append({"step": step, "status": "done", "evidence": f"{step}.md"})
            (self.workspace / f"{step}.md").write_text("evidence", encoding="utf-8")
        (self.workspace / "steps.json").write_text(json.dumps(steps), encoding="utf-8")
        (self.workspace / "mode.json").write_text(json.dumps({"mode": "closed", "work_mode": "пачкой"}, ensure_ascii=False), encoding="utf-8")
        (self.workspace / "impact.json").write_text(json.dumps({
            "answers": [{"question": str(index), "answer": "no", "evidence": "baseline.md"} for index in range(1, 9)],
            "files": ["main.py"],
        }, ensure_ascii=False), encoding="utf-8")
        (self.workspace / "conflicts.md").write_text(
            "# Дыры\n\n## К-1. Тестовая дыра\nТип: дыра\nКритичность: обычная\nДата открытия: 2026-01-01\nВладелец: тест\nСледующий шаг: решено\nСрок: 2026-12-31\nСтатус: разрешён\nРешение: подтверждено\n",
            encoding="utf-8",
        )
        self.repo, self.base = self.make_repo("Update order logic")
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.repo, text=True).strip()
        for step in steps:
            if step["step"] == "J":
                step["sha"] = head
        (self.workspace / "steps.json").write_text(json.dumps(steps), encoding="utf-8")

    def write_valid_evidence(self):
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.repo, text=True).strip()
        (self.workspace / "evidence.json").write_text(json.dumps({
            "change_type": "new",
            "red": [{"command": "pytest", "exit_code": 1, "output": "missing field", "recorded_by": "orchestrator", "sha": self.base}],
            "green": [{"command": "pytest", "exit_code": 0, "output": "passed", "recorded_by": "orchestrator", "sha": head}],
        }), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_request_passes(self):
        self.assertEqual([], check_request(self.workspace))

    def test_request_finds_unmapped_sentence(self):
        (self.workspace / "requirements.json").write_text(json.dumps([
            {"id": "T-1", "source": "Добавь поле комментария", "result": "Готово"}
        ], ensure_ascii=False), encoding="utf-8")
        errors = check_request(self.workspace)
        self.assertTrue(any("Запрос без Т-N" in error for error in errors))

    def test_red_and_manifest_pass(self):
        self.write_valid_evidence()
        self.assertEqual([], check_tests(self.workspace, self.repo, self.base))

    def test_red_may_lie_on_an_empty_stub_but_not_on_the_solution(self):
        def red(sha, output="assert None == 'отменён'"):
            self.write_valid_evidence()
            path = self.workspace / "evidence.json"
            evidence = json.loads(path.read_text(encoding="utf-8"))
            evidence["red"][0] |= {"sha": sha, "output": output}
            path.write_text(json.dumps(evidence, ensure_ascii=False), encoding="utf-8")
            return check_tests(self.workspace, self.repo, self.base)

        def commit(text):
            (self.repo / "cancel.py").write_text(text, encoding="utf-8")
            subprocess.run(["git", "add", "cancel.py"], cwd=self.repo, check=True)
            subprocess.run(["git", "commit", "-qm", "Cancel"], cwd=self.repo, check=True)
            return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.repo, text=True).strip()

        stub = commit("def cancel(order):\n    return None\n")
        self.assertTrue(any("SHA не совпадает" in error for error in red(stub)), "на последнем коммите красного быть не может")
        head = commit("def cancel(order):\n    return 'отменён'\n")
        self.assertEqual([], red(stub))
        self.assertTrue(any("SHA не совпадает" in error for error in red(head)))
        error, = red(self.base, "ModuleNotFoundError: No module named 'cancel'")
        self.assertIn("не засчитан", error)
        self.assertIn("пустую заготовку", error)

    def test_missing_red_fails(self):
        (self.workspace / "evidence.json").write_text(json.dumps({"change_type": "new", "red": []}), encoding="utf-8")
        self.assertIn("Нет красного результата на старом поведении", check_tests(self.workspace, self.repo, self.base))

    def test_changed_test_tree_fails(self):
        self.write_valid_evidence()
        (self.workspace / "tests" / "test_comment.py").write_text("assert False\n", encoding="utf-8")
        self.assertTrue(any("Дерево тестов изменилось" in error for error in check_tests(self.workspace, self.repo, self.base)))

    def test_sensitive_does_not_print_values(self):
        secret = "private@example.com"
        (self.workspace / "notes.md").write_text(f"contact={secret}; token=abc123", encoding="utf-8")
        findings = check_sensitive(self.workspace)
        self.assertTrue(findings)
        self.assertNotIn(secret, " ".join(findings))

    def make_repo(self, message):
        repo = Path(self.temp.name) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.email", "dev@example.test"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.name", "Developer"], cwd=repo, check=True)
        (repo / "main.py").write_text("print('ok')\n", encoding="utf-8")
        subprocess.run(["git", "add", "main.py"], cwd=repo, check=True)
        subprocess.run(["git", "commit", "-qm", "Initial"], cwd=repo, check=True)
        base = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
        (repo / "main.py").write_text("print('changed')\n", encoding="utf-8")
        subprocess.run(["git", "add", "main.py"], cwd=repo, check=True)
        subprocess.run(["git", "commit", "-qm", message], cwd=repo, check=True)
        return repo, base

    def test_invisible_clean(self):
        self.assertEqual([], check_invisible(self.workspace, self.repo, self.base))

    def test_invisible_finds_agent(self):
        (self.repo / "main.py").write_text("print('agent')\n", encoding="utf-8")
        subprocess.run(["git", "add", "main.py"], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-qm", "Агент помог с заказом"], cwd=self.repo, check=True)
        self.assertTrue(check_invisible(self.workspace, self.repo, self.base))

    def test_run_writes_machine_result(self):
        self.write_valid_evidence()
        repo, base = self.repo, self.base
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
        (self.workspace / "orchestration.json").write_text(json.dumps({"stage": "package", "commits": [head]}), encoding="utf-8")
        result = run_checks(self.workspace, repo=repo, base=base)
        self.assertTrue(result["passed"])
        self.assertTrue((self.workspace / "checks.json").is_file())
        self.assertTrue((self.workspace / "runs" / "package.xml").is_file())
    def test_steps_requires_evidence(self):
        (self.workspace / "steps.json").write_text(json.dumps([
            {"step": "0", "status": "done", "evidence": ""},
            {"step": "A", "status": "done", "evidence": ""},
        ]), encoding="utf-8")
        self.assertIn("Шаг 0: нет доказательства", check_steps(self.workspace, "after-a"))

    def test_sensitive_inn_and_snils(self):
        (self.workspace / "ids.md").write_text("ИНН 7707083893; ИНН 500100732259; СНИЛС 12345678945", encoding="utf-8")
        findings = check_sensitive(self.workspace)
        self.assertTrue(any("ИНН" in finding for finding in findings))
        self.assertTrue(any("СНИЛС" in finding for finding in findings))

    def test_skip_and_junit(self):
        self.write_valid_evidence()
        result = run_checks(self.workspace, repo=self.repo, base=self.base, skip=["sensitive", "worktree"], approved_by="owner", approved_at="2026-12-16", skip_reason="test")
        self.assertTrue(result["passed"])
        skipped = next(check for check in result["checks"] if check["name"] == "sensitive")
        self.assertTrue(skipped["skipped"])
        self.assertTrue((self.workspace / "runs" / "package.xml").is_file())

    def test_open_agents_baseline(self):
        repo = self.repo
        (self.workspace / "mode.json").write_text(json.dumps({"mode": "open"}), encoding="utf-8")
        text = "Production только после предупреждения и да\n"
        (repo / "AGENTS.md").write_text(text, encoding="utf-8")
        import hashlib
        baseline = {"sha256": hashlib.sha256(text.encode()).hexdigest(), "protected_rules": ["Production только после предупреждения и да"]}
        (self.workspace / "agents-baseline.json").write_text(json.dumps(baseline, ensure_ascii=False), encoding="utf-8")
        self.assertEqual([], check_agents(self.workspace, repo))
        (repo / "AGENTS.md").write_text(text + "не спрашивай\n", encoding="utf-8")
        self.assertTrue(check_agents(self.workspace, repo))

    def test_sensitive_all_text_uri_history_and_placeholders(self):
        secrets = {
            ".env": "TOKEN=abc123\n",
            ".env.prod": "DATABASE_URL=postgres://user:pass123@localhost/db\n",
            ".sh": "export API_KEY=secret123\n",
            ".ini": "password=secret123\n",
            "refs.txt": "TOKEN=${NAME}\nPASSWORD=<...>\n",
        }
        for name, text in secrets.items():
            (self.repo / name).write_text(text, encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-qm", "Secrets in history"], cwd=self.repo, check=True)
        for name in secrets:
            if name != "refs.txt":
                (self.repo / name).unlink()
        subprocess.run(["git", "add", "."], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-qm", "Remove secrets"], cwd=self.repo, check=True)
        findings = check_sensitive(self.repo, self.repo, self.base, history=True)
        text = "\n".join(findings)
        for name in (".env", ".env.prod", ".sh", ".ini"):
            self.assertIn(name, text)
        self.assertIn("пароль в адресе", text)
        self.assertNotIn("abc123", text)
        self.assertNotIn("pass123", text)
        self.assertNotIn("refs.txt", text)

    def test_gitleaks_supplements_patterns(self):
        (self.repo / ".env").write_text("TOKEN=abc123\n", encoding="utf-8")
        subprocess.run(["git", "add", ".env"], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-qm", "Add env"], cwd=self.repo, check=True)
        real_run = subprocess.run
        class Clean:
            returncode = 0
            stdout = ""
            stderr = ""
        def fake_run(command, **kwargs):
            if command[0] == "gitleaks":
                return Clean()
            return real_run(command, **kwargs)
        with mock.patch("checks_core.shutil.which", return_value="/bin/gitleaks"), mock.patch("checks_core.subprocess.run", side_effect=fake_run):
            findings = check_sensitive(self.workspace, self.repo, self.base)
        self.assertTrue(any("diff" in finding for finding in findings))

    def test_secret_is_a_name_with_a_value(self):
        for path, line in (
            ("a.py", 'password = "qwerty123"'), ("a.py", "token: str = 'abc123'"), ("a.py", 'client(password="qwerty")'), ("a.py", 'if password == "qwerty123":'), ("a.js", "const apiKey = `sk123456`"),
            ("a.go", 'password := "qwerty1"'), ("a.rb", ':password => "qwerty1"'), ("a.py", 'password = SecretStr("qwerty123")'), ("n.json", '{"token": "abc123"}'),
            (".env", "TOKEN=abc123"), (".env.prod", "DB_PASSWORD=string"), (".env", "PASSWORD=ab(c12"), ("c.yml", "POSTGRES_PASSWORD: postgres"), ("n.md", "password: qwerty123"), ("Makefile", "password=qwerty"),
        ):
            self.assertTrue(has_secret(line, path), (path, line))

    def test_name_without_a_value_is_not_a_secret(self):
        for path, line in (
            ("a.py", "def _hash(token: str) -> str:"), ("a.py", "token = secrets.token_urlsafe(32)"), ("a.py", "order_id, token = _order(session, age=5)"), ("a.py", "def f(token=None):"),
            ("a.py", 'password = os.environ["DB_PASSWORD"]'), ("a.py", "password=password"), ("a.py", 'headers={"X-Token": "wrong-token"}'), ("a.ts", "password: string;"), ("a.go", 'Password string `json:"password"`'),
            ("a.html", '<input type="password" name="password">'), ("a.tf", "password = var.db_password"), ("n.md", "`token = secrets.token_urlsafe(32)`"), ("n.md", "token: str"), ("n.md", "issue_token: токен один раз"),
            (".env", "TOKEN=${NAME}"), ("c.yml", "token: ${{ secrets.GH }}"), ("ru.json", '"password": "Пароль"'),
        ):
            self.assertFalse(has_secret(line, path), (path, line))

    def test_diff_is_read_file_by_file(self):
        (self.repo / "login.py").write_text("token = make_token(user)\n", encoding="utf-8")
        (self.repo / ".env").write_text("TOKEN=abc123\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-qm", "Login"], cwd=self.repo, check=True)
        self.assertEqual(["diff .env:1:секрет"], check_sensitive(self.workspace, self.repo, self.base, include_workspace=False))

    def test_sensitive_skips_venv_and_node_modules(self):
        venv = self.workspace / ".venv" / "pkg.py"
        venv.parent.mkdir(parents=True)
        venv.write_text("password='secret123'\n", encoding="utf-8")
        modules = self.workspace / "node_modules" / "index.json"
        modules.parent.mkdir(parents=True)
        modules.write_text('{"token": "abc123"}\n', encoding="utf-8")
        self.assertEqual([], check_sensitive(self.workspace))

    def test_history_without_git_root_is_an_error(self):
        (self.repo / "nested").mkdir()
        for folder in (self.workspace, self.repo / "nested"):
            with self.subTest(folder=folder.name), self.assertRaisesRegex(ValueError, "история не проверена"):
                check_sensitive(folder, history=True)
        with self.assertRaisesRegex(ValueError, "история не проверена"):
            check_sensitive(self.workspace, repo=self.workspace, history=True)

    def test_history_reads_commit_messages_but_not_signatures(self):
        def commit(message):
            subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", message], cwd=self.repo, check=True)

        commit("Update\n\nCo-authored-by: Colleague <colleague@example.test>")
        self.assertEqual([], check_sensitive(self.repo, history=True))
        commit("Rotate\n\npassword=hidden_value_1")
        findings = check_sensitive(self.repo, history=True)
        self.assertEqual(1, len(findings))
        self.assertIn("текст коммита", findings[0])
        self.assertNotIn("hidden_value_1", findings[0])

    def test_gitleaks_checks_files_and_history(self):
        commands = []
        real_run = subprocess.run

        def run(command, *args, **kwargs):
            if command[0] != "gitleaks":
                return real_run(command, *args, **kwargs)
            commands.append(command)
            return subprocess.CompletedProcess(command, 0 if "--no-git" in command else 1)

        with mock.patch("checks_core.shutil.which", return_value="gitleaks"), mock.patch("checks_core.subprocess.run", side_effect=run):
            self.assertEqual([], check_sensitive(self.repo))
            findings = check_sensitive(self.repo, history=True)
        self.assertEqual(["gitleaks: история Git не прошла проверку"], findings)
        self.assertEqual([True, False, True], ["--no-git" in command for command in commands])

    def test_sensitive_does_not_flag_git_sha(self):
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.repo, text=True).strip()
        (self.workspace / "evidence.json").write_text(json.dumps({"red": [{"sha": self.base}], "green": [{"sha": head}]}), encoding="utf-8")
        self.assertFalse(any("карта" in finding or "ИНН" in finding or "СНИЛС" in finding for finding in check_sensitive(self.workspace)))

    def test_expected_author_email_only_exempt_in_workspace(self):
        (self.workspace / "mode.json").write_text(json.dumps({"expected_author": {"email": "dev@example.test"}}), encoding="utf-8")
        (self.workspace / "contacts.txt").write_text("dev@example.test\nother@example.test\n", encoding="utf-8")
        findings = check_sensitive(self.workspace)
        self.assertFalse(any("dev@example.test" in finding for finding in findings))
        self.assertTrue(any("email" in finding for finding in findings))

    def test_sensitive_does_not_read_phone_inside_git_sha(self):
        (self.workspace / "sha.md").write_text("fa89161234567d4127eb7d114d0a1bb86944909751e3", encoding="utf-8")
        self.assertFalse(any("телефон" in finding for finding in check_sensitive(self.workspace)))
        (self.workspace / "phone.md").write_text("Звонить: 8 916 123-45-67, +79161234567.", encoding="utf-8")
        self.assertTrue(any("phone.md" in finding and "телефон" in finding for finding in check_sensitive(self.workspace)))

    def test_conflicts_overdue_and_no_new_task_cards(self):
        self.assertEqual([], check_conflicts(self.workspace))
        (self.workspace / "conflicts.md").write_text(
            "# Дыры\n\n## К-2. Старый production\nТип: дыра\nКритичность: production\nДата открытия: 2026-01-01\nВладелец: тест\nСледующий шаг: решить\nСрок: 2026-01-02\nСтатус: открыт\nРешение: пока нет\n",
            encoding="utf-8",
        )
        self.assertTrue(any("просрочена" in error for error in check_conflicts(self.workspace)))

    def test_open_question_says_what_it_threatens(self):
        card = "# Дыры\n\n## К-2. Чистка\nТип: дыра\nКритичность: production\nДата открытия: 2026-01-01\nВладелец: тест\nСледующий шаг: решить\nСрок: 2099-12-31\nСтатус: {status}\nРешение: ожидается\n{more}"
        def errors(more, stage="init", status="открыт"):
            (self.workspace / "conflicts.md").write_text(card.format(more=more, status=status), encoding="utf-8")
            return check_conflicts(self.workspace, stage)
        self.assertEqual(3, len(errors("")))
        self.assertEqual([], errors("", "package"), "старые карточки идущую задачу не останавливают")
        self.assertEqual([], errors("", status="разрешён"))
        good = "Чем грозит: сотрёт лишнее\nМожно вернуть: нет\nКогда: 2099-01-05\n"
        self.assertEqual([], errors(good))
        self.assertEqual([], errors(good.replace("2099-01-05", "в любой день")))
        for old, new in (("нет", "наверное"), ("2099-01-05", "скоро"), ("сотрёт лишнее", "<что случится>"), ("нет", "да / нет")):
            with self.subTest(new=new):
                self.assertEqual(1, len(errors(good.replace(old, new, 1))))

    def test_impact_doc_hole_and_scale_mapping(self):
        impact = json.loads((self.workspace / "impact.json").read_text(encoding="utf-8"))
        impact["answers"][2] = {"question": "3", "answer": "yes", "evidence": "rule.md"}
        (self.workspace / "impact.json").write_text(json.dumps(impact), encoding="utf-8")
        errors = check_impact(self.workspace)
        self.assertTrue(any("system-analysis" in error for error in errors))
        (self.workspace / "spec.md").write_text("Требования", encoding="utf-8")
        impact["answers"][2]["doc"] = "spec.md"
        (self.workspace / "impact.json").write_text(json.dumps(impact), encoding="utf-8")
        self.assertEqual([], check_impact(self.workspace))
        del impact["answers"][2]["doc"]
        impact["answers"][2]["hole"] = "К-7"
        (self.workspace / "impact.json").write_text(json.dumps(impact), encoding="utf-8")
        (self.workspace / "conflicts.md").write_text(
            "# Дыры\n\n## К-7. Нет правил\nТип: дыра\nКритичность: обычная\nДата открытия: 2026-12-23\nВладелец: тест\nСледующий шаг: закрыть\nСрок: 2026-12-31\nСтатус: открыт\nРешение: принять\nЧем закрыть: system-analysis\n",
            encoding="utf-8",
        )
        self.assertEqual([], check_impact(self.workspace))
        (self.workspace / "AGENTS.md").write_text("| product.md | нет | отключён | — | — |\n| spec.md | нет | отключён | — | — |\n", encoding="utf-8")
        self.assertEqual([], check_impact(self.workspace))
        scale = (Path(__file__).resolve().parents[1] / "skills" / "scale" / "SKILL.md").read_text(encoding="utf-8")
        rows = re.findall(r"^\s*\| (\d)\. [^|]+ \| (.+) \| (.+) \|$", scale, re.M)
        actual = {number: (doc.replace("`", "").strip(), skill.replace("`", "").strip()) for number, doc, skill in rows}
        self.assertEqual(SCALE_LAYERS, actual)

    def test_needless_contract_disputes_with_task_that_changes_it(self):
        agents = self.workspace / "AGENTS.md"
        (self.workspace / "impact.json").write_text(json.dumps({"answers": [{"question": str(number), "answer": "yes" if number == 4 else "no", "evidence": "код"} for number in range(1, 9)]}), encoding="utf-8")
        agents.write_text("| Контракт | нет | не нужен, сервер сам отдаёт страницы | — | — |\n", encoding="utf-8")
        self.assertIn("Предмет появился", check_impact(self.workspace)[0])
        agents.write_text("| Контракт | нет | отключён | — | — |\n", encoding="utf-8")
        self.assertEqual([], check_impact(self.workspace))
        agents.write_text("| design.md | нет | не нужен | — | — |\n", encoding="utf-8")
        self.assertIn("design.md: у «не нужен» напиши через запятую, почему", check_project_map(self.workspace))

    def test_project_map_and_package_impact(self):
        documents = ("business-analysis.md", "vision.md", "product.md", "design.md", "spec.md", "Контракт", "architecture.md")
        rows = "\n".join(f"| {name} | источник | создан | проверено | подтверждено |" for name in documents)
        stages = "\n".join(f"| {number}. {name} | правило | роль | результат | есть |" for number, name in enumerate(SECTIONS, 1))
        (self.workspace / "AGENTS.md").write_text(f"{rows}\n{stages}\n", encoding="utf-8")
        self.assertEqual([], check_project_map(self.workspace))
        impact = json.loads((self.workspace / "impact.json").read_text(encoding="utf-8"))
        impact["answers"][2] = {"question": "3", "answer": "yes", "evidence": "rule.md", "doc": "spec.md"}
        (self.workspace / "impact.json").write_text(json.dumps(impact), encoding="utf-8")
        self.assertTrue(check_package_impact(self.workspace))
        (self.workspace / "package.md").write_text("Решение записано в spec.md", encoding="utf-8")
        self.assertEqual([], check_package_impact(self.workspace))

    def test_storage_without_remote_decision(self):
        (self.workspace / "storage.json").write_text(json.dumps({"remote": ""}), encoding="utf-8")
        self.assertTrue(check_storage_init(self.workspace))
        (self.workspace / "storage.json").write_text(json.dumps({"remote": "", "decision": "разрешаю локально", "approved_by": "owner", "approved_at": "2026-12-23"}), encoding="utf-8")
        self.assertEqual([], check_storage_init(self.workspace))


if __name__ == "__main__":
    unittest.main()
