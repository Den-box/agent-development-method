import json
import re
import subprocess
import sys
import unicodedata
import hashlib
import html
import shutil
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

from check_test_tree import compare_snapshot
from red import why_not_red

OFFICE_SUFFIXES = {".docx", ".docm", ".xlsx", ".xlsm", ".pptx", ".odt", ".ods", ".odp"}
UNREADABLE_SUFFIXES = {".pdf", ".doc", ".xls", ".ppt"}
SENSITIVE_EXCLUDED_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
AGENT_TERMS = re.compile(r"агент|методик|пакет|claude|gemini|codex|deepseek|kimi", re.IGNORECASE)
SECRET_NAME = r"(password|passwd|token|secret|api[_-]?key|private[_-]?key)"
SECRET_ASSIGNMENT = re.compile(rf"(?i){SECRET_NAME}\s*[:=]\s*([^\s#]+)")
# Имя и рядом строка в кавычках: password = "…", token: str = "…", {"token": "…"}.
SECRET_LITERAL = re.compile(rf"""(?i){SECRET_NAME}["'\]]*\s*(?::\s*[\w\[\]|., ]+?=|:=|=>|={{1,3}}|:)\s*(?:secret\w*\()?[fbru]{{0,2}}(["'`])([^\s"'`]+)\2""")
# В коде без кавычек стоит не значение, а выражение: token = make_token(), token: str.
SOURCE_SUFFIXES = set(
    ".py .pyi .js .jsx .mjs .cjs .ts .tsx .vue .svelte .html .java .kt .kts .scala .groovy .gradle .go .rs .rb .php .cs .fs .vb .swift .dart "
    ".c .h .cc .cpp .hpp .m .ex .exs .erl .lua .r .jl .clj .sql .tf .tfvars .toml".split()
)
# То же самое в документах и журналах: вызов функции или название типа — не пароль.
EXPRESSION = re.compile(r"(?i)^(?:[a-z_][\w.]*\(.*|(?:str|string|text|bool|boolean|int|integer|number|none|nil|undefined|true|false|optional|required|any)\b(?![\w-]).*)$")
TRAILER = re.compile(r"(?i)[a-z]+(?:-[a-z]+)*-by:\s")
URI_SECRET = re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://([^\s:/@]+):([^\s/@]+)@([^\s]+)")
SCALE_LAYERS = {
    "1": ("business-analysis.md, product.md", "business-analysis, product-analysis"),
    "2": ("product.md, design.md", "product-analysis, interface-design"),
    "3": ("product.md, spec.md", "product-analysis, system-analysis"),
    "4": ("Контракт", "system-analysis"),
    "5": ("spec.md, architecture.md", "system-analysis, technical-design"),
    "6": ("spec.md, environment.md", "system-analysis, technical-design, security"),
    "7": ("spec.md", "system-analysis"),
    "8": ("environment.md, architecture.md, runbook.md", "technical-design, release-and-observe"),
}
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PEM = re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")
PHONE = re.compile(r"(?<![A-Za-z0-9])(?:\+7|8)[\s(]?\d{3}[)\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}(?![A-Za-z0-9])")
CARD = re.compile(r"(?<![A-Za-z0-9])(?:\d[ -]?){13,19}(?![A-Za-z0-9])")
INN = re.compile(r"(?<![A-Za-z0-9])\d{10}(?![A-Za-z0-9])|(?<![A-Za-z0-9])\d{12}(?![A-Za-z0-9])")
SNILS = re.compile(r"(?<![A-Za-z0-9])\d{3}[\s-]?\d{3}[\s-]?\d{3}[\s-]?\d{2}(?![A-Za-z0-9])")
CARD_FIELDS = {
    "Маршрут": "мелочь, правка или фича",
    "Готово, когда": "результат, который можно проверить",
    "Не входит": "что не делаем",
    "Решения человека": "кто, когда и что решил, или «не понадобились»",
    "Исключения из договорённостей": "«нет» или что разрешено только в этой задаче, кто и когда разрешил",
    "Меняет функции": "ставит команда mark: какие, «нет» и почему, или событие мелкого бага и его тест",
}
EXCEPTIONS, CHANGES = "Исключения из договорённостей", "Меняет функции"
# Единственный список разделов проекта. METHOD, шаблоны и итог подключения сверяются с ним тестом.
SECTIONS = (
    "Бизнес", "Продукт", "Экраны", "Требования", "Архитектура", "Код и ревью",
    "Сборка и тесты", "Стенд и приёмка", "Выкатка", "Наблюдение", "Сопровождение",
)
# Записи, сделанные до переименования, читаются как новые.
OLD_SECTIONS = {"Бизнес-анализ": "Бизнес", "Продуктовая аналитика": "Продукт", "Дизайн-макеты": "Экраны", "Системная аналитика": "Требования"}
# Зачем нужен каждый раздел: человек видит полный набор, а не только названия.
ABOUT = (
    "зачем продукт и для кого", "кто пользуется и что делает", "как это выглядит", "правила, данные, ответы",
    "как устроено и почему так", "кто пишет, кто проверяет", "что проверяется само", "где смотрят и кто принимает",
    "порядок, откат, копия", "сбои и польза: как узнаём", "кто чинит и обновляет",
)
MARKS = ("есть", "частично", "открытый вопрос", "не нужно")
# Статусы документа. «Позже» — ещё не собирали: соберёт скилл слоя, когда слой заденет задача.
LATER = "позже"
# «Не нужен» — предмета у проекта нет: например, нет экранов или другим программам нечего обещать. «Отключён» — человек не хочет.
NEEDLESS_DOC = "не нужен"
DOCUMENT_STATUSES = ("создан", LATER, "дыра", "отключён", NEEDLESS_DOC, "нет ответа")
# Что проект обещает другим программам: слово, с которого начинается вторая колонка строки «Контракт» → что в документе.
CONTRACT = "Контракт"
CONTRACT_KINDS = {
    "чужой API": "что отвечает чужой сервер", "API": "запросы и ответы", "события": "что приходит и уходит", "файлы": "формат обмена",
    "команды": "команды и ключи", "библиотека": "функции для чужого кода",
}
# Какой раздел карты описывает документ: пометка «есть» не должна спорить с дырой в документе.
DOCUMENT_SECTIONS = {
    "business-analysis.md": 1, "vision.md": 1, "product.md": 2, "design.md": 3, "spec.md": 4, "Контракт": 4, "architecture.md": 5,
}
# Один документ на три раздела: как выкатывают, как узнают о сбое и кто чинит.
RUNBOOK, RUNBOOK_SECTIONS = "runbook.md", (9, 10, 11)
# «О системе» — почти целиком ссылки: это уже записано в других документах.
RUNBOOK_PARTS = ("О системе", "Выкатка", "Наблюдение", "Сопровождение")
RUNBOOK_BASIS = ("ссылка", "проверено", "сказал", "открытый вопрос", "не нужно")
# В чём записывают решение раздела; у остальных разделов своего документа нет.
LAYER_DOCUMENTS = {
    number: tuple(name for name, section in DOCUMENT_SECTIONS.items() if section == number) + (("environment.md",) if number == 5 else ())
    for number in range(1, 6)
}
# Тот же раздел, если таблица масштаба называет скилл, а не документ.
SKILL_SECTIONS = {
    "business-analysis": 1, "product-analysis": 2, "interface-design": 3, "system-analysis": 4, "technical-design": 5, "release-and-observe": 9,
}
AGREEMENT_FIELDS = ("Делаю сам", "Сначала спрашиваю", "Готовлю, отправляет человек", "Никогда", "Кого спрашивать", "Правила компании", "Согласовано")
QUESTION_IDS = [str(index) for index in range(1, 9)]
STAGE_STEPS = {
    "ask": ["0"],
    "after-a": ["0"],
    "after-e": ["0", "A"],
    "package": ["0", "A", "E", "J"],
}


def normalize(value):
    value = unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")
    return " ".join(re.sub(r"[^\w]+", " ", value, flags=re.UNICODE).split())


