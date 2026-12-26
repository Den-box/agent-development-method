"""События С1–С13 у функций, которые меняет задача: что проект уже решил и что надо решить до кода."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "nfr" / "scripts"))

import check_nfr as nfr
from checks_core import CHANGES, card_value, conflict_cards, conflict_texts, impact_answers, layer_disabled, load_json, project_root
from tracking import DATED, EVENTS, call, card, empty, is_epic, one_line, read_table, set_field, small, write_table

RULE, SHARED, REFUSED, LATER, ASKED, BLANK = "требование", "общее правило", "не подходит", "открытый вопрос", "вопрос человеку", "пусто"
FUNCTIONS, BUG, NOTHING = "функции", "мелкий баг", "нет"
RECORD = "Найденное в спеку"
# Две буквы и больше: ФТ-3 — функция, а Н-3, В-3 и К-3 — требование, вопрос и карточка.
FUNCTION = re.compile(r"[A-ZА-ЯЁ]{2,}-\d+")
# «Да» на эти вопросы означает, что поведение меняется: сказать «функций не меняю» уже нельзя.
BEHAVIOUR = ("1", "2", "3", "4")


def changed(workspace):
    return parse(card_value(workspace, CHANGES))


def parse(value):
    """Что записано в карточке: функции, событие мелкого бага или причина, почему функций нет."""
    names = [part.strip() for part in re.split(r";|,\s*(?=[A-ZА-ЯЁ]{2,}-\d)", value) if part.strip()]
    if re.match(r"нет\b", value.lower()):
        return NOTHING, []
    if names and all(FUNCTION.match(name) for name in names):
        return FUNCTIONS, names
    return (BUG if nfr.events(value) else None), []


def key(name):
    return FUNCTION.match(name).group()


def read(path):
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def questions():
    """Название события и вопрос к нему — из списка скилла, второй копии нет."""
    path = Path(nfr.__file__).resolve().parents[1] / "references" / "events.md"
    rows = next(rows for title, rows in nfr.tables(read(path)).items() if title.startswith("С1–С13"))
    return {row[0]: (row[1], row[2]) for row in rows}


def known(project, name):
    """Что проект уже решил про события функции. Общее правило действует на все функции, поэтому годится и для новой."""
    needs = {row[0]: " ".join(row[2:4]) for row in nfr.need_rows(read(project / "spec.md"))}
    rows = [row for row in nfr.tables(read(project / "nfr.md")).get(nfr.FUNCTIONS, []) if len(row) == 4]
    own = [row for row in rows if nfr.matches(row[0], name)]
    found = {}
    for cell, state in [(row[2], SHARED) for row in rows] + [pair for row in own for pair in ((row[3], REFUSED), (row[2], SHARED), (row[1], RULE))]:
        for piece in cell.split(";"):
            ids = [item for item in nfr.NEED.findall(piece) if item in needs]
            if state == REFUSED:
                text, where = nfr.EVENT.sub("", piece).strip(" ,.:—–-"), "nfr.md"
            else:
                text, where = "; ".join(needs[item] for item in ids), ", ".join(ids)
            if text and not nfr.empty(piece):
                shown = LATER if text.lower().startswith(LATER) else state
                found.update({code: (shown, text, where) for code in nfr.events(piece)})
    return found


def fill(workspace):
    """Строки событий в карточке: решённое в проекте подставляется, записанное агентом не трогается."""
    kind, names = changed(workspace)
    if kind != FUNCTIONS:
        return []
    old = {(key(row[0]), row[1]): row for row in read_table(card(workspace), EVENTS) or [] if FUNCTION.match(row[0]) and row[2] != BLANK}
    rows = []
    for name in names:
        found = known(project_root(workspace), key(name))
        rows += [[name, *(old.get((key(name), code)) or [name, code, *found.get(code, (BLANK, "—", "—"))])[1:]] for code in nfr.FUNCTION_EVENTS]
    write_table(card(workspace), EVENTS, rows)
    return rows


def show(workspace, only_blank=False):
    """Список для агента: по каждой функции все события и что с ними."""
    rows, names, lines = fill(workspace), questions(), []
    for name in dict.fromkeys(row[0] for row in rows):
        lines.append(f"{'Пусто' if only_blank else 'События'} у функции «{name}»:")
        for _, code, state, text, where in (row for row in rows if row[0] == name and (row[2] == BLANK or not only_blank)):
            title, question = names[code]
            lines.append(f"- {code} {title}" + (f"{'' if only_blank else f' — {BLANK}'}. {question}" if state == BLANK else f" — {state}: {text}" + ("" if empty(where) else f" ({where})")))
    blanks = [row for row in rows if row[2] == BLANK]
    if blanks:
        mark = f"'{key(blanks[0][0])} {blanks[0][1]}'"
        lines += [
            f"На каждое пустое — одна команда; похожие можно вместе: '{key(blanks[0][0])} С7-С9'.",
            "Есть основание: документ, расчёт, источник или слова человека. Число тоже предлагаешь ты, а решает человек:",
            call("mark", workspace, f"{mark} --result '<что должно быть>' --where '<основание или Н-N, если это общее правило>'"),
            "Основания нет — это вопрос человеку, а не догадка:",
            call("mark", workspace, f"{mark} --need '<вопрос о том, что случится или что он потеряет>'"),
            "Событие к функции не относится:",
            call("mark", workspace, f"{mark} --skip '<почему>'"),
        ]
    elif rows and not only_blank:
        asked, found = [row for row in rows if row[2] == ASKED], found_here(workspace)
        lines += [f"Задай человеку вопросы: {'; '.join(row[3] for row in asked)}"] if asked else []
        lines += [f"Внеси в «Готово, когда», и у каждого будет тест: {'; '.join(f'{key(row[0])} {row[1]} — {row[3]}' for row in found)}"] if found else []
    return "\n".join(lines)


def hint(workspace):
    if small(workspace):
        return (
            "мелкий баг — одной строкой: какое событие С1–С13 его вызвало и какой тест это сторожит:\n"
            + call("mark", workspace, f"'{CHANGES}' --result '<С6, нажали дважды>' --where '<тест>'")
            + "\nни одно событие не подходит:\n" + call("mark", workspace, f"'{CHANGES}' --skip '<почему>'")
        )
    return (
        "добавляет или меняет:\n" + call("mark", workspace, f"'{CHANGES}' --result '<ФТ-3. Что делает; ФТ-4. Что делает>'")
        + "\nне меняет, например документация или сборка:\n" + call("mark", workspace, f"'{CHANGES}' --skip '<почему>'")
    )


def next_event(workspace):
    """Подсказка после уровней: записать функции, потом закрыть пустые события."""
    if changed(workspace)[0] is None:
        return "Дальше обязательно: запиши, какие функции меняет задача. Номер ФТ-N возьми из spec.md, у новой — следующий свободный.\n" + hint(workspace)
    if small(workspace):
        return ""
    blanks = [row for row in fill(workspace) if row[2] == BLANK]
    return "Дальше обязательно: реши, что будет при каждом событии.\n" + show(workspace, only_blank=True) if blanks else ""


# --- отметки


def take_mark(workspace, name, result, where, skip, need):
    """Отметки про функции и события; None, если строка не отсюда."""
    if one_line(name).lower() == CHANGES.lower():
        return mark_functions(workspace, result, where, skip)
    if one_line(name).lower() == RECORD.lower():
        return mark_record(workspace, result, skip)
    if FUNCTION.match(one_line(name)):
        return mark_event(workspace, one_line(name), result, where, skip, need)
    return None


def mark_functions(workspace, result, where, skip):
    if result is None and skip is None:
        raise ValueError("нужно --result или --skip:\n" + hint(workspace))
    value = one_line(f"нет: {skip}" if skip is not None else result)
    kind, _ = parse(value)
    if kind is None:
        raise ValueError("функцию начни с номера: «ФТ-3. Отмена заказа»; несколько — через точку с запятой")
    if kind == BUG:
        if empty(where):
            raise ValueError("добавь --where: какой тест это сторожит. Без него баг вернётся")
        value = f"{value}; сторожит {one_line(where)}"
    set_field(card(workspace), CHANGES, value)
    return f"Отмечено: {CHANGES} — {value}"


def mark_event(workspace, name, result, where, skip, need):
    function, codes = key(name), nfr.events(name[FUNCTION.match(name).end():].upper())
    rows = fill(workspace)
    if function not in {key(row[0]) for row in rows}:
        raise ValueError(f"функции {function} нет в строке «{CHANGES}»:\n" + hint(workspace))
    if not codes or set(codes) - set(nfr.FUNCTION_EVENTS):
        raise ValueError(f"назови события С1–С13: '{function} С6' или '{function} С7-С9'")
    if result is not None:
        if empty(where):
            raise ValueError("добавь --where: на чём это основано. Основания нет — спроси человека: --need '<вопрос>'")
        needs = {row[0]: " ".join(row[2:4]) for row in nfr.need_rows(read(project_root(workspace) / "spec.md"))}
        ids = nfr.NEED.findall(where)
        if [item for item in ids if item not in needs]:
            raise ValueError(f"в spec.md нет требования {', '.join(item for item in ids if item not in needs)}")
        values = [SHARED, "; ".join(needs[item] for item in ids), ", ".join(ids)] if ids else [RULE, result, where]
    elif need is not None:
        values = [ASKED, need, "—"]
    else:
        values = [LATER if skip.lower().startswith(LATER) else REFUSED, skip, "—"]
        cards = {heading.split(".")[0] for text in conflict_texts(workspace) for heading, _ in conflict_cards(text)}
        if values[0] == LATER and not set(re.findall(r"К-\d+", skip)) & cards:
            raise ValueError("у отложенного вопроса назови карточку из conflicts.md: --skip 'открытый вопрос К-N: <какой>'")
    for row in rows:
        if key(row[0]) == function and row[1] in codes:
            row[2:] = values
    write_table(card(workspace), EVENTS, rows)
    return f"Отмечено: {function} {', '.join(codes)} — {values[0]}: {one_line(values[1])}"


def mark_record(workspace, result, skip):
    answer = one_line(result if result is not None else skip)
    if not DATED.search(answer):
        raise ValueError("назови, кто и когда ответил, с датой ГГГГ-ММ-ДД")
    if skip is not None and not re.search("[«\"].+[»\"]", answer):
        raise ValueError("отказ запиши словами человека: --skip '«<его слова>», <кто>, ГГГГ-ММ-ДД'")
    set_field(card(workspace), RECORD, f"{'да' if skip is None else 'нет'}: {answer}")
    return f"Отмечено: {RECORD} — {card_value(workspace, RECORD)}"


# --- проверки


def found_here(workspace):
    """Требования, которых в проекте не было: их нашла эта задача."""
    return [row for row in read_table(card(workspace), EVENTS) or [] if row[2] == RULE and not nfr.NEED.search(row[4])]


def in_criteria(workspace):
    """Какие события уже названы в критериях: {("ФТ-3", "С6"), …}."""
    named = set()
    for requirement in load_json(Path(workspace) / "requirements.json", []) or []:
        for part in str(requirement.get("events", "")).split(";"):
            match = FUNCTION.search(part)
            if match:
                named |= {(match.group(), code) for code in nfr.events(part[match.end():])}
    return named


def ask_to_record(workspace):
    """Вопрос человеку в конце задачи; пусто, если спрашивать не о чем или ответ уже есть."""
    found = found_here(workspace) if changed(workspace)[0] == FUNCTIONS else []
    if not found or card_value(workspace, RECORD) or layer_disabled(workspace, "spec.md"):
        return ""
    return (
        "спроси человека, записать ли в описание системы то, что решили по ходу задачи (текст — pipelines/change.md, шаг З): "
        + "; ".join(row[3] for row in found) + "\nсогласился:\n" + call("mark", workspace, f"'{RECORD}' --result '<кто>, ГГГГ-ММ-ДД'")
        + "\nотказался, требование останется в карточке:\n" + call("mark", workspace, f"'{RECORD}' --skip '«<его слова>», <кто>, ГГГГ-ММ-ДД'")
    )


def journal_row(rows):
    """Готовая строка для nfr.md из событий карточки: вручную тринадцать событий переписывают с пропусками."""
    cells = {RULE: [], SHARED: [], REFUSED: []}
    for _, code, state, text, where in rows:
        if state in (RULE, SHARED):
            cells[state].append(f"{code} → {where if nfr.NEED.search(where) else 'Н-<номер>'}")
        else:
            cells[REFUSED].append(f"{code} — {text.replace(';', ',')}")
    return "| " + " | ".join([rows[0][0], *("; ".join(cell) or "—" for cell in cells.values())]) + " |"


def check_recorded(workspace):
    """Человек согласился — требование действительно лежит в спеке; слова «записал» этого не доказывают."""
    question = ask_to_record(workspace)
    if question:
        return ["Найденное в задаче не записано: " + question]
    if not card_value(workspace, RECORD).startswith("да"):
        return []
    project, errors, functions = project_root(workspace), [], []
    rows = read_table(card(workspace), EVENTS) or []
    for name in dict.fromkeys(row[0] for row in found_here(workspace)):
        functions.append(key(name))
        written = known(project, key(name))
        missing = [row for row in found_here(workspace) if row[0] == name and written.get(row[1], ("",))[0] not in (RULE, SHARED)]
        if missing:
            errors.append(
                f"{name}: человек согласился записать, а в спеке этого нет: {', '.join(f'{row[1]} «{row[3]}»' for row in missing)}.\n"
                f"1. В spec.md под описанием функции поставь таблицу по skills/nfr/assets/spec-quality.md, у каждого требования — свой номер Н-N.\n"
                f"2. В nfr.md, раздел «{nfr.FUNCTIONS}», поставь строку, вместо <номер> — эти номера. Файла нет — скопируй skills/nfr/assets/nfr.md:\n"
                f"{journal_row([row for row in rows if row[0] == name])}\n"
                f"3. Там же, в разделе «{nfr.COVERAGE}», поставь ссылку Н-N у подходящего признака."
            )
    return errors or (nfr.check_files(project / "nfr.md", functions)[0] if functions else [])


def check_events(workspace, stage):
    if is_epic(workspace):
        return []
    if stage == "package":
        return check_recorded(workspace)
    kind, _ = changed(workspace)
    if kind is None:
        return ["Не записано, какие функции меняет задача: " + hint(workspace)]
    if kind == NOTHING:
        yes = [question for question in BEHAVIOUR if impact_answers(workspace).get(question, {}).get("answer") == "yes"]
        return [f"Записано «функций не меняет», а на вопрос {', '.join(yes)} ответ «да»: поведение меняется. Назови функции: " + hint(workspace)] if yes else []
    if kind == BUG:
        return [] if small(workspace) else ["Одной строки хватает мелкому багу, где на все восемь вопросов «нет». Назови функции: " + hint(workspace)]
    rows = fill(workspace)
    if small(workspace) and any(row[2] == BLANK for row in rows):
        return ["На все восемь вопросов «нет», события по одному не нужны: " + hint(workspace)]
    errors = []
    for name in dict.fromkeys(row[0] for row in rows):
        blanks = [row[1] for row in rows if row[0] == name and row[2] == BLANK]
        if blanks:
            errors.append(f"{name}: не решено, что будет при {', '.join(blanks)}")
    if stage == "after-a":
        errors += [f"{key(row[0])} {row[1]}: ответ человека не записан. Вопрос был: {row[3]}" for row in rows if row[2] == ASKED]
        named = in_criteria(workspace)
        errors += [
            f"{key(row[0])} {row[1]} «{row[3]}»: нет критерия, значит не будет и теста. Добавь требование в requirements.json и укажи в нём \"events\": \"{key(row[0])} {row[1]}\""
            for row in found_here(workspace) if (key(row[0]), row[1]) not in named
        ]
    return errors
