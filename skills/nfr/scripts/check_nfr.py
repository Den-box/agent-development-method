#!/usr/bin/env python3
"""Проверяет прогон по 37 признакам: журнал nfr.md и требования в spec.md рядом с ним.

Проверяет форму, а не смысл:
- у каждой функции разложены все события С1–С13;
- у каждого события системы и каждого из 37 признаков есть один итог;
- требование описано один раз, в spec.md, заполнены все поля, а число имеет источник;
- у каждого [?] есть вопрос, и каждый вопрос что-то закрывает;
- отказ от признака и подтверждённое предложение называют человека и дату;
- ссылки на Н-N и В-N ведут на существующие строки.

Использование:
    python3 check_nfr.py nfr.md                  # spec.md берётся из той же папки
    python3 check_nfr.py nfr.md --only 'ФТ-3'    # только эти функции
"""
import argparse
import re
import sys
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "nfr.md"
FUNCTIONS, SYSTEM, QUESTIONS, COVERAGE, CONFLICTS = "Функции", "Вся система", "Вопросы", "Полнота", "Споры требований"
SHARED_NEEDS, LIMITS = "Качество: вся система", "Рамки"
OPEN = "открытый вопрос"
FUNCTION_EVENTS = [f"С{number}" for number in range(1, 14)]
NEED_FIELDS = ("ID", "Где", "Требование", "Цель", "Предел", "Чем мерить", "Откуда число", "Проверка", "Сейчас")
NOW = ("выполнено:", "не выполнено:", "не проверено:")
SOURCES = ("ответ", "расчёт", "исследование", "закон", "цена", "предложение")
PLACEHOLDER = re.compile(r"<[^<>\n]+>")
NEED = re.compile(r"(?<![\w-])Н-\d+(?!\w)")
QUESTION = re.compile(r"(?<![\w-])В-\d+(?!\w)")
DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
# Латинская C на клавиатуре неотличима от русской: принимаем обе.
EVENT = re.compile(r"(?<!\w)[СC](\d+)(?:\s*[–—-]\s*[СC](\d+))?(?!\w)")


def tables(text):
    """Первая таблица каждого раздела: заголовок раздела → строки без шапки."""
    result, section, rows = {}, None, None
    for line in text.splitlines() + ["## "]:
        if line.startswith("## "):
            if section and rows:
                result[section] = rows[2:]
            section, rows = line[3:].strip(), []
        elif section and line.lstrip().startswith("|"):
            rows.append(split_row(line))
    return result


def need_rows(spec):
    """Требования из spec.md, где бы они ни стояли: общие — в своём разделе, у функции — рядом с её описанием."""
    rows, inside = [], False
    for line in spec.splitlines():
        if not line.lstrip().startswith("|"):
            inside = False
            continue
        cells = split_row(line)
        if "Откуда число" in cells:
            inside = True
        elif inside and not set("".join(cells)) <= set("-: ") and not all(empty(cell) for cell in cells[1:]):
            rows.append(cells)
    return rows


def split_row(line):
    return [cell.strip().strip("`").strip() for cell in re.split(r"(?<!\\)\|", line.strip())[1:-1]]


def empty(value):
    return not value or value in {"—", "-", "..."} or bool(PLACEHOLDER.search(value))


def events(cell):
    found = []
    for first, last in EVENT.findall(cell):
        found += [f"С{number}" for number in range(int(first), int(last or first) + 1)]
    return found


def outcome(value, where, needs, questions):
    """Один итог строки: вид и ошибки."""
    if empty(value):
        return None, [f"{where}: нет итога"]
    low = value.lower()
    if low.startswith("не нужно"):
        reason = value[len("не нужно"):].strip(" ,.:;—–-")
        if not reason:
            return "не нужно", [f"{where}: у «не нужно» нет причины"]
        if reason.lower().startswith("решил") and not (DATE.search(reason) and len(reason.split(",")) >= 3):
            return "не нужно", [f"{where}: решение без человека, даты или сути. Пиши «не нужно: решил <кто>, ГГГГ-ММ-ДД, <что>»"]
        return "не нужно", []
    if low.startswith(OPEN):
        ids = QUESTION.findall(value)
        if not ids:
            return None, [f"{where}: ещё не разобран. Нужна ссылка Н-N, «не нужно: <почему>» или «{OPEN} В-N»"]
        return "вопрос", [f"{where}: вопроса {item} нет в разделе «{QUESTIONS}»" for item in ids if item not in questions]
    ids = NEED.findall(value)
    if ids:
        return "требование", [f"{where}: требования {item} нет в spec.md" for item in ids if item not in needs]
    return None, [f"{where}: итог «{value}» не понят. Нужна ссылка Н-N, «не нужно: <почему>» или «{OPEN} В-N»"]