def luhn(value):
    digits = [int(char) for char in value if char.isdigit()]
    total = 0
    for index, digit in enumerate(reversed(digits)):
        if index % 2:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def inn_valid(value):
    digits = [int(char) for char in value]
    if len(digits) == 10:
        weights = [2, 4, 10, 3, 5, 9, 4, 6, 8]
        return sum(a * b for a, b in zip(weights, digits)) % 11 % 10 == digits[-1]
    if len(digits) == 12:
        first = sum(a * b for a, b in zip([7, 2, 4, 10, 3, 5, 9, 4, 6, 8], digits)) % 11 % 10
        second = sum(a * b for a, b in zip([3, 7, 2, 4, 10, 3, 5, 9, 4, 6, 8], digits)) % 11 % 10
        return first == digits[-2] and second == digits[-1]
    return False


def snils_valid(value):
    digits = [int(char) for char in value]
    number = int("".join(map(str, digits[:9])))
    return number > 1001998 and number % 101 == int("".join(map(str, digits[9:])))


def split_request(text):
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+", text) if part.strip()]


def load_json(path, default=None):
    return json.loads(Path(path).read_text(encoding="utf-8")) if Path(path).is_file() else default


def full_sha(repo, sha):
    return subprocess.check_output(["git", "-C", str(repo), "rev-parse", sha], encoding="utf-8", errors="replace").strip()


def impact_answers(workspace):
    """Ответы на восемь вопросов: номер → ответ. «да» и «нет» принимаются наравне с yes и no."""
    impact = load_json(Path(workspace) / "impact.json", {}) or {}
    words = {"да": "yes", "нет": "no"}
    found = {}
    for answer in impact.get("answers", []):
        question = str(answer.get("question", "")).split(".")[0].strip()
        value = str(answer.get("answer", "")).strip().lower()
        found[question] = {**answer, "question": question, "answer": words.get(value, value)}
    return found


def check_request(workspace, stage="package"):
    workspace = Path(workspace)
    errors = []
    request_path = workspace / "request.txt"
    requirements_path = workspace / "requirements.json"
    if not request_path.is_file() or not requirements_path.is_file():
        return ["Нет request.txt или requirements.json"]
    request = request_path.read_text(encoding="utf-8")
    requirements = load_json(requirements_path, [])
    if not isinstance(requirements, list) or not requirements:
        return ["requirements.json должен содержать непустой список"]
    package_path = workspace / "package.md"
    if stage == "package" and not package_path.is_file():
        return ["Нет package.md с итогами требований"]
    package_text = package_path.read_text(encoding="utf-8") if package_path.is_file() else ""
    remaining = list(split_request(request))
    for requirement in requirements:
        source = requirement.get("source", "").strip()
        criterion = requirement.get("criterion", requirement.get("result", "")).strip()
        if not source or not criterion:
            errors.append(f"{requirement.get('id', '<без ID>')}: нет источника или критерия")
            continue
        if stage == "package" and not requirement.get("result", "").strip():
            errors.append(f"{requirement['id']}: нет итога")
        if stage == "package" and requirement["id"] not in package_text:
            errors.append(f"{requirement['id']}: нет итога в package.md")
        # Одна фраза человека может дать несколько критериев: «да, всё верно» относится ко всему списку.
        fitting = [sentence for sentence in split_request(request) if normalize(source) in normalize(sentence)]
        first = next((sentence for sentence in fitting if sentence in remaining), None)
        if first:
            remaining.remove(first)
        if not fitting:
            errors.append(f"{requirement.get('id', '<без ID>')}: источник не найден в запросе")
        if requirement.get("restored") and stage in {"after-a", "after-e"}:
            has_yes = any(answer.get("answer") == "yes" for answer in impact_answers(workspace).values())
            if has_yes and not requirement.get("approved_by"):
                errors.append(f"{requirement.get('id', '<без ID>')}: восстановленный критерий не подтверждён человеком до тестов")
    errors.extend(f"Запрос без Т-N: {sentence}" for sentence in remaining)
    return errors


def check_work_mode(workspace):
    mode = load_json(Path(workspace) / "mode.json", {})
    if mode.get("work_mode") not in {"пачкой", "по шагам"}:
        return ["Не записан режим работы: пачкой или по шагам"]
    return []


def check_steps(workspace, stage):
    if stage == "init":
        return []
    workspace = Path(workspace)
    path = workspace / "steps.json"
    if not path.is_file():
        return ["Нет steps.json с отметками шагов"]
    steps = load_json(path, [])
    if not isinstance(steps, list):
        return ["steps.json должен содержать список шагов"]
    required = STAGE_STEPS[stage]
    by_id = {step.get("step"): step for step in steps}
    errors = []
    for step_id in required:
        step = by_id.get(step_id)
        if not step:
            errors.append(f"Шаг {step_id} не отмечен")
            continue
        status = step.get("status")
        if status == "done":
            evidence = step.get("evidence")
            if not evidence:
                errors.append(f"Шаг {step_id}: нет доказательства")
                continue
            evidence_path = (workspace / evidence).resolve()
            try:
                evidence_path.relative_to(workspace.resolve())
            except ValueError:
                errors.append(f"Шаг {step_id}: доказательство за пределами рабочей папки")
                continue
            if not evidence_path.is_file():
                errors.append(f"Шаг {step_id}: файл доказательства не существует")
            if step.get("exit_code") is not None and step.get("exit_code") != 0:
                errors.append(f"Шаг {step_id}: проверка завершилась кодом {step['exit_code']}")
            if step.get("command") and not step.get("sha"):
                errors.append(f"Шаг {step_id}: у прогона нет SHA")
        elif status == "not_applicable":
            if not step.get("reason"):
                errors.append(f"Шаг {step_id}: нет причины неприменимости")
        else:
            errors.append(f"Шаг {step_id}: недопустимый статус {status}")
    return errors


def between(repo, base, sha, head):
    """Коммит ветки задачи до последнего: на нём лежит пустая заготовка, а решения ещё нет."""
    is_ancestor = lambda old, new: subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", old, new], capture_output=True).returncode == 0
    return sha != head and is_ancestor(base, sha) and is_ancestor(sha, head)


def check_tests(workspace, repo=None, base=None):
    workspace = Path(workspace)
    evidence_path = workspace / "evidence.json"
    if not evidence_path.is_file():
        return ["Нет evidence.json с доказательствами проверок"]
    evidence = load_json(evidence_path, {})
    change_type = evidence.get("change_type", "new")
    if change_type == "documentation":
        return []
    if not repo or not base:
        return ["Для сверки прогонов с коммитами нужны repo и base"]
    base = full_sha(repo, base)
    errors = []
    head = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], encoding="utf-8", errors="replace").strip()
    expected = {
        "red": (base, 1, "Нет красного результата на старом поведении"),
        "green": (head, 0, "Нет зелёного результата на текущем коммите"),
        "before": (base, 0, "Проверки before не прошли"),
        "after": (head, 0, "Проверки after не прошли"),
    }
    keys = ("red", "green") if change_type in {"new", "defect"} else ("before", "after")
    for key in keys:
        expected_sha, expected_exit, missing_message = expected[key]
        runs = evidence.get(key, [])
        if not runs:
            errors.append(missing_message)
        for index, run in enumerate(runs):
            label = f"Прогон {key} {index + 1}"
            if run.get("exit_code") != expected_exit and not (key == "red" and run.get("exit_code") != 0):
                errors.append(f"{label}: ожидался {'ненулевой' if expected_exit else 'нулевой'} код выхода")
            if key == "red" and not run.get("output"):
                errors.append(f"{label}: нет вывода")
            if key == "red" and run.get("exit_code") != 0 and (reason := why_not_red(run, change_type)):
                errors.append(f"{label} не засчитан: {reason}")
            if not run.get("command"):
                errors.append(f"{label}: нет команды")
            if run.get("recorded_by") != "orchestrator":
                errors.append(f"{label}: не записан оркестратором")
            sha = run.get("sha", "")
            commit = subprocess.run(["git", "-C", str(repo), "cat-file", "-e", f"{sha}^{{commit}}"], capture_output=True)
            if not sha or commit.returncode != 0:
                errors.append(f"{label}: коммит {sha or 'не указан'} не существует")
            elif sha != expected_sha and not (key == "red" and between(repo, base, sha, head)):
                errors.append(f"{label}: SHA не совпадает с требуемым {expected_sha}; повтори старую команду `{run.get('command', '')}` с --reset, если она была ошибочной")
    manifest = workspace / "test-manifest.json"
    tests = workspace / "tests"
    if not manifest.is_file():
        errors.append("Нет test-manifest.json")
    else:
        differences = compare_snapshot(tests, manifest)
        if any(differences.values()):
            errors.append(f"Дерево тестов изменилось: {differences}")
    return errors


