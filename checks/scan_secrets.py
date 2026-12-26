#!/usr/bin/env python3
import argparse
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from checks_core import UNREADABLE_SUFFIXES, check_sensitive, read_text, unchecked_documents, workspace_files

# Русские подписи встречаются в документах. В воротах задачи этот шаблон не используется: там он останавливал бы работу на обычном тексте.
RUSSIAN_LABEL = re.compile(r"(?i)\b(?:пароль|токен|секрет|ключ доступа)\s*[:=—–-]\s*(?=\S*[A-Za-z0-9])\S{4,}")

# «SSH: имя / пароль»: слова «пароль» рядом нет, а доступ есть. Прогон 26.12.2026: так пропустили пароль прода в старой версии AGENTS.md.
LOGIN_PAIR = re.compile(r"(?i)\b(?:ssh|ftp|sftp|vpn|логин|доступ\w*|вход|пользователь|login|user|база|база данных|db|admin|админка)\b[^\n|]{0,40}?[:=—–-]\s*[\w.@-]+\s*/\s*(?=\S*[A-Za-z])(?=\S*\d)(?![\w.-]*/)[^\s/|]{8,}")

# Больше этого по именам не перечисляем: в репозитории могут быть сотни картинок.
SHOWN = 20


def labelled(line):
    return RUSSIAN_LABEL.search(line) or LOGIN_PAIR.search(line)


def history_labels(root):
    """Те же подписи в добавленных строках истории: удалённый из файла пароль в ней остаётся."""
    log = subprocess.run(["git", "-C", str(root), "log", "-p", "--all", "--no-color", "--no-ext-diff"], capture_output=True, encoding="utf-8", errors="replace")
    commit = path = ""
    for line in log.stdout.splitlines():
        if line.startswith("commit "):
            commit = line.split()[1][:12]
        elif line.startswith("diff --git "):
            path = line.split(" b/")[-1]
        elif line.startswith("+") and not line.startswith("+++") and labelled(line[1:]):
            yield f"{commit}:{path}:секрет в истории"


def russian_labels(root):
    for path in workspace_files(root):
        text = None if path.suffix.lower() in UNREADABLE_SUFFIXES else read_text(path)
        for number, line in enumerate((text or "").splitlines(), 1):
            if labelled(line):
                yield f"{path.name if path == root else path.relative_to(root)}:{number}:секрет"


def main():
    parser = argparse.ArgumentParser(description="Поиск критических данных без вывода значений")
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--repo", type=Path)
    parser.add_argument("--base")
    parser.add_argument("--history", action="store_true")
    args = parser.parse_args()
    if not args.workspace.exists():
        print(f"Ошибка сканирования: путь не существует, ничего не проверено: {args.workspace}")
        return 2
    try:
        unchecked = unchecked_documents(args.workspace)
        findings = check_sensitive(args.workspace, args.repo, args.base, args.history)
        findings = list(dict.fromkeys([*findings, *russian_labels(args.workspace), *(history_labels(args.workspace) if args.history and args.workspace.is_dir() else [])]))
    except (OSError, ValueError) as error:
        print(f"Ошибка сканирования: {error}")
        return 2
    for finding in findings:
        print(finding)
    for path in unchecked[:SHOWN]:
        print(f"не проверено: {path}")
    if len(unchecked) > SHOWN:
        rest = Counter(Path(path).suffix.lower() or "без расширения" for path in unchecked[SHOWN:])
        print(f"не проверено ещё {len(unchecked) - SHOWN}: " + ", ".join(f"{suffix} — {count}" for suffix, count in rest.most_common()))
    print("Есть находки: значения не открывай, спроси человека, как поступить" if findings else "По шаблонам не найдено; это не доказывает, что секретов нет")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