def check_functions(rows, needs, only):
    errors, used = [], set()
    names = [row[0] for row in rows if row and not empty(row[0])]
    if only:
        for name in only:
            if not any(matches(title, name) for title in names):
                errors.append(f"Функции «{name}» нет в разделе «{FUNCTIONS}»")
    elif not names:
        errors.append(f"Раздел «{FUNCTIONS}» пуст: прогон без функций потеряет половину требований")
    for row in rows:
        title = row[0] if row else ""
        if empty(title):
            continue
        if only and not any(matches(title, name) for name in only):
            continue
        if len(row) != 4:
            errors.append(f"{title}: в строке {len(row)} колонок, нужно 4")
            continue
        gave, shared, refused = ("" if empty(cell) else cell for cell in row[1:])
        parts = [events(gave), events(shared), events(refused)]
        seen = sum(parts, [])
        missing = [code for code in FUNCTION_EVENTS if code not in seen]
        if missing:
            errors.append(f"{title}: пропущены события {', '.join(missing)}")
        unknown = sorted(set(seen) - set(FUNCTION_EVENTS), key=lambda code: int(code[1:]))
        if unknown:
            errors.append(f"{title}: событий {', '.join(unknown)} нет среди С1–С13")
        twice = [code for code in FUNCTION_EVENTS if code in parts[2] and (code in parts[0] or code in parts[1])]
        if twice:
            errors.append(f"{title}: {', '.join(twice)} и подходит, и не подходит")
        for piece in filter(None, (part.strip() for part in f"{gave};{shared}".split(";"))):
            ids = NEED.findall(piece)
            if not ids:
                errors.append(f"{title}: у «{piece}» не назван номер требования Н-N")
            used.update(ids)
            errors += [f"{title}: требования {item} нет в spec.md" for item in ids if item not in needs]
        for piece in filter(None, (part.strip() for part in refused.split(";"))):
            if events(piece) and not re.search(r"\w{2,}", EVENT.sub("", piece)):
                errors.append(f"{title}: у «{piece}» нет причины")
    return errors, used


def matches(title, name):
    """«ФТ-3» находит «ФТ-3. Подача», но не «ФТ-31»."""
    return re.match(rf"{re.escape(name.strip())}(?!\w)", title) is not None


def check_needs(rows, questions, only_ids=None):
    errors, unknown = [], set()
    for row in rows:
        title = row[0]
        if only_ids is not None and title not in only_ids:
            continue
        if len(row) != len(NEED_FIELDS):
            errors.append(f"{title}: в строке {len(row)} колонок, нужно {len(NEED_FIELDS)}")
            continue
        for name, value in list(zip(NEED_FIELDS, row))[1:]:
            if empty(value):
                errors.append(f"{title}: не заполнено «{name}»")
        goal, limit, source, now = row[3], row[4], row[6], row[8]
        if "[?]" in goal + limit:
            unknown.add(title)
        elif not empty(goal) and not re.search(r"\d", goal + limit):
            errors.append(f"{title}: в цели и пределе нет числа. Не знаешь — поставь [?] и заведи вопрос")
        if not empty(source) and "[?]" not in goal + limit:
            if not source.lower().replace("расчет", "расчёт").startswith(SOURCES):
                errors.append(f"{title}: источник числа начни с одного из слов: {', '.join(SOURCES)}")
            elif source.lower().startswith("предложение") and not DATE.search(source) and not QUESTION.search(source):
                errors.append(f"{title}: предложение никем не подтверждено. Назови кто и когда либо вопрос В-N")
        if not empty(now) and not now.lower().startswith(NOW):
            errors.append(f"{title}: «Сейчас» начни со слов {', '.join(NOW)}")
        elif not empty(now) and not now.split(":", 1)[1].strip():
            errors.append(f"{title}: «Сейчас» без доказательства или причины")
        errors += [f"{title}: вопроса {item} нет в разделе «{QUESTIONS}»" for item in QUESTION.findall(source) if item not in questions]
    return errors, unknown


