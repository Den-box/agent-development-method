"""ADR: у каждого значимого решения задачи есть запись, кто его принял, когда и почему."""
import re
from pathlib import Path

from checks_core import SECTIONS, document_rows, impact_answers, project_root
from tracking import CLOSED, DATED, LEVELS, is_epic, read_table

PLAN, FOLDER = "change-plan.md", "adr"


def section(text, name):
    match = re.search(rf"(?ms)^## {name}\b[^\n]*$(.*?)(?=^## |\Z)", text)
    return match.group(1) if match else ""


def fields(text):
    """Строки «- Поле: значение»; незаполненная заготовка <…> считается пустой."""
    found = {name.strip(): value.strip() for name, value in re.findall(r"(?m)^- ([^:\n]+):[ \t]*(.*)$", text)}
    return {name: "" if re.fullmatch(r"<.*>", value) else value for name, value in found.items()}


def decisions(workspace):
    """Решения из плана изменения: название → поля."""
    path = Path(workspace) / PLAN
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    return [(title.strip(" :") or "без названия", fields(body)) for title, body in re.findall(r"(?ms)^## Решение\b([^\n]*)$(.*?)(?=^## |\Z)", text)]


def expected(workspace):
    """Решение точно было: меняется контракт или закрыт уровень «Архитектура»."""
    rows = read_table(Path(workspace) / "task.md", LEVELS) or []
    return impact_answers(workspace).get("4", {}).get("answer") == "yes" or [SECTIONS[4], CLOSED] in [row[:2] for row in rows]


def kept_by_company(workspace):
    """Компания ведёт ADR у себя: в карте документов назван другой путь."""
    place = document_rows(workspace).get("adr", ["", ""])[1].strip("`")
    return bool(re.search(r"\w", place)) and not re.match(rf"(<|нет\b|(projects/[^/]+/)?{FOLDER}/?(\W|$))", place, re.I)


def lacks(path):
    """Чего не хватает, чтобы ADR считался принятым."""
    text = path.read_text(encoding="utf-8")
    head = fields(text)
    wanted = {
        "статуса «Принято»": head.get("Статус", "").strip(" .").lower() == "принято",
        "кто утвердил": bool(head.get("Утверждает")),
        "даты ГГГГ-ММ-ДД": bool(DATED.search(head.get("Дата", ""))),
        **{f"раздела «{name}»": bool(re.sub(r"<[^>]*>", "", section(text, name)).strip()) for name in ("Контекст", "Решение")},
    }
    return [name for name, filled in wanted.items() if not filled]


def check_adr(workspace):
    if is_epic(workspace):
        return []
    found, folder = decisions(workspace), project_root(workspace) / FOLDER
    if not found:
        return [f"В папке задачи нет {PLAN} с разделом «Решение»: задача меняет контракт или устройство системы. Возьми skills/technical-design/assets/{PLAN} и ответь, значимое ли решение: признаки — skills/technical-design/SKILL.md, шаг 4"] if expected(workspace) else []
    written = {int(match.group(1)): path for path in sorted(folder.glob("*.md")) if (match := re.match(r"# ADR-(\d+)", path.read_text(encoding="utf-8")))}
    errors, used = [], {}
    for title, values in found:
        answer = values.get("Значимое", "").lower()
        if not re.match(r"(да|нет)\b", answer):
            errors.append(f"{PLAN}, решение «{title}»: в строке «Значимое» ответь «да» или «нет» и почему")
        if not answer.startswith("да"):
            continue
        named = values.get("ADR", "")
        if named and kept_by_company(workspace):
            continue
        number = re.search(r"\d+", named)
        path = written.get(int(number.group())) if number else None
        if path is None:
            errors.append(
                f"Решение «{title}» значимое, а ADR к нему нет. Скопируй templates/adr.md в {folder}/NNNN-<коротко>.md и покажи человеку. "
                f"Принял — поставь в ADR «Статус: Принято», кто и когда, а номер впиши в {PLAN}, строка «ADR»"
            )
        elif path in used:
            errors.append(f"{path.name} назван у двух решений: «{used[path]}» и «{title}». У каждого значимого решения свой ADR")
        elif lacks(path):
            errors.append(f"{path.name}: решение не принято, не хватает: {', '.join(lacks(path))}")
        used.setdefault(path, title)
    return errors