def luhn_or_placeholder(value):
    normalized = value.strip().strip("'\"").lower()
    if normalized in {"<...>", "...", "example", "placeholder", "null", "dummy", "changeme"}:
        return True
    if normalized.startswith(("${", "$", "<", "{{", "os.environ", "process.env", "system.getenv", "getenv", "env[")):
        return True
    return "environ" in normalized or "getenv" in normalized


def has_secret(line, path):
    """Рядом с именем стоит само значение. Одно слово password или token в коде — не находка: к ложным тревогам привыкают и пропускают настоящую."""
    for name, _, value in SECRET_LITERAL.findall(line):
        # «wrong-token», «password» — слова, а не значение; «password123» — уже значение.
        word = name.lower() in value.lower() and not re.search(r"\d", value)
        if len(value) > 3 and re.search(r"[A-Za-z0-9]", value) and not word and not luhn_or_placeholder(value):
            return True
    name = str(path).rsplit("/", 1)[-1].lower()
    if Path(name).suffix in SOURCE_SUFFIXES:
        return False
    settings = name.startswith(".env") or name.endswith(".env")
    return any(not luhn_or_placeholder(value) and (settings or re.search(r"[A-Za-z0-9]", value) and not EXPRESSION.match(value)) for _, value in SECRET_ASSIGNMENT.findall(line))


def sensitive_matches(text, path="<text>", allowed_email=None):
    findings = []
    for line_number, line in enumerate(text.splitlines(), 1):
        if has_secret(line, path):
            findings.append(f"{path}:{line_number}:секрет")
        for match in URI_SECRET.finditer(line):
            if not luhn_or_placeholder(match.group(2)):
                findings.append(f"{path}:{line_number}:пароль в адресе")
        email_line = line
        if allowed_email:
            email_line = EMAIL.sub(lambda match: "" if match.group(0).lower() == allowed_email.lower() else match.group(0), line)
        if EMAIL.search(email_line):
            findings.append(f"{path}:{line_number}:email")
        if PEM.search(line):
            findings.append(f"{path}:{line_number}:ключ")
        if PHONE.search(line):
            findings.append(f"{path}:{line_number}:телефон")
        for match in CARD.finditer(line):
            if luhn(match.group(0)):
                findings.append(f"{path}:{line_number}:карта")
                break
        for match in INN.finditer(line):
            if inn_valid(match.group(0)):
                findings.append(f"{path}:{line_number}:ИНН")
        for match in SNILS.finditer(line):
            if snils_valid(match.group(0)):
                findings.append(f"{path}:{line_number}:СНИЛС")
    return findings


def history_sensitive_matches(log_text):
    """Проверяет добавленные строки и тексты коммитов; авторы и подписи вида «…-by:» — не утечка."""
    findings = []
    commit = ""
    path = ""
    for line in log_text.splitlines():
        if line.startswith("commit "):
            commit = line.split()[1][:12]
            path = ""
        elif line.startswith("diff --git "):
            path = line.split(" b/")[-1]
        elif line.startswith("+") and not line.startswith("+++"):
            findings.extend(sensitive_matches(line[1:], f"{commit}:{path}"))
        elif not path and line.startswith("    ") and not TRAILER.match(line.strip()):
            findings.extend(sensitive_matches(line.strip(), f"{commit}:текст коммита"))
    return findings


def workspace_files(workspace):
    workspace = Path(workspace)
    if workspace.is_file():
        yield workspace
        return
    result = subprocess.run(["git", "-C", str(workspace), "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", "."], capture_output=True, encoding="utf-8", errors="replace")
    found = False
    if result.returncode == 0:
        for name in result.stdout.split("\0"):
            if name:
                path = workspace / name
                relative = path.relative_to(workspace)
                if path.is_file() and not any(part in SENSITIVE_EXCLUDED_DIRS for part in relative.parts):
                    found = True
                    yield path
    if found:
        return
    for path in sorted(workspace.rglob("*")):
        if path.is_file():
            relative = path.relative_to(workspace)
            if not any(part in SENSITIVE_EXCLUDED_DIRS for part in relative.parts):
                yield path


def office_text(path):
    """Текст документа Office или OpenDocument; None, если файл повреждён или защищён паролем."""
    try:
        with zipfile.ZipFile(path) as archive:
            parts = [archive.read(name).decode("utf-8", errors="replace") for name in archive.namelist() if name.endswith(".xml")]
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError):
        return None
    lines = re.sub(r"</(?:w:p|a:p|si|c|text:p|text:h)>|<(?:w:br|a:br|text:line-break)[^>]*/>", "\n", "\n".join(parts))
    return html.unescape(re.sub(r"<[^>]+>", "", lines))


def read_text(path):
    if path.suffix.lower() in OFFICE_SUFFIXES:
        return office_text(path)
    data = path.read_bytes()
    if b"\0" in data:
        return None
    return data.decode("utf-8", errors="replace")


def unchecked_documents(workspace):
    """Файлы, текст которых шаблоны не увидели, картинки тоже: молчать о них нельзя, иначе «не найдено» читается как «чисто»."""
    result = []
    for path in workspace_files(workspace):
        if path.suffix.lower() in UNREADABLE_SUFFIXES or read_text(path) is None:
            result.append(path.name if path == Path(workspace) else str(path.relative_to(workspace)))
    return result


def check_sensitive(workspace, repo=None, base=None, history=False, include_workspace=True):
    findings = []
    workspace = Path(workspace)
    if repo is None and history:
        if not (workspace / ".git").exists():
            raise ValueError(f"история не проверена: {workspace} — не корень git-репозитория; передай корень или --repo")
        repo = workspace
    expected = load_json(workspace / "mode.json", {}).get("expected_author", {})
    allowed_email = expected.get("email")
    if include_workspace:
        for path in workspace_files(workspace):
            text = None if path.suffix.lower() in UNREADABLE_SUFFIXES else read_text(path)
            if text is not None:
                findings.extend(sensitive_matches(text, path.name if path == workspace else str(path.relative_to(workspace)), allowed_email))
    if repo and base:
        diff = subprocess.run(["git", "-C", str(repo), "diff", "--unified=0", f"{base}...HEAD"], capture_output=True, encoding="utf-8", errors="replace", check=True).stdout
        # По файлам: в .env значение стоит без кавычек, в коде без кавычек стоит выражение.
        for part in re.split(r"(?m)^diff --git ", diff)[1:]:
            name = re.search(r"(?m)^\+\+\+ (?:b/)?(.+?)\t?$", part)
            added = "\n".join(line[1:] for line in part.splitlines() if line.startswith("+") and not line.startswith("+++"))
            findings.extend(sensitive_matches(added, f"diff {name.group(1).strip(chr(34)) if name else ''}"))
    if repo and history:
        log = subprocess.run(["git", "-C", str(repo), "log", "-p", "--all"], capture_output=True, encoding="utf-8", errors="replace")
        if log.returncode != 0:
            raise ValueError(f"история не проверена: git не прочитал {repo}")
        findings.extend(history_sensitive_matches(log.stdout))
        if shutil.which("gitleaks"):
            result = subprocess.run(["gitleaks", "detect", "-s", str(repo), "--log-opts=--all"], capture_output=True, encoding="utf-8", errors="replace")
            if result.returncode != 0:
                findings.append("gitleaks: история Git не прошла проверку")
    if include_workspace and shutil.which("gitleaks"):
        result = subprocess.run(["gitleaks", "detect", "--no-git", "-s", str(workspace)], capture_output=True, encoding="utf-8", errors="replace")
        if result.returncode != 0:
            findings.append("gitleaks: обнаружены потенциальные секреты")
    return list(dict.fromkeys(findings))


