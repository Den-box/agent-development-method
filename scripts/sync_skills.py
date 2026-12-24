#!/usr/bin/env python3
"""Показывает скиллы методики платформам, которые ищут их в своих папках.

Источник один: skills/<имя>/SKILL.md. Скрипт создаёт для каждого короткий указатель
с тем же именем и описанием. Символические ссылки не подходят: в Windows git
по умолчанию разворачивает их в текстовый файл.
"""
import argparse
import re
import shutil
import sys
from pathlib import Path

TARGETS = (".claude/skills", ".agents/skills")
MARK = "<!-- Создано scripts/sync_skills.py. Не править вручную. -->"
FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
MAX_NAME = 64
MAX_DESCRIPTION = 1024


def read_meta(path):
    match = FRONTMATTER.match(path.read_text(encoding="utf-8"))
    if not match:
        raise ValueError(f"{path}: нет блока с name и description")
    meta = {}
    for line in match.group(1).splitlines():
        key, separator, value = line.partition(":")
        if separator and not line[0].isspace():
            meta[key.strip()] = value.strip()
    name, description = meta.get("name", ""), meta.get("description", "")
    if name != path.parent.name:
        raise ValueError(f"{path}: имя «{name}» не совпадает с папкой")
    if not NAME.fullmatch(name) or len(name) > MAX_NAME:
        raise ValueError(f"{path}: недопустимое имя «{name}»")
    if not description or len(description) > MAX_DESCRIPTION:
        raise ValueError(f"{path}: описание пустое или длиннее {MAX_DESCRIPTION} знаков")
    if ": " in description or " #" in description:
        raise ValueError(f"{path}: в описании есть «: » или « #», YAML прочитает его неверно")
    return name, description


def render(name, description):
    return (
        f"---\nname: {name}\ndescription: {description}\n---\n\n{MARK}\n\n"
        f"Прочитай [skills/{name}/SKILL.md](../../../skills/{name}/SKILL.md) целиком и работай по нему. "
        f"Ссылки внутри считаются от папки `skills/{name}/`.\n"
    )


def expected(root):
    files = {}
    for path in sorted((root / "skills").glob("*/SKILL.md")):
        name, description = read_meta(path)
        for target in TARGETS:
            files[root / target / name / "SKILL.md"] = render(name, description)
    if not files:
        raise ValueError("В skills/ нет ни одного скилла")
    return files


def stale(root, files):
    """Указатели, у которых больше нет скилла. Чужие скиллы без отметки не трогаем."""
    found = []
    for target in TARGETS:
        for path in sorted((root / target).glob("*/SKILL.md")):
            if path not in files and MARK in path.read_text(encoding="utf-8"):
                found.append(path)
    return found


def differences(root):
    files = expected(root)
    changed = [p for p, text in files.items() if not p.is_file() or p.read_text(encoding="utf-8") != text]
    return files, changed, stale(root, files)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Обновляет указатели на скиллы для платформ")
    parser.add_argument("--check", action="store_true", help="только сравнить, ничего не записывать")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args(argv)
    try:
        files, changed, removed = differences(args.root)
        for path in changed:
            if path.is_file() and MARK not in path.read_text(encoding="utf-8"):
                raise ValueError(f"{path}: файл создан не этим скриптом; переименуй скилл или файл")
    except (OSError, ValueError) as error:
        print(f"Ошибка: {error}")
        return 2
    if args.check:
        for path in changed + removed:
            print(f"Устарел: {path.relative_to(args.root)}")
        if changed or removed:
            print("Запусти: python3 scripts/sync_skills.py")
            return 1
        print(f"Указателей: {len(files)}; все совпадают со skills/")
        return 0
    for path in changed:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(files[path], encoding="utf-8")
    for path in removed:
        shutil.rmtree(path.parent)
    print(f"Указателей: {len(files)}; обновлено: {len(changed)}; удалено: {len(removed)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
