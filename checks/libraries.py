#!/usr/bin/env python3
"""Известные уязвимости в библиотеках проекта. Сам ничего не ставит и не обновляет."""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

TOOL = "osv-scanner"
CLEAN, FOUND, NOT_CHECKED = 0, 1, 2
# Коды ответа OSV-Scanner: https://google.github.io/osv-scanner/output/
NO_PACKAGES = 128


def main():
    parser = argparse.ArgumentParser(description="Проверка библиотек через OSV-Scanner. Отправляет в osv.dev названия, версии и хеши файлов: сначала спроси человека.")
    parser.add_argument("repo", type=Path)
    repo = parser.parse_args().repo
    if not repo.is_dir():
        print(f"НЕ ПРОВЕРЕНО: нет папки {repo}")
        return NOT_CHECKED
    if not shutil.which(TOOL):
        print(
            f"НЕ ПРОВЕРЕНО: {TOOL} не установлен. Сам не ставь: предложи человеку, https://github.com/google/osv-scanner\n"
            "Посмотри, чем проект проверяет библиотеки уже: CI или команда менеджера пакетов, например npm audit. "
            "Нет ничего — так и запиши: «библиотеки не проверены, инструмента нет»."
        )
        return NOT_CHECKED
    code = subprocess.run([TOOL, "scan", "source", "-r", str(repo.resolve())]).returncode
    sys.stdout.flush()
    if code == 0:
        print("ПРОВЕРЕНО: известных уязвимостей в найденных библиотеках нет. Точно это верно только для списка с точными версиями; библиотеки мимо списка так не найти.")
        return CLEAN
    if code == 1:
        print("НАЙДЕНЫ уязвимости, список выше. Обновлять ли и когда, решает человек.")
        return FOUND
    print("НЕ ПРОВЕРЕНО: " + (f"{TOOL} не нашёл списка библиотек с версиями" if code == NO_PACKAGES else f"{TOOL} завершился с ошибкой, код {code}"))
    return NOT_CHECKED


if __name__ == "__main__":
    raise SystemExit(main())
