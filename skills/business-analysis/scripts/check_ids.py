#!/usr/bin/env python3
"""Сверка идентификаторов vision.md с business-analysis.md.

Проверяет формальные инварианты, но не смысл формулировок:
- в отчёте каждый ID определён ровно один раз в форме «ID (статус)»;
- статус в определении входит в словарь статусов;
- каждый ID из vision определён в отчёте;
- каждый действующий ID отчёта (кроме «снято») определён в vision
  или явно указан с причиной в строке «Не перенесено» vision;
- статус ID в vision совпадает со статусом в отчёте;
- у каждой строки vision с определением ID есть ссылка на раздел отчёта («§»);
- в vision нет повторных определений одного ID;
- нет идентификаторов с хвостом вроде «А-1а».

Использование:
    python3 check_ids.py business-analysis.md vision.md [--prefixes А,Ц,М,ГР,ОГ,ГЛ,ГП,ОВ]
"""
import argparse
import re
import sys

DEFAULT_PREFIXES = "А,Ц,М,ГР,ОГ,ГЛ,ГП,ОВ"
STATUSES = {"подтверждено", "решение", "позиция", "гипотеза", "предложение", "пробел", "снято"}
WORD = "0-9A-Za-zА-Яа-яЁё_-"
EXCLUDED_MARK = "Не перенесено"


def id_pattern(prefixes):
    alt = "|".join(sorted((re.escape(p) for p in prefixes), key=len, reverse=True))
    # Симметричные границы: «НФТ-6» не засчитывается как «ФТ-6», «А-1а» — как «А-1».
    return re.compile(rf"(?<![{WORD}])((?:{alt})-\d+)(?![{WORD}])(?:\s*\(([^)]*)\))?")


def malformed_pattern(prefixes):
    alt = "|".join(sorted((re.escape(p) for p in prefixes), key=len, reverse=True))
    return re.compile(rf"(?<![{WORD}])((?:{alt})-\d+[A-Za-zА-Яа-яЁё_][{WORD}]*)")


def scan(path, pattern, errors, bad=None):
    """Возвращает список (ID, статус или None, номер строки, текст строки)."""
    found = []
    with open(path, encoding="utf-8") as fh:
        for no, line in enumerate(fh, 1):
            if bad is not None:
                for m in bad.finditer(line):
                    errors.append(f"{path}:{no}: некорректный идентификатор «{m.group(1)}»")
            for m in pattern.finditer(line):
                raw = m.group(2)
                status = None
                if raw is not None:
                    word = raw.strip().lower()
                    if word in STATUSES:
                        status = word
                    elif re.fullmatch(r"[а-яё]+", word):
                        # Одно слово в скобках после ID выглядит как статус: вероятна опечатка.
                        errors.append(f"{path}:{no}: у {m.group(1)} неизвестный статус «{raw.strip()}»")
                    # Иначе это пояснение в скобках, а не статус.
                found.append((m.group(1), status, no, line.rstrip("\n")))
    return found


def exclusions(line, pattern):
    """Исключения из строки «Не перенесено»: {ID: причина}.

    Пункты разделяются «;». В каждом пункте исключается только первый ID;
    остальные ID пункта считаются частью причины, например «Ц-1 — учтено в М-1».
    """
    result = {}
    tail = line.split(EXCLUDED_MARK, 1)[1]
    for item in tail.split(";"):
        m = pattern.search(item)
        if m:
            result[m.group(1)] = item[m.end():].strip(" \t:—–-,|")
    return result


def check(report, vision, prefixes):
    pattern = id_pattern(prefixes)
    bad = malformed_pattern(prefixes)
    errors = []

    defined = {}
    for ident, status, no, _ in scan(report, pattern, errors, bad):
        if status is None:
            continue
        if ident in defined:
            errors.append(f"{report}:{no}: {ident} определён повторно (первое определение — строка {defined[ident][1]})")
        else:
            defined[ident] = (status, no)

    seen_in_vision = {}
    excluded = set()
    checked_lines = set()
    for ident, status, no, line in scan(vision, pattern, errors, bad):
        if EXCLUDED_MARK in line and no not in checked_lines:
            checked_lines.add(no)
            for head, reason in exclusions(line, pattern).items():
                excluded.add(head)
                if not reason:
                    errors.append(f"{vision}:{no}: для {head} в строке «{EXCLUDED_MARK}» не указана причина")
        if ident not in defined:
            errors.append(f"{vision}:{no}: {ident} нет среди определений отчёта")
            continue
        if status is None:
            continue
        if status != defined[ident][0]:
            errors.append(f"{vision}:{no}: статус {ident} «{status}», в отчёте «{defined[ident][0]}»")
        if ident in seen_in_vision:
            errors.append(f"{vision}:{no}: {ident} определён в vision повторно (строка {seen_in_vision[ident]})")
        else:
            seen_in_vision[ident] = no
        if "§" not in line:
            errors.append(f"{vision}:{no}: у {ident} нет ссылки на раздел отчёта")

    for ident in sorted(defined, key=lambda s: (s.split("-")[0], int(s.split("-")[1]))):
        status, no = defined[ident]
        if status == "снято" or ident in seen_in_vision or ident in excluded:
            continue
        errors.append(f"{vision}: {ident} из отчёта (строка {no}) не перенесён и не указан в строке «{EXCLUDED_MARK}»")

    return errors, len(defined), len(seen_in_vision)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("report")
    ap.add_argument("vision")
    ap.add_argument("--prefixes", default=DEFAULT_PREFIXES)
    args = ap.parse_args()
    prefixes = [p.strip() for p in args.prefixes.split(",") if p.strip()]
    errors, n_report, n_vision = check(args.report, args.vision, prefixes)
    if errors:
        print("\n".join(errors))
        print(f"Ошибок: {len(errors)}")
        return 1
    print(f"OK: в отчёте определено {n_report} ID, в vision определено {n_vision}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