def agent_pattern(workspace):
    configured = load_json(Path(workspace) / "mode.json", {}).get("agent_terms")
    if configured:
        return re.compile("|".join(re.escape(term) for term in configured), re.IGNORECASE)
    return AGENT_TERMS


def check_invisible(workspace, repo=None, base=None):
    if not repo or not base:
        return []
    workspace = Path(workspace)
    errors = []
    branch = subprocess.run(["git", "-C", str(repo), "branch", "--show-current"], capture_output=True, encoding="utf-8", errors="replace", check=True).stdout.strip()
    pattern = agent_pattern(workspace)
    if pattern.search(branch):
        errors.append("Ветка содержит признак агента")
    commits = subprocess.run(["git", "-C", str(repo), "log", "--format=%B", f"{base}..HEAD"], capture_output=True, encoding="utf-8", errors="replace", check=True).stdout
    if pattern.search(commits):
        errors.append("Коммит содержит признак агента")
    mode = load_json(workspace / "mode.json", {})
    expected = mode.get("expected_author")
    if expected:
        authors = subprocess.run(["git", "-C", str(repo), "log", "--format=%an|%ae", f"{base}..HEAD"], capture_output=True, encoding="utf-8", errors="replace", check=True).stdout.splitlines()
        expected_pair = f"{expected.get('name')}|{expected.get('email')}"
        if any(author != expected_pair for author in authors):
            errors.append("Автор коммита не совпадает с разрешённым")
    changed = subprocess.run(["git", "-C", str(repo), "diff", "--name-only", f"{base}...HEAD"], capture_output=True, encoding="utf-8", errors="replace", check=True).stdout.splitlines()
    if mode.get("mode", "closed") == "closed":
        forbidden = [path for path in changed if path == "AGENTS.md" or path in {"CLAUDE.md", "GEMINI.md"} or path.startswith(("method/", "projects/"))]
        if forbidden:
            errors.append(f"Файлы методики в проекте: {forbidden}")
    diff = subprocess.run(["git", "-C", str(repo), "diff", "--unified=0", f"{base}...HEAD"], capture_output=True, encoding="utf-8", errors="replace", check=True).stdout
    added = "\n".join(line[1:] for line in diff.splitlines() if line.startswith("+") and not line.startswith("+++"))
    if pattern.search(added):
        errors.append("Diff содержит признак агента")
    mr_path = workspace / "mr.json"
    if mr_path.is_file() and pattern.search(mr_path.read_text(encoding="utf-8")):
        errors.append("Описание MR содержит признак агента")
    return errors


def check_agents(workspace, repo=None):
    workspace = Path(workspace)
    mode = load_json(workspace / "mode.json", {})
    if mode.get("mode", "closed") != "open":
        return []
    if not repo:
        return ["Открытый режим: нет репозитория для проверки AGENTS.md"]
    baseline_path = workspace / "agents-baseline.json"
    if not baseline_path.is_file():
        return ["Открытый режим: нет agents-baseline.json"]
    baseline = load_json(baseline_path, {})
    agents_path = Path(repo) / "AGENTS.md"
    if not agents_path.is_file():
        return ["В репозитории проекта нет AGENTS.md"]
    current_text = agents_path.read_text(encoding="utf-8")
    current_hash = hashlib.sha256(current_text.encode("utf-8")).hexdigest()
    errors = []
    if current_hash != baseline.get("sha256"):
        errors.append("AGENTS.md изменился с последнего подтверждения; нужен разбор изменений")
    normalized = normalize(current_text)
    for rule in baseline.get("protected_rules", []):
        if normalize(rule) not in normalized:
            errors.append(f"Из AGENTS.md исчезло защищённое правило: {rule}")
    return errors


def project_root(workspace):
    workspace = Path(workspace)
    return workspace.parent.parent if workspace.parent.name == "tasks" else workspace


def conflict_texts(workspace):
    workspace = Path(workspace)
    paths = [project_root(workspace) / "conflicts.md", workspace / "conflicts.md"]
    result = []
    seen = set()
    for path in paths:
        if path.is_file() and path not in seen:
            result.append(path.read_text(encoding="utf-8"))
            seen.add(path)
    return result


def with_titles(workspace, text):
    """К-3 → «Тесты стирают базу» (К-3): модель повторяет человеку то, что видит, а голый номер ему ничего не говорит."""
    titles = dict(heading.split(". ", 1) for body in conflict_texts(workspace) for heading, _ in conflict_cards(body))
    return re.sub(r"(?<![\w(-])К-\d+(?!\w)", lambda found: f"«{titles[found.group()]}» ({found.group()})" if found.group() in titles else found.group(), text)


# По этим полям карта проекта показывает то, что потом не исправить.
RISK, UNDO, WHEN, ANY_DAY = "Чем грозит", "Можно вернуть", "Когда", "в любой день"
SETTLED = ("разрешён", "принят как факт")


def card_field(body, field):
    """Значение поля карточки одной строкой; заготовка из шаблона — это пусто."""
    match = re.search(rf"(?m)^{re.escape(field)}:[ \t]*(.*)$", body)
    value = match.group(1).strip() if match else ""
    return "" if "<" in value and ">" in value or value.lower() in {"да / нет", "гггг-мм-дд / в любой день"} else value


def is_open(body):
    return not card_field(body, "Статус").lower().startswith(SETTLED)


def undo(body):
    """Можно ли вернуть, если случится: True, False или None — не записано."""
    value = card_field(body, UNDO).lower()
    return False if re.match(r"нет\b", value) else True if re.match(r"да\b", value) else None


def happens(body):
    """Когда может случиться: дата, «в любой день» или None — не записано."""
    value = card_field(body, WHEN).lower()
    if value.startswith(ANY_DAY):
        return ANY_DAY
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def check_consequences(heading, body):
    """У открытого вопроса сказано, чем он грозит, можно ли это вернуть и когда случится."""
    errors = [] if card_field(body, RISK) else [f"{heading}: нет поля {RISK}: что случится, одной фразой словами человека"]
    if undo(body) is None:
        errors.append(f"{heading}: «{UNDO}» — «да» или «нет»: если это случится, можно ли вернуть как было")
    if happens(body) is None:
        errors.append(f"{heading}: «{WHEN}» — дата ГГГГ-ММ-ДД или «{ANY_DAY}»")
    return errors


def conflict_cards(text):
    matches = list(re.finditer(r"(?m)^## (К-\d+\. .+)$", text))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        yield match.group(1), text[match.end():end]


def check_conflicts(workspace, stage="package"):
    texts = conflict_texts(workspace)
    if not texts:
        return ["Нет conflicts.md проекта или задачи"]
    cards = [card for text in texts for card in conflict_cards(text)]
    if not cards and stage == "init":
        return ["В conflicts.md нет карточек дыр"]
    errors = []
    seen = set()
    for heading, _ in cards:
        identifier = heading.split(".", 1)[0]
        if identifier in seen:
            errors.append(f"Номер карточки повторяется: {identifier}")
        seen.add(identifier)
    required = ("Тип", "Критичность", "Дата открытия", "Владелец", "Следующий шаг", "Срок", "Статус", "Решение")
    for heading, body in cards:
        for field in required:
            if not re.search(rf"(?m)^{re.escape(field)}:\s*\S+", body):
                errors.append(f"{heading}: нет поля {field}")
        # Требуем при подключении: старые карточки идущую задачу не останавливают, карта сама назовёт, сколько их.
        if stage == "init" and is_open(body):
            errors += check_consequences(heading, body)
        status = re.search(r"(?m)^Статус:\s*(.+)$", body)
        criticality = re.search(r"(?m)^Критичность:\s*(.+)$", body)
        deadline = re.search(r"(?m)^Срок:\s*(.+)$", body)
        if status and "открыт" in status.group(1) and criticality and criticality.group(1).lower() in {"production", "критические данные"} and deadline:
            try:
                overdue = date.fromisoformat(deadline.group(1).strip()) < date.today()
            except ValueError:
                errors.append(f"{heading}: срок не в формате ГГГГ-ММ-ДД")
            else:
                if overdue:
                    errors.append(f"{heading}: критическая дыра просрочена; закрыть, перенести срок или принять как факт")
    return errors