def check_questions(questions, unknown, limits, whole):
    errors = []
    closes = " ".join(row[2] for row in questions.values() if len(row) == 4)
    closed = set(NEED.findall(closes))
    errors += [f"{item}: число неизвестно, а вопроса, который его закроет, нет" for item in sorted(unknown - closed, key=order)]
    if not whole:
        return errors
    for title, row in questions.items():
        if len(row) != 4 or any(empty(cell) for cell in row[1:]):
            errors.append(f"{title}: заполни вопрос, что он закрывает и ответ или «ждёт»")
        elif not re.search(r"\d", row[2]):
            errors.append(f"{title}: не видно, что закрывает вопрос. Лишний — убери")
    for row in limits:
        if len(row) != 4 or any(empty(cell) for cell in row):
            errors.append(f"Рамка {row[0] or '?'}: не заполнена")
        else:
            errors += [f"Рамка {row[0]}: вопроса {item} нет" for item in QUESTION.findall(row[2]) if item not in questions]
    if not any("бюджет" in row[1].lower() for row in limits if len(row) > 1):
        errors.append("В рамках нет бюджета: это потолок для всех чисел")
    return errors


def order(identifier):
    return int(identifier.rsplit("-", 1)[1])


def by_id(rows, pattern, errors, section):
    found = {}
    for row in rows:
        if not row or empty(row[0]) or not pattern.fullmatch(row[0]):
            if row and not all(empty(cell) for cell in row):
                errors.append(f"Раздел «{section}»: номер «{row[0]}» не распознан")
            continue
        if row[0] in found:
            errors.append(f"{row[0]} записан дважды")
        found[row[0]] = row
    return found


def template_rows(section, key, others):
    return [tuple(row[column] for column in (key, *others)) for row in tables(TEMPLATE.read_text(encoding="utf-8"))[section]]


def check(text, spec, only=None):
    """Возвращает ошибки и строки итога."""
    found, written, errors = tables(text), tables(spec), []
    sections = (FUNCTIONS, QUESTIONS, COVERAGE) if only else (FUNCTIONS, SYSTEM, QUESTIONS, COVERAGE, CONFLICTS)
    errors += [f"nfr.md: нет раздела «{name}» с таблицей" for name in sections if name not in found]
    errors += [f"spec.md: нет раздела «{name}» с таблицей" for name in (() if only else (SHARED_NEEDS, LIMITS)) if name not in written]
    needs = by_id(need_rows(spec), NEED, errors, "Качество")
    questions = by_id([row for row in found.get(QUESTIONS, []) if not all(empty(cell) for cell in row[1:])], QUESTION, errors, QUESTIONS)
    function_errors, used = check_functions(found.get(FUNCTIONS, []), needs, only)
    errors += function_errors
    need_errors, unknown = check_needs(needs.values(), questions, used if only else None)
    errors += need_errors
    errors += check_questions(questions, unknown, written.get(LIMITS, []), not only)
    if only:
        placed = {item for row in found.get(COVERAGE, []) for item in NEED.findall(row[-1])}
        errors += unplaced(used & set(needs), placed)
        return errors, summary_needs([needs[item] for item in sorted(used & set(needs), key=order)])
    for code, source, event in template_rows(SYSTEM, 0, (1, 2)):
        row = next((row for row in found.get(SYSTEM, []) if row and row[0].replace("C", "С") == code), None)
        errors += [f"{code}: событие «{event}» пропущено"] if row is None else outcome(row[-1], f"{code} {event}", needs, questions)[1]
    groups, problems = coverage(found, needs, questions)
    errors += problems
    errors += unplaced(set(needs), {item for kinds in groups.values() for _, ids in kinds for item in ids})
    if not any(row and not empty(row[0]) for row in found.get(CONFLICTS, [])):
        errors.append("Споры требований не разобраны: назови их или напиши «нет» и почему")
    states = {title: state(row) for title, row in needs.items()}
    return errors, summary_groups(groups, states) + summary_needs(needs.values())


def coverage(found, needs, questions):
    """Итог по каждому из 37 признаков: группа → список (вид, номера требований)."""
    groups, errors = {}, []
    for number, group, name in template_rows(COVERAGE, 0, (1, 2)):
        row = next((row for row in found.get(COVERAGE, []) if row and row[0] == number), None)
        kind, problems = (None, [f"Признак {number} «{name}» пропущен"]) if row is None else outcome(row[-1], f"Признак {number} «{name}»", needs, questions)
        errors += problems
        groups.setdefault(group, []).append((kind, NEED.findall(row[-1]) if row and kind == "требование" else []))
    return groups, errors


