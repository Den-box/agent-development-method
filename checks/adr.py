"""ADR: у каждого значимого решения задачи есть запись, кто его принял, когда и почему."""
import re
from pathlib import Path

from checks_core import SECTIONS, document_rows, impact_answers, project_root
from tracking import CLOSED, DATED, LEVELS, is_epic, read_table

PLAN, FOLDER = "change-plan.md", "adr"
# Базовые решения нового продукта: их меняют дороже всего, поэтому они приняты до первого кода.
BASE = "base-decisions.md"
CHOICES = {
    "Язык и фреймворк": "на чём пишем",
    "База данных": "где храним данные",
    "Архитектура": "из каких частей состоит и как они связаны",
    "Выкатка": "где работает и как туда попадает",
}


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


def written(workspace):
    """ADR проекта: номер → файл."""
    folder = project_root(workspace) / FOLDER
    return {int(match.group(1)): path for path in sorted(folder.glob("*.md")) if (match := re.match(r"# ADR-(\d+)", path.read_text(encoding="utf-8")))}


def variants(path):
    """Сколько вариантов описано, а не оставлено заготовкой."""
    parts = re.split(r"(?m)^### .*$", section(path.read_text(encoding="utf-8"), "Варианты"))[1:]
    return sum(1 for part in parts if re.sub(r"<[^>]*>", "", part).strip())


def begin_base(workspace):
    """Таблица базовых решений нового продукта. Уже начатую не трогает."""
    path = Path(workspace) / BASE
    if not path.is_file():
        rows = "\n".join(f"| {name} | {about} | <ADR-NNNN или «не нужно: почему»> |" for name, about in CHOICES.items())
        path.write_text(f"# Базовые решения\n\n| Выбор | О чём | ADR |\n|---|---|---|\n{rows}\n", encoding="utf-8")
    return path


def check_base(workspace):
    """Новый продукт: у каждого базового выбора есть принятый ADR с вариантами и причиной."""
    path = Path(workspace) / BASE
    if not path.is_file():
        return []
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("|")]
    answers = {row[0]: row[2] for row in rows if len(row) == 3}
    found, used, errors = written(workspace), {}, []
    for name in CHOICES:
        answer = answers.get(name, "")
        if re.match(r"(?i)не нужно:\s*\S", answer) and "<" not in answer:
            continue
        number = None if "<" in answer else re.search(r"\d+", answer)
        if answer and "<" not in answer and kept_by_company(workspace):
            continue
        adr = found.get(int(number.group())) if number else None
        if adr is None:
            errors.append(
                f"{BASE}: «{name}» — нет ADR. Сравни варианты, запиши по templates/adr.md в {project_root(workspace) / FOLDER}/ и покажи человеку. "
                "Выбора нет — напиши «не нужно: <почему>»"
            )
            continue
        if adr in used:
            errors.append(f"{adr.name} назван у двух выборов: «{used[adr]}» и «{name}». У каждого свой ADR")
        if lacks(adr):
            errors.append(f"{adr.name}, «{name}»: решение не принято, не хватает: {', '.join(lacks(adr))}")
        if variants(adr) < 2:
            errors.append(f"{adr.name}, «{name}»: вариантов меньше двух. Выбор без сравнения не объясняет, почему не другой")
        used.setdefault(adr, name)
    return errors


def check_adr(workspace):
    if is_epic(workspace):
        return []
    found, folder = decisions(workspace), project_root(workspace) / FOLDER
    if not found:
        return [f"В папке задачи нет {PLAN} с разделом «Решение»: задача меняет контракт или устройство системы. Возьми skills/technical-design/assets/{PLAN} и ответь, значимое ли решение: признаки — skills/technical-design/SKILL.md, шаг 4"] if expected(workspace) else []
    known, errors, used = written(workspace), [], {}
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
        path = known.get(int(number.group())) if number else None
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