def card_value(workspace, field):
    path = Path(workspace) / "task.md"
    match = re.search(rf"(?m)^- {re.escape(field)}:[ \t]*(.*)$", path.read_text(encoding="utf-8")) if path.is_file() else None
    value = match.group(1).strip() if match else ""
    return "" if re.fullmatch(r"<.*>", value) else value


def task_exceptions(workspace):
    """Разрешённое только в этой задаче; пустая строка, если исключений нет."""
    value = card_value(workspace, EXCEPTIONS)
    return "" if value.strip(" .«»").lower() in {"", "нет", "исключений нет"} else value


def check_card(workspace):
    if not (Path(workspace) / "task.md").is_file():
        return ["Нет карточки task.md: заведи задачу командой start"]
    errors = [f"task.md: не заполнено «{field}»" for field in CARD_FIELDS if not card_value(workspace, field)]
    decision = card_value(workspace, "Решения человека")
    asked = any(answer.get("answer") == "yes" for answer in impact_answers(workspace).values())
    if decision and asked and not re.search(r"\d{4}-\d{2}-\d{2}", decision):
        errors.append("task.md: у «Решения человека» нет даты ГГГГ-ММ-ДД. Есть «да» на восемь вопросов — покажи «Готово, когда», дождись «да» человека и запиши, кто и когда его сказал")
    exceptions = task_exceptions(workspace)
    if exceptions and not re.search(r"\d{4}-\d{2}-\d{2}", exceptions):
        errors.append(f"task.md: у «{EXCEPTIONS}» нет даты ГГГГ-ММ-ДД; запиши, что разрешено, кто и когда разрешил")
    return errors


def document_rows(workspace):
    """Карта документов проекта: имя строчными → ячейки строки."""
    agents = project_root(workspace) / "AGENTS.md"
    lines = agents.read_text(encoding="utf-8").splitlines() if agents.is_file() else []
    rows = [[column.strip() for column in line.strip().strip("|").split("|")] for line in lines if line.startswith("|")]
    return {row[0].lower(): row for row in rows if len(row) >= 3}


def document_status(cell):
    """Статус из карты документов: «не нужен, сервер отдаёт страницы» → («не нужен», «сервер отдаёт страницы»)."""
    match = re.fullmatch(rf"({'|'.join(DOCUMENT_STATUSES)})(?:\s*[,.:;—–-]\s*(.*))?", cell.strip(), re.I)
    return (match.group(1).lower(), (match.group(2) or "").strip()) if match else ("", "")


def contract_kind(cell):
    return next((kind for kind in CONTRACT_KINDS if re.match(rf"{re.escape(kind)}(?!\w)", cell.strip(), re.I)), "")


def layer_disabled(workspace, document):
    rows = document_rows(workspace)
    statuses = [document_status(rows[name][2])[0] for name in (part.strip().lower() for part in document.split(",")) if name in rows]
    return bool(statuses) and all(status in {"отключён", NEEDLESS_DOC} for status in statuses)


def written(workspace, number, place):
    """Записано ли решение раздела там, где сказано. Пусто — да, иначе — чего не хватает: слова «записал» этого не доказывают."""
    project, rows = project_root(workspace), document_rows(workspace)
    for name in LAYER_DOCUMENTS[number]:
        row = rows.get(name.lower(), ["", "", ""])
        path = project / ("contract.md" if name == "Контракт" else name)
        elsewhere = [found for found in re.findall(r"[\w-][\w.-]*\.\w+", row[1]) if found != path.name]
        if not any(known.lower() in place.lower() for known in (name, path.name, *elsewhere)):
            continue
        if not path.is_file():
            # Документ компании лежит у неё, отсюда его не прочитать.
            return "" if row[2].lower() == "создан" and elsewhere else f"файла {path.name} нет"
        phrases = [phrase for pair in re.findall(r"«([^»]+)»|\"([^\"]+)\"", place) for phrase in pair if phrase]
        if not phrases:
            return f"в {path.name} не названо место: нужен заголовок или фраза оттуда в «кавычках»"
        text = normalize(path.read_text(encoding="utf-8"))
        return "" if any(normalize(phrase) in text for phrase in phrases) else f"в {path.name} нет «{phrases[0]}»"
    return "документ не назван"


def levels_written(workspace, question):
    """Закрытый уровень уже говорит, что решено и где записано: второй раз в impact.json это не нужно."""
    from tracking import CLOSED, LEVELS, OPEN, UNTOUCHED, read_table, sections_for

    states = {row[0]: row[1] for row in read_table(Path(workspace) / "task.md", LEVELS) or []}
    before = [states.get(SECTIONS[number - 1]) for number in sections_for(question) if number <= 5]
    after = [states.get(SECTIONS[number - 1]) for number in sections_for(question) if number > 5]
    # «Да» на вопрос и «не задевает» на всех его уровнях спорят друг с другом: хотя бы один уровень должен отвечать.
    return all(state in {CLOSED, UNTOUCHED} for state in before) and (CLOSED in before or bool({OPEN, CLOSED} & set(after)))


def check_impact(workspace, repo=None, base=None):
    workspace = Path(workspace)
    impact = load_json(workspace / "impact.json")
    if impact is None:
        return ["Нет impact.json с ответами на восемь вопросов"]
    errors = []
    by_id = impact_answers(workspace)
    cards = [card for text in conflict_texts(workspace) for card in conflict_cards(text)]
    for question in QUESTION_IDS:
        answer = by_id.get(question)
        if not answer or answer.get("answer") not in {"yes", "no"} or not answer.get("evidence"):
            errors.append(f"Вопрос {question}: нет ответа yes/no и доказательства")
            continue
        if answer["answer"] == "no":
            continue
        document, skill = SCALE_LAYERS[question]
        if question == "4" and document_status(document_rows(workspace).get(CONTRACT.lower(), ["", "", ""])[2])[0] == NEEDLESS_DOC:
            errors.append("Вопрос 4: задача меняет контракт, а в карте документов он «не нужен». Предмет появился — поправь строку «Контракт»: что это и статус")
            continue
        if layer_disabled(workspace, document):
            continue
        doc = answer.get("doc")
        hole = answer.get("hole")
        if doc:
            allowed_names = [part.strip() for part in document.split(",")]
            service_files = {"conflicts.md", "AGENTS.md", "steps.json", "impact.json", "mode.json", "evidence.json", "orchestration.json", "request.txt", "requirements.json", "package.md", "checks.json", "storage.json", "environment.json", "test-manifest.json"}
            if question != "4" and Path(doc).name not in allowed_names:
                errors.append(f"Вопрос {question}: {doc} не относится к документам слоя: {document}")
            elif question == "4" and Path(doc).name in service_files:
                errors.append(f"Вопрос {question}: {doc} — служебный файл, а не контракт")
            doc_path = (project_root(workspace) / doc).resolve()
            try:
                doc_path.relative_to(project_root(workspace).resolve())
            except ValueError:
                errors.append(f"Вопрос {question}: документ вне projects/<проект>/")
            else:
                if not doc_path.is_file():
                    errors.append(f"Вопрос {question}: документ не существует: {doc}")
        elif hole:
            matching = [body for heading, body in cards if heading.startswith(f"{hole}.")]
            if not matching:
                errors.append(f"Вопрос {question}: нет карточки {hole}")
            else:
                body = matching[0]
                if not re.search(r"(?m)^Чем закрыть:\s*\S+", body):
                    errors.append(f"{hole}: нет поля «Чем закрыть»")
                solution = re.search(r"(?m)^Решение:\s*(.+)$", body)
                if not solution or not solution.group(1).strip().lower().startswith(("закрыть сейчас", "записать", "принять")):
                    errors.append(f"{hole}: решение должно начинаться со слов закрыть сейчас, записать или принять")
        elif not levels_written(workspace, question):
            errors.append(f"Вопрос {question}: закрой его уровни в карточке или укажи doc либо hole; документ: {document}; скилл: {skill}")
    if repo and base:
        changed = subprocess.run(["git", "-C", str(repo), "diff", "--name-only", f"{base}...HEAD"], capture_output=True, encoding="utf-8", errors="replace", check=True).stdout.splitlines()
        allowed = set(impact.get("files", []))
        for path in changed:
            if path not in allowed:
                errors.append(f"Файл не назван в карте влияния: {path}")
    return errors


