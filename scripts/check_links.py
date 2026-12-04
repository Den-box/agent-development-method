#!/usr/bin/env python3
"""Проверка существования локальных целей Markdown-ссылок."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    missing = []
    files = sorted(ROOT.rglob("*.md"))
    for path in files:
        text = path.read_text(encoding="utf-8")
        for target in re.findall(r"\[[^]]*\]\(([^)]+)\)", text):
            clean = target.split("#", 1)[0]
            if not clean or "://" in clean or clean.startswith("mailto:"):
                continue
            if not (path.parent / clean).resolve().exists():
                missing.append(f"{path.relative_to(ROOT)}: {target}")
    print(f"Markdown-файлов: {len(files)}")
    if missing:
        print("Отсутствующие локальные ссылки:")
        print("\n".join(missing))
        return 1
    print("Локальные ссылки: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
