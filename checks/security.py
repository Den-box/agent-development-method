"""Безопасность: в отчёте ревью есть ответ на каждую из десяти проверок."""
import re
import subprocess
from pathlib import Path

HEADING, REPORT, TEMPLATE = "Безопасность", "review.md", "skills/security/assets/security-review.md"
# Единственный список проверок. Скилл, справочник и шаблон таблицы сверяются с ним тестом.
CHECKLIST = (
    "Вход", "Права", "Чужие данные", "Ввод и запросы", "Файлы и внешние адреса",
    "Пароли и ключи", "Логи и ошибки", "Библиотеки", "Настройки прода", "Чужие команды агенту",
)
PASSED = "пройдено"
ANSWERS = (PASSED, "замечание", "неприменимо", "не проверено")
DOCUMENTS = {".md", ".txt", ".rst", ".adoc"}
# Списки библиотек с «текстовым» расширением: requirements.txt, CMakeLists.txt.
NOT_DOCUMENTS = re.compile(r"(?i)(requirements|constraints|cmakelists|robots)[^/]*\.txt$")


def code_changed(repo, base):
    diff = subprocess.run(["git", "-C", str(repo), "diff", "--name-only", "-z", f"{base}...HEAD"], capture_output=True, encoding="utf-8", errors="replace", check=True)
    return any(Path(name).suffix.lower() not in DOCUMENTS or NOT_DOCUMENTS.search(name) for name in diff.stdout.split("\0") if name)


def answers(text):
    """Строки таблицы: название проверки → ответ и место. Номер строки не важен."""
    section = re.search(rf"(?ms)^#+ {HEADING}[ \t]*$(.*?)(?=^#|\Z)", text)
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in (section.group(1) if section else "").splitlines() if line.lstrip().startswith("|")]
    return {row[1].strip("*` "): (row[2].strip("*` ").lower(), " ".join(row[3:])) for row in rows if len(row) >= 4}


def filled(place):
    return bool(re.search(r"\w", re.sub(r"<[^>]*>", "", place)))


def check_report(text):
    found = answers(text)
    if not found:
        return [f"В {REPORT} нет таблицы «{HEADING}». Менялся код — рецензент заполняет её по skills/security/SKILL.md, «Ревью»; заготовка — {TEMPLATE}"]
    errors = []
    for name in CHECKLIST:
        answer, place = found.get(name, ("", ""))
        if answer not in ANSWERS:
            errors.append(f"Безопасность, «{name}»: нет ответа. Подходит одно из: {', '.join(ANSWERS)}")
        elif not filled(place):
            errors.append(f"Безопасность, «{name}»: ответ «{answer}», а {'где это видно' if answer == PASSED else 'почему'} — не написано")
    return errors


def check_security(workspace, repo, base):
    """Верность ответов не проверяется: только то, что ни одну строку не пропустили."""
    report = Path(workspace) / REPORT
    if not repo or not base or not report.is_file() or not code_changed(repo, base):
        return []
    return check_report(report.read_text(encoding="utf-8"))