def check_package_impact(workspace):
    package_path = Path(workspace) / "package.md"
    if not package_path.is_file():
        return []
    text = package_path.read_text(encoding="utf-8")
    errors = []
    for answer in impact_answers(workspace).values():
        if answer.get("answer") != "yes":
            continue
        question = answer.get("question")
        if answer.get("doc") and answer["doc"] not in text:
            errors.append(f"Вопрос {question}: в пакете нет документа решения {answer['doc']}")
        if answer.get("hole") and answer["hole"] not in text:
            errors.append(f"Вопрос {question}: в пакете нет карточки {answer['hole']}")
    if task_exceptions(workspace) and not re.search(r"(?m)^- Исключения из договорённостей:[ \t]*[^<\s]", text):
        errors.append("В пакете нет строки «Исключения из договорённостей»: перечисли, что из разрешённого сделано")
    return errors


def agreements(workspace):
    """Договорённости с человеком из AGENTS.md проекта: поле → текст."""
    path = project_root(workspace) / "AGENTS.md"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    section = re.search(r"(?ms)^## Договорённости\s*$(.*?)(?=^## |\Z)", text)
    if not section:
        return {}
    found = {}
    for field in AGREEMENT_FIELDS:
        match = re.search(rf"(?m)^- {re.escape(field)}:[ \t]*(.+)$", section.group(1))
        if match and not re.fullmatch(r"<.*>", match.group(1).strip()):
            found[field] = match.group(1).strip()
    return found


def check_agreements(workspace):
    found = agreements(workspace)
    return [f"AGENTS.md проекта, «Договорённости»: не заполнено «{field}»" for field in AGREEMENT_FIELDS if field not in found]


def section_name(value):
    """Имя раздела или уровня, как оно называется сейчас: «Системная аналитика» → «Требования», номер остаётся."""
    number, name = re.match(r"\s*(\d+\.\s+)?(.*?)\s*$", value).groups()
    return (number or "") + next((new for old, new in OLD_SECTIONS.items() if old.lower() == name.lower()), name)


def project_sections(workspace):
    """Карта проекта из AGENTS.md: номер → ячейки строки."""
    path = project_root(workspace) / "AGENTS.md"
    found = {}
    for line in path.read_text(encoding="utf-8").splitlines() if path.is_file() else []:
        match = re.match(r"^\|\s*(\d+)\.\s", line)
        if match and 1 <= int(match.group(1)) <= len(SECTIONS):
            columns = [column.strip() for column in line.strip().strip("|").split("|")]
            found.setdefault(int(match.group(1)), [section_name(columns[0]), *columns[1:]])
    return found


def section_mark(columns):
    """Пометка и пояснение: «не нужно, интерфейса нет» → («не нужно», «интерфейса нет»)."""
    match = re.fullmatch(rf"({'|'.join(MARKS)})(?:\s*[,.:;—–-]\s*(.*))?", columns[-1] if len(columns) >= 5 else "", re.I)
    if not match or "<" in columns[-1]:
        return None, ""
    return match.group(1).lower(), (match.group(2) or "").strip()


def missing_documents(workspace):
    """Документы, записанные созданными в папке проекта, которых там нет: раздел → имя файла."""
    project = project_root(workspace)
    path = project / "AGENTS.md"
    missing = {}
    for line in path.read_text(encoding="utf-8").splitlines() if path.is_file() else []:
        columns = [column.strip() for column in line.strip().strip("|").split("|")] if line.startswith("|") else []
        if len(columns) < 3 or columns[0] not in (*DOCUMENT_SECTIONS, RUNBOOK) or columns[2] != "создан":
            continue
        name = "contract.md" if columns[0] == "Контракт" else columns[0]
        # Ссылку и путь в другой репозиторий отсюда не проверить; здесь — только то, что должно лежать рядом.
        local = columns[1].lower() in {"", "—", "-", "нет"} or re.search(rf"(?<![\w/.-]){re.escape(name)}(?![\w/])", columns[1])
        if local and not (project / name).is_file():
            missing.update(dict.fromkeys(document_sections(columns[0]), name))
    return missing


def document_sections(document):
    """Разделы карты, которые описывает документ."""
    return RUNBOOK_SECTIONS if document == RUNBOOK else (DOCUMENT_SECTIONS[document],)


def broken_link(workspace, place):
    """Ведёт ли ссылка куда-нибудь: `architecture.md «Части»`. Пусто — ведёт или проверить отсюда нельзя."""
    if re.search(r"https?://", place):
        return ""
    name = re.search(r"[\w/-][\w./-]*\.md\b", place)
    if not name:
        return "ссылка не называет документ: нужно, например, «architecture.md «Части»»"
    path = project_root(workspace) / name.group()
    if not path.is_file():
        row = document_rows(workspace).get(name.group().lower(), ["", "", ""])
        elsewhere = re.search(r"https?://", row[1]) or [found for found in re.findall(r"[\w-][\w.-]*\.\w+", row[1]) if found != path.name]
        return "" if row[2].lower() == "создан" and elsewhere else f"документа {name.group()} нет: запиши здесь сам или «открытый вопрос, К-N»"
    phrase = re.search(r"«([^»]+)»", place)
    if not phrase:
        return f"в {name.group()} не названо место: нужен заголовок или фраза оттуда в «кавычках»"
    return "" if normalize(phrase.group(1)) in normalize(path.read_text(encoding="utf-8")) else f"в {name.group()} нет «{phrase.group(1)}»"


def check_runbook(workspace):
    """Файл есть — в нём все части, ни одной пустой строки, у каждой сказано, откуда это известно, а ссылки ведут на место."""
    path = project_root(workspace) / RUNBOOK
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8")
    owner = re.search(r"(?m)^- Владелец:[ \t]*(\S.*)$", text)
    errors = [] if owner and not owner.group(1).startswith("<") else [f"{RUNBOOK}: не назван владелец. Спроси человека; не знает — «открытый вопрос, К-N»"]
    for part in RUNBOOK_PARTS:
        found = re.search(rf"(?ms)^## {part}[ \t]*$(.*?)(?=^## |\Z)", text)
        if not found:
            errors.append(f"{RUNBOOK}: нет части «{part}»")
            continue
        facts = True
        for line in found.group(1).splitlines():
            if line.startswith("### "):
                facts = False
            if not line.startswith("|") or set(line) <= set("|-: "):
                continue
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            where = f"{RUNBOOK}, «{part}», «{cells[0]}»"
            if any(not cell or re.search(r"<(?:\.\.\.|[а-яё«]|[\w-]+\.md)[^<>]*>", cell, re.I) for cell in cells):
                errors.append(f"{where}: строка не заполнена; не знаешь — «открытый вопрос, К-N»")
            elif facts and cells[0] != "Что":
                basis = cells[-1].lower()
                if not basis.startswith(RUNBOOK_BASIS):
                    errors.append(f"{where}: «Откуда известно» начни с одного из: {', '.join(RUNBOOK_BASIS)}")
                elif basis.startswith("ссылка") and broken_link(workspace, cells[1]):
                    errors.append(f"{where}: {broken_link(workspace, cells[1])}")
    return errors


