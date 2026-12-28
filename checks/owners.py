"""Кто смотрит код перед слиянием: файл CODEOWNERS в репозиториях продукта и строка «Код и ревью» на карте проекта."""
import re
from pathlib import Path

from checks_core import project_root, project_sections

# GitHub ищет в .github/, корне и docs/, GitLab — в корне, docs/ и .gitlab/. Расширения у файла нет.
PLACES = (".github", ".", "docs", ".gitlab")
CODE_SECTION = 6
NOBODY = "не смотрит никто"


def repositories(workspace):
    """Папки продукта из таблицы «Репозитории продукта» в AGENTS.md проекта: только те, что есть на этом компьютере."""
    path = project_root(workspace) / "AGENTS.md"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    section = re.search(r"(?ms)^## Репозитории продукта[ \t]*$(.*?)(?=^## |\Z)", text)
    rows = [line for line in section.group(1).splitlines() if line.startswith("|")][2:] if section else []
    cells = [[cell.strip().strip("`") for cell in row.strip().strip("|").split("|")] for row in rows]
    return [folder for row in cells if len(row) > 1 and row[1] and "<" not in row[1] and (folder := Path(row[1]).expanduser()).is_dir()]


def owners_file(folder):
    return next((path for place in PLACES if (path := Path(folder) / place / "CODEOWNERS").is_file()), None)


def owners(workspace):
    """Логины и почты из всех CODEOWNERS продукта, по порядку и без повторов."""
    found = []
    for folder in repositories(workspace):
        path = owners_file(folder)
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines() if path else []
        for line in lines:
            found += re.findall(r"(?<=\s)(@[\w./-]+|[\w.+-]+@[\w.-]+)", line.split("#", 1)[0])
    return list(dict.fromkeys(found))


def who_reviews(workspace):
    """Колонка «Кто» раздела «Код и ревью»; пусто, если не сказано, кто смотрит код."""
    row = project_sections(workspace).get(CODE_SECTION, [])
    who = row[2] if len(row) > 2 else ""
    return who if "смотрит" in who.lower() and "<" not in who else ""


def nobody_reviews(workspace):
    return NOBODY in who_reviews(workspace).lower()


def check_reviewer(workspace):
    """Спросили о команде — на карте должно быть, кто смотрит код или что не смотрит никто."""
    found = owners(workspace)
    if not who_reviews(workspace):
        return [f"Раздел {CODE_SECTION}. Код и ревью: в колонке «Кто» нет, кто смотрит код. " + (f"В проекте есть CODEOWNERS: {', '.join(found)}" if found else f"Спроси человека и запиши: «пишет <имя>, смотрит <имя>», «смотрит любой другой из команды» или «пишет <имя>, {NOBODY}»")]
    if found and nobody_reviews(workspace):
        return [f"Раздел {CODE_SECTION}. Код и ревью: записано «{NOBODY}», а в проекте есть CODEOWNERS: {', '.join(found)}. Уточни у человека"]
    return []
