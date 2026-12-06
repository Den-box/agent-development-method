#!/usr/bin/env python3
import argparse
import json
import re
import unicodedata
from pathlib import Path

CASE_HEADING = re.compile(r"^## ([A-Z]+-\d+)\b", re.MULTILINE)
TEXT_SUFFIXES = {".md", ".py", ".yaml", ".yml", ".json", ".txt", ".toml"}


def normalize(value):
    value = unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")
    return " ".join(re.sub(r"[^\w]+", " ", value, flags=re.UNICODE).split())


def load_cases(path):
    text = path.read_text(encoding="utf-8")
    matches = list(CASE_HEADING.finditer(text))
    cases = {}
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        cases[match.group(1)] = text[match.start():end]
    if not cases:
        raise ValueError(f"В {path} не найдены эталонные случаи")
    return cases


def find_leaks(root):
    root = Path(root)
    cases = load_cases(root / "evals" / "cases" / "inputs.md")
    signatures_path = root / "evals" / "leakage-signatures.json"
    signatures = json.loads(signatures_path.read_text(encoding="utf-8"))

    missing = sorted(set(cases) - set(signatures))
    extra = sorted(set(signatures) - set(cases))
    if missing or extra:
        raise ValueError(f"Нет сигнатур для: {missing}; сигнатуры без случаев: {extra}")

    for case_id, phrases in signatures.items():
        if not phrases:
            raise ValueError(f"У {case_id} нет характерных фраз")
        normalized_case = normalize(cases[case_id])
        for phrase in phrases:
            if normalize(phrase) not in normalized_case:
                raise ValueError(f"Сигнатура {case_id} отсутствует во входе: {phrase}")

    errors = []
    skills = root / "skills"
    for path in sorted(skills.rglob("*")):
        if not path.is_file() or path.suffix not in TEXT_SUFFIXES:
            continue
        text = normalize(path.read_text(encoding="utf-8"))
        for case_id, phrases in sorted(signatures.items()):
            for phrase in phrases:
                if normalize(phrase) in text:
                    errors.append(f"{case_id}: {path.relative_to(root)}: {phrase}")
    return len(cases), errors


def main():
    parser = argparse.ArgumentParser(description="Проверяет отсутствие входов эталонов в примерах скиллов")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    try:
        count, errors = find_leaks(args.root)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"Ошибка проверки: {error}")
        return 2
    if errors:
        print("Обнаружены совпадения эталонов с содержимым скиллов:")
        for error in errors:
            print(error)
        return 1
    print(f"Эталонных случаев: {count}; совпадений со скиллами нет")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