def check_project_map(workspace):
    agents = project_root(workspace) / "AGENTS.md"
    if not agents.is_file():
        return ["Нет projects/<проект>/AGENTS.md с картой слоёв"]
    lines = agents.read_text(encoding="utf-8").splitlines()
    errors = []
    cards = [card for text in conflict_texts(workspace) for card in conflict_cards(text)]
    open_sections = {}
    for document in (*DOCUMENT_SECTIONS, RUNBOOK):
        row = next((line for line in lines if line.startswith("|") and len(line.strip().strip("|").split("|")) >= 3 and line.strip().strip("|").split("|")[0].strip().lower() == document.lower()), None)
        if not row:
            # У проектов, подключённых раньше, строки runbook.md нет: её добавит первая задача про выкатку.
            if document != RUNBOOK:
                errors.append(f"В карте документов нет строки {document}")
            continue
        columns = [column.strip() for column in row.strip().strip("|").split("|")]
        status, reason = document_status(columns[2]) if len(columns) > 2 else ("", "")
        if not status:
            errors.append(f"{document}: статус должен быть одним из: {', '.join(DOCUMENT_STATUSES)}")
            continue
        if status == NEEDLESS_DOC and not reason:
            errors.append(f"{document}: у «{NEEDLESS_DOC}» напиши через запятую, почему")
        if columns[2] in {"дыра", "нет ответа", LATER}:
            open_sections.update(dict.fromkeys(document_sections(document), (document, columns[2])))
        if columns[2] in {"дыра", "нет ответа"}:
            matching = [body for heading, body in cards if document.lower() in (heading + body).lower()]
            if not matching:
                errors.append(f"{document}: нужна карточка с именем документа в заголовке или тексте")
            elif not re.search(r"(?m)^Чем закрыть:\s*\S+", matching[0]):
                errors.append(f"{document}: в карточке нет «Чем закрыть»")
    errors += [f"{name}: записан созданным, а файла в папке проекта нет; укажи, где он лежит, или поставь «дыра»" for name in dict.fromkeys(missing_documents(workspace).values())]
    sections = project_sections(workspace)
    for number, name in enumerate(SECTIONS, 1):
        columns = sections.get(number)
        if not columns:
            errors.append(f"В карте проекта нет раздела {number}. {name}")
            continue
        if columns[0] != f"{number}. {name}":
            errors.append(f"Раздел {number} называется «{name}», а не «{columns[0]}»: список один на всю методику")
        mark, reason = section_mark(columns)
        if mark is None or any("<" in column and ">" in column for column in columns):
            errors.append(f"Раздел {number}. {name}: не заполнена строка или пометка; пометки: {', '.join(MARKS)}")
        elif mark == "не нужно" and not reason:
            errors.append(f"Раздел {number}. {name}: у «не нужно» напиши через запятую, почему")
        elif mark == "есть" and number in open_sections:
            errors.append(f"Раздел {number}. {name}: пометка «есть», а у {open_sections[number][0]} статус «{open_sections[number][1]}»; поставь «частично» или «открытый вопрос»")
    return errors


def quality_run(workspace):
    """Прогон по 37 признакам из записей проекта: ошибки и строки итога. None — прогона не было."""
    journal = project_root(workspace) / "nfr.md"
    if not journal.is_file():
        return None
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "nfr" / "scripts"))
    from check_nfr import check_files

    return check_files(journal)


def quality_skipped(workspace):
    """Карточка о пропуске этапа со словами человека и датой."""
    for text in conflict_texts(workspace):
        for heading, body in conflict_cards(text):
            if re.search(r"пропущен\w* этап\w* подключения", heading.lower()) and "качеств" in heading.lower():
                return bool(re.search(r"(?mi)^Решение:\s*записать.*\d{4}-\d{2}-\d{2}", body))
    return False


def check_quality(workspace):
    result = quality_run(workspace)
    if result is None:
        from onboarding import deep

        # В коротком подключении качество не проверяют: это часть подробного разбора.
        if not deep(workspace) or quality_skipped(workspace):
            return []
        return ["Нет nfr.md: пройди этап «Что система выдерживает» по skills/nfr/SKILL.md. Человек пропустил этап — нужна карточка «Пропущен этап подключения: качество» с решением «записать», его словами и датой"]
    from onboarding import not_asked

    return result[0] + [f"Вопрос {item} записан, а человеку не задан. Спроси сейчас; нет ответа — запиши «спросил, ждёт, ГГГГ-ММ-ДД»" for item in not_asked(project_root(workspace))]


def reading_skipped(workspace):
    return any(item["name"] == "осмотр" for item in load_json(Path(workspace) / "stages.json", []) if item.get("status") == "пропущен")


def check_environment_init(workspace, repo=None):
    workspace = Path(workspace)
    mode = load_json(workspace / "mode.json")
    if mode is None:
        return ["Нет mode.json с режимом и цитатой согласия"]
    errors = []
    if not mode.get("mode_quote") or not mode.get("storage_quote"):
        errors.append("Режим и согласие хранения должны быть записаны цитатами человека")
    if not mode.get("approved_by") or not mode.get("approved_at"):
        errors.append("У согласия нет автора или даты")
    if reading_skipped(workspace):
        return errors
    if not (project_root(workspace) / "environment.md").is_file():
        errors.append(f"Нет {project_root(workspace) / 'environment.md'} с командами, которые сработали")
    environment = load_json(workspace / "environment.json")
    if environment is None:
        errors.append("Нет environment.json с проверенными командами")
        return errors
    commands = environment.get("commands", [])
    if not commands:
        errors.append("Нет команд setup/test/cleanup")
    if environment.get("cleanup") and not environment.get("guard_command"):
        errors.append("Для cleanup нет сторожа тестовой среды")
    if repo:
        if environment.get("guard_command"):
            guard = subprocess.run(environment["guard_command"], cwd=repo, shell=True, capture_output=True, encoding="utf-8", errors="replace")
            if guard.returncode != 0:
                errors.append("Сторож тестовой среды не подтвердил среду")
        for item in commands:
            result = subprocess.run(item.get("command", ""), cwd=repo, shell=True, capture_output=True, encoding="utf-8", errors="replace")
            expected = item.get("expected_exit", 0)
            if result.returncode != expected:
                errors.append(f"Команда {item.get('name')} завершилась кодом {result.returncode}")
    return errors


def check_records_pushed(project, remote):
    """Записи лежат в своём git и дошли до хранилища: слова «сохранил» этого не доказывают."""
    def git(*args):
        result = subprocess.run(["git", "-C", str(project), *args], capture_output=True, encoding="utf-8", errors="replace")
        return result.stdout.strip() if result.returncode == 0 else ""

    top = git("rev-parse", "--show-toplevel")
    if not top or Path(top).resolve() != Path(project).resolve():
        return [f"У записей нет своего git: git init в {project}, закоммить и отправь в хранилище"]
    # Папку задач меняет сама проверка, поэтому сверяем только документы проекта.
    changed = git("status", "--porcelain", "--", ".", ":!tasks")
    if changed:
        return [f"Записи изменены, но не закоммичены: {', '.join(line.split()[-1] for line in changed.splitlines())}. Закоммить и отправь в хранилище"]
    head = git("rev-parse", "HEAD")
    if not head or head not in git("ls-remote", remote):
        return [f"Записи не отправлены в хранилище: git -C {project} push {remote} HEAD"]
    return []


def check_storage_init(workspace, repo=None):
    storage = load_json(workspace / "storage.json")
    if storage is None:
        return ["Нет storage.json"]
    if storage.get("remote"):
        if not repo:
            return []
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(["git", "clone", "--no-checkout", storage["remote"], tmp], capture_output=True, encoding="utf-8", errors="replace")
            if result.returncode != 0:
                return ["Пробный clone хранилища записей не прошёл"]
        return check_records_pushed(project_root(workspace), storage["remote"])
    quote = storage.get("decision") or storage.get("quote")
    if quote and storage.get("approved_by") and storage.get("approved_at"):
        return []
    return ["Укажите закрытый remote или решение без него: цитату, автора и дату"]


