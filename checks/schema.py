"""Миграция в задаче: на ревью новый и старый код запускают на обеих схемах базы."""
import re
import subprocess
from pathlib import Path

from checks_core import project_root
from security import DOCUMENTS, REPORT, filled

HEADING, TEMPLATE = "Код и схема базы", "skills/review-and-accept/assets/schema-review.md"
NEW_ON_OLD, OLD_ON_NEW = "Новый код на старой схеме", "Старый код на новой схеме"
WORKS, BREAKS, UNKNOWN = "работает", "падает", "не проверено"
ANSWERS = (WORKS, BREAKS, UNKNOWN)
# Какие сочетания случатся на проде при этом порядке: они обязаны работать.
ORDERS = {"сначала код": (NEW_ON_OLD,), "сначала миграция": (OLD_ON_NEW,), "одновременно": (NEW_ON_OLD, OLD_ON_NEW)}
SAME = "схема не меняется"
SPLIT = "skills/technical-design/references/compatibility-and-rollback.md, «Раскладки изменений»"
PLACES = re.compile(r"(?i)(^|/)(migrations?|migrate|alembic/versions|flyway|liquibase|db/changelog)/|(^|/)(schema\.(prisma|rb|sql)|structure\.sql|V[\d._]+__[^/]+\.sql)$")
TABLES = re.compile(r"(?i)\b(create|alter|drop|rename)\s+(table|type|(unique\s+)?index|column)\b")


def migrations(repo, base):
    """Файлы diff, которые меняют схему: по известным местам и по командам в SQL."""
    diff = subprocess.run(["git", "-C", str(repo), "diff", "--name-only", "-z", f"{base}...HEAD"], capture_output=True, encoding="utf-8", errors="replace", check=True)
    found = []
    for name in filter(None, diff.stdout.split("\0")):
        path = Path(repo) / name
        if path.suffix.lower() in DOCUMENTS or path.name == "__init__.py":
            continue
        sql = path.suffix.lower() == ".sql" and path.is_file() and TABLES.search(path.read_text(encoding="utf-8", errors="replace"))
        if PLACES.search(name) or sql:
            found.append(name)
    return found


def read(text):
    """Порядок на проде и ответы: сочетание → (ответ, что запускал)."""
    section = re.search(rf"(?ms)^#+ {HEADING}[ \t]*$(.*?)(?=^#|\Z)", text)
    body = section.group(1) if section else ""
    order = re.search(r"(?m)^- Порядок на проде:[ \t]*(.*)$", body)
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in body.splitlines() if line.lstrip().startswith("|")]
    return (order.group(1).strip() if order else "") if section else None, {row[0].strip("*` "): (row[1].strip("*` ").lower(), " ".join(row[2:])) for row in rows if len(row) >= 3}


def proven(workspace, repo, order):
    """Порядок взят из скрипта, runbook.md или слов человека, а не из записки автора в папке задачи."""
    if re.search(r"[«\"].+[»\"]", order) and re.search(r"\d{4}-\d{2}-\d{2}", order):
        return True
    for name in re.findall(r"[\w./-]*[\w-][./][\w./-]*\w", order):
        for root in (Path(repo), project_root(workspace)):
            path = (root / name).resolve()
            if path.is_file() and not path.is_relative_to(Path(workspace).resolve()):
                return True
    return False


def check_report(workspace, repo, text, files):
    order, answers = read(text)
    if order is None:
        return [f"В задаче миграция: {', '.join(files)}. В {REPORT} нет раздела «{HEADING}»: рецензент запускает новый код на старой схеме и старый код на новой. Как — skills/review-and-accept/SKILL.md, «Миграция в задаче»; заготовка — {TEMPLATE}"]
    if order.lower().startswith(SAME):
        return [] if filled(order[len(SAME):]) else [f"«{HEADING}»: «{SAME}» — напиши почему"]
    kind = next((name for name in ORDERS if order.lower().startswith(name)), None)
    errors = []
    if not kind:
        errors.append(f"«{HEADING}»: не сказано, что на проде раньше. Подходит одно из: {', '.join(ORDERS)}; для файла без изменений схемы — «{SAME}: <почему>»")
    elif not proven(workspace, repo, order):
        errors.append(f"«{HEADING}»: порядок «{kind}» ничем не подтверждён. Назови скрипт выкатки, runbook.md или слова человека с датой. Записка автора не подходит: в ней и бывает ошибка")
    for name in (NEW_ON_OLD, OLD_ON_NEW):
        answer, seen = answers.get(name, ("", ""))
        if answer not in ANSWERS:
            errors.append(f"«{name}»: нет ответа. Подходит одно из: {', '.join(ANSWERS)}")
        elif not filled(seen):
            errors.append(f"«{name}»: ответ «{answer}», а {'почему' if answer == UNKNOWN else 'что запускал и что вышло'} — не написано")
        elif answer == BREAKS and kind and name in ORDERS[kind]:
            errors.append(f"«{name}» — падает, а на проде так и будет: {kind}. Задачу не принимаем, верни на доработку. Как разбить на безопасные шаги — {SPLIT}")
    return errors


def check_schema(workspace, repo, base):
    """Верность ответов не проверяется: только то, что оба сочетания названы и порядок им не противоречит."""
    report = Path(workspace) / REPORT
    if not repo or not base or not report.is_file():
        return []
    files = migrations(repo, base)
    return check_report(workspace, repo, report.read_text(encoding="utf-8"), files) if files else []


def for_human(workspace):
    """Что сказать человеку о миграции: непроверенное и то, что код назад не вернуть."""
    report = Path(workspace) / REPORT
    order, answers = read(report.read_text(encoding="utf-8")) if report.is_file() else (None, {})
    if not order or order.lower().startswith(SAME):
        return ""
    unknown = [name.lower() for name in (NEW_ON_OLD, OLD_ON_NEW) if answers.get(name, ("",))[0] == UNKNOWN]
    lines = [f"Не проверено запуском: {', '.join(unknown)}"] if unknown else []
    if answers.get(OLD_ON_NEW, ("",))[0] == BREAKS:
        lines.append("После миграции вернуть только код нельзя: старый код на новой схеме падает")
    return "\nПро миграцию скажи: " + ". ".join(lines) + "." if lines else ""