def overview(journal):
    """Прогон данными, а не строками: из них карта проекта собирает свою таблицу. Полноту проверяет check_files."""
    journal = Path(journal)
    spec = journal.with_name("spec.md")
    found = tables(journal.read_text(encoding="utf-8"))
    needs = {row[0]: row for row in need_rows(spec.read_text(encoding="utf-8") if spec.is_file() else "") if NEED.fullmatch(row[0])}
    questions = {row[0]: row for row in found.get(QUESTIONS, []) if row and QUESTION.fullmatch(row[0]) and not all(empty(cell) for cell in row[1:])}
    groups = []
    for name, kinds in coverage(found, needs, questions)[0].items():
        numbers = {item for _, ids in kinds for item in ids if item in needs}
        states = [state(needs[item]) for item in numbers]
        groups.append({
            "name": name, "needs": sorted(numbers, key=order), "held": states.count(0), "broken": states.count(1), "unknown": len(states) - states.count(0) - states.count(1),
            "waiting": sum(kind == "вопрос" for kind, _ in kinds), "refused": sum(kind == "не нужно" for kind, _ in kinds),
            "left": sum(kind is None for kind, _ in kinds), "signs": len(kinds),
        })
    # Человек не ответил — в клетке нет ничего, кроме «ждёт» и даты.
    asked = [row[1] for row in questions.values() if len(row) == 4 and (empty(row[3]) or "ждёт" in row[3].lower())]
    return {"groups": groups, "needs": list(needs.values()), "asked": asked}


def unplaced(needs, placed):
    return [f"{item}: нет ссылки ни у одного признака в разделе «{COVERAGE}»" for item in sorted(needs - placed, key=order)]


def check_files(journal, only=None):
    journal = Path(journal)
    spec = journal.with_name("spec.md")
    return check(journal.read_text(encoding="utf-8"), spec.read_text(encoding="utf-8") if spec.is_file() else "", only)


def summary_groups(groups, states):
    """По каждой группе: что записано и держится ли это сейчас. «Записано» без «держится» человек читает как «всё хорошо»."""
    lines = []
    for group, kinds in groups.items():
        numbers = {item for _, ids in kinds for item in ids}
        need, ask, skip = (sum(kind == name for kind, _ in kinds) for name in ("требование", "вопрос", "не нужно"))
        if skip == len(kinds):
            lines.append(f"- {group}: не нужно")
            continue
        held = [sum(states.get(item) == state for item in numbers) for state in range(3)]
        line = f"- {group}: требования записаны по {need} из {len(kinds) - skip} нужных признаков"
        if numbers:
            line += f"; держится {held[0]}, не держится {held[1]}, не проверено {held[2]}"
        if ask:
            line += f"; ждёт ответа {ask}"
        if len(kinds) - need - ask - skip:
            line += f"; не разобрано {len(kinds) - need - ask - skip}"
        lines.append(line)
    return lines


def state(row):
    """Номер состояния по порядку NOW; None, если колонка не заполнена."""
    now = row[8].lower() if len(row) == len(NEED_FIELDS) else ""
    return next((number for number, word in enumerate(NOW) if now.startswith(word)), None)


def summary_needs(rows):
    states = [state(row) for row in rows]
    return [f"Всего требований {len(states)}: держится {states.count(0)}, не держится {states.count(1)}, не проверено {states.count(2)}"]


def main(argv=None):
    parser = argparse.ArgumentParser(description="Проверяет журнал нефункциональных требований")
    parser.add_argument("journal")
    parser.add_argument("--only", action="append", metavar="ФУНКЦИЯ", help="проверить только эту функцию; можно повторять")
    args = parser.parse_args(argv)
    path = Path(args.journal)
    if not path.is_file():
        print(f"Нет файла {path}. Скопируй шаблон: {TEMPLATE}")
        return 2
    errors, summary = check_files(path, args.only)
    if errors:
        print(f"Прогон не готов, замечаний {len(errors)}:")
        print("\n".join(f"- {error}" for error in errors))
        return 1
    print("Прогон полный.")
    print("\n".join(summary))
    print("Форма проверена. Верны ли требования по смыслу, проверяет человек или независимая сессия.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