def check_worktree(workspace, repo=None, base=None):
    if not repo or not base:
        return ["Для package нужны repo и base для проверки обхода"]
    workspace = Path(workspace)
    orchestration = load_json(workspace / "orchestration.json")
    if orchestration is None:
        return ["Нет orchestration.json с записями переходов"]
    commits = subprocess.run(["git", "-C", str(repo), "rev-list", "--ancestry-path", f"{base}..HEAD"], capture_output=True, encoding="utf-8", errors="replace", check=True).stdout.splitlines()
    recorded = set(orchestration.get("commits", []))
    errors = [f"Коммит мимо оркестратора: {sha}" for sha in commits if sha not in recorded]
    impact = load_json(workspace / "impact.json", {})
    allowed = set(impact.get("files", []))
    status = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], capture_output=True, encoding="utf-8", errors="replace", check=True).stdout.splitlines()
    for line in status:
        path = line[3:]
        if path not in allowed:
            errors.append(f"Неучтённое изменение рабочей копии: {path}")
    return errors


def file_digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def check_review_current(workspace, repo):
    if not repo:
        return ["Для сверки ревью с HEAD нужен repo"]
    steps = load_json(Path(workspace) / "steps.json", [])
    review = next((step for step in steps if step.get("step") == "J"), None)
    if not review or review.get("status") != "done":
        return []
    head = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], encoding="utf-8", errors="replace").strip()
    if review.get("sha") != head:
        return ["Нужна повторная проверка изменений: ревью записано на другой коммит"]
    report = Path(workspace) / str(review.get("evidence", ""))
    if review.get("report_sha256") and (not report.is_file() or file_digest(report) != review["report_sha256"]):
        return [f"Отчёт {report.name} изменили после того, как рецензент его записал. Автор отчёт не правит: пусть рецензент проверит его и запишет заново через record-step J. Ответы на замечания — в review-reply.md"]
    return []


def write_junit(workspace, result):
    suite = ET.Element("testsuite", name=f"method-{result['task']}-{result['stage']}", tests=str(len(result["checks"])))
    for check in result["checks"]:
        case = ET.SubElement(suite, "testcase", name=check["name"])
        if check.get("skipped"):
            ET.SubElement(case, "skipped")
        for error in check["errors"]:
            failure = ET.SubElement(case, "failure", message=error)
            failure.text = error
    runs = Path(workspace) / "runs"
    runs.mkdir(exist_ok=True)
    ET.ElementTree(suite).write(runs / f"{result['stage']}.xml", encoding="utf-8", xml_declaration=True)


def check_code_before_a(workspace, repo, base):
    if not repo or not base:
        return []
    steps = load_json(Path(workspace) / "steps.json", [])
    step_a = next((step for step in steps if step.get("step") == "A"), None)
    if step_a and step_a.get("status") == "done":
        return []
    commits = subprocess.check_output(["git", "-C", str(repo), "rev-list", "--ancestry-path", f"{base}..HEAD"], encoding="utf-8", errors="replace").splitlines()
    return ["Код уже написан до шага А: сначала запрос, критерии и holes"] if commits else []


def run_checks(workspace, stage="package", repo=None, base=None, history=False, skip=None, attempt=1, approved_by=None, approved_at=None, skip_reason=None):
    if attempt not in {1, 2, 3}:
        raise ValueError("attempt должен быть 1, 2 или 3")
    from adr import check_adr, check_base
    from events import check_events
    from schema import check_schema
    from security import check_security
    from tracing import check_trace
    from tracking import check_dive, check_levels, unanswered

    workspace = Path(workspace)
    checks = {}
    if stage in {"ask", "after-a"}:
        checks["answers"] = [f"Вопрос {question}: нет ответа да/нет с доказательством в impact.json" for question in unanswered(impact_answers(workspace))]
        checks["dive"] = check_dive(workspace)
    if stage == "after-a" and not (load_json(workspace / "runs" / "ask.json", {}) or {}).get("passed"):
        checks["ask"] = ["Разбор не проверен: сначала next --stage ask, потом разговор с человеком и только затем after-a"]
    if stage in {"ask", "after-a", "package"}:
        checks["levels"] = check_levels(workspace, stage)
    if stage in {"ask", "after-a", "package"}:
        checks["events"] = check_events(workspace, stage)
    if stage in {"after-a", "package"}:
        checks["request"] = check_request(workspace, stage)
        checks["work_mode"] = check_work_mode(workspace)
        checks["impact"] = check_impact(workspace, repo if stage == "after-e" else None, base if stage == "after-e" else None)
    if stage == "after-a":
        checks["card"] = check_card(workspace)
        checks["code_before_a"] = check_code_before_a(workspace, repo, base)
    if stage in {"after-e", "package"}:
        checks["tests"] = check_tests(workspace, repo, base)
    if stage != "init":
        checks["steps"] = check_steps(workspace, stage)
    workspace_findings = check_sensitive(workspace)
    project_findings = check_sensitive(
        repo,
        repo,
        None if stage == "init" else base,
        history if stage == "init" else False,
        include_workspace=stage == "init",
    ) if repo else []
    sensitive_findings = workspace_findings + project_findings
    checks["sensitive"] = workspace_findings if stage == "init" else sensitive_findings
    if stage in {"after-e", "package", "init"}:
        checks["invisible"] = check_invisible(workspace, repo, base)
    if stage in {"after-a", "package", "init"}:
        checks["agents"] = check_agents(workspace, repo)
        checks["conflicts"] = check_conflicts(workspace, stage)
    if stage == "after-e":
        checks["impact"] = check_impact(workspace, repo, base)
    if stage == "package":
        checks["worktree"] = check_worktree(workspace, repo, base)
        checks["review_head"] = check_review_current(workspace, repo)
        checks["package_impact"] = check_package_impact(workspace)
        checks["adr"] = check_adr(workspace)
        checks["trace"] = check_trace(workspace, repo)
        checks["security"] = check_security(workspace, repo, base)
        checks["schema"] = check_schema(workspace, repo, base)
    if stage in {"init", "package"}:
        checks["runbook"] = check_runbook(workspace)
    if stage == "init":
        from onboarding import check_essentials, check_stages, finished
        from owners import check_reviewer

        checks["environment_init"] = check_environment_init(workspace, repo)
        checks["storage_init"] = check_storage_init(workspace, repo)
        checks["project_map"] = check_project_map(workspace)
        checks["agreements"] = check_agreements(workspace)
        checks["reviewer"] = check_reviewer(workspace) if finished(workspace, "команда и процесс") else []
        checks["quality"] = check_quality(workspace)
        checks["stages"] = check_stages(workspace)
        checks["essentials"] = check_essentials(workspace)
        checks["base_decisions"] = check_base(workspace)
    allowed_skips = set(checks)
    unknown_skips = set(skip or []) - allowed_skips
    if unknown_skips:
        raise ValueError(f"Неизвестные проверки для пропуска: {sorted(unknown_skips)}")
    if skip and (not approved_by or not approved_at or not skip_reason):
        raise ValueError("Пропуск требует approved_by, approved_at и skip_reason")
    result_checks = []
    for name, errors in checks.items():
        skipped = name in set(skip or [])
        result_checks.append({"name": name, "passed": skipped or not errors, "skipped": skipped, "errors": [] if skipped else errors})
    result = {
        "task": workspace.name,
        "stage": stage,
        "attempt": attempt,
        "passed": all(check["passed"] for check in result_checks),
        "checks": result_checks,
        "instruments": {"sensitive": "gitleaks" if shutil.which("gitleaks") else "patterns"},
    }
    if skip:
        result["approval"] = {"approved_by": approved_by, "approved_at": approved_at, "reason": skip_reason}
    if stage == "init" and project_findings:
        result["warnings"] = project_findings
    output = workspace / "checks.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_junit(workspace, result)
    return result
