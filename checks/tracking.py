"""Трекинг задачи. Агент ставит отметки в одной карточке, а статус, эпик, список задач и карту проекта собирают команды."""
import re
import shlex
from datetime import date
from pathlib import Path

from checks_core import ABOUT, CARD_FIELDS, DOCUMENT_SECTIONS, LAYER_DOCUMENTS, QUESTION_IDS, SCALE_LAYERS, SECTIONS, SKILL_SECTIONS, card_value, conflict_cards, conflict_texts, impact_answers, layer_disabled, load_json, project_root, project_sections, section_mark, section_name, with_titles, written

DIVE, FOUND, LEVELS, EVENTS, PARTS = "Погружение", "Найденные решения", "Уровни", "События", "Части"
LOOK, KIND, RUN, JUDGE, RESEARCH, TOGETHER = "Посмотрел проект", "Таск или эпик", "Проверил запуском", "Оценил решения", "Ресерч", "Все части вместе"
TASK_DIVE = (LOOK, KIND, RUN, JUDGE, RESEARCH)
EPIC_DIVE = (LOOK, KIND, RESEARCH, TOGETHER)
MAY_SKIP = (RUN, RESEARCH)
FACTS = ("Ещё где-то или в документе", "Кому можно", "Отказ и повтор", "Тесты", "Понятно почему")
HEADERS = {
    DIVE: ("Шаг", "Состояние", "Что узнал", "Где видно"),
    FOUND: ("Решение", "Где", *FACTS, "Вывод"),
    LEVELS: ("Уровень", "Состояние", "Что нужно или сделано", "Где видно"),
    EVENTS: ("Функция", "Событие", "Решение", "Что должно быть", "Основание"),
    PARTS: ("№", "Часть", "После", "Согласие"),
}
TODO, DONE, NOT_NEEDED = "не начато", "готово", "не нужен"
DECIDE, OPEN, CLOSED, UNTOUCHED = "решить", "открыт", "закрыт", "не задевает"
SKIPPED_BY_ANSWERS = "на связанные вопросы ответ «нет»"
CODE, TESTS = SECTIONS[5], SECTIONS[6]
# Что скилл слоя рассказал о документе: по этим трём словам человек видит полную картину задетой части.
FOUND_IN_DOCUMENT = "есть: <что записано, сошлось ли с кодом>; нет: <чего не хватает для этой задачи>; спросить: <вопрос или «нечего»>"
DEFAULT_NEEDS = {CODE: "изменение по критериям и независимое ревью", TESTS: "проверка на каждый критерий"}
STATUSES = (
    "в очереди", "отложено", "отменена", "анализ", "ждёт ответа", "ждёт «да»", "разработка", "у разработчика", "MR открыт", "слита",
    "стенд / приёмка", "готова к выкатке", "наблюдение", "закрыта",
)
WAITING = ("ждёт ответа", "ждёт «да»")
# Итог отдан человеку: другую часть брать уже можно. Принял он её, только когда код слит, — до этого часть могут вернуть.
READY = STATUSES[STATUSES.index("у разработчика"):]
ACCEPTED = STATUSES[STATUSES.index("слита"):]
# Решение человека не делать: сейчас или совсем.
LATER_PART, CANCELED = "отложено", "отменена"
IDLE = ("в очереди", LATER_PART, CANCELED)
# Уровни после кода пропускают молча чаще всего: одного «не нужно» для них мало.
REASONED = SECTIONS[7:11]
BARE = re.compile(
    r"\b(?:не|нет|без|нужн\w*|нужен|требу\w*|меня\w*|задева\w*|затрагива\w*|каса\w*|изменени\w*|для|в|на|и|задач\w*|уров\w*|эт\w*|его|е[её]|тут|здесь|там|нам|пока|ничего"
    r"|наблюдени\w*|сопровождени\w*|выкатк\w*|стенд\w*|при[её]мк\w*)\b", re.I,
)
DATED = re.compile(r"\d{4}-\d{2}-\d{2}")
INDEX_COLUMNS = ("Задача", "Статус", "Кого ждём", "Следующее действие", "Дата", "Эпик")


def one_line(value):
    return " ".join(str(value or "").replace("|", "/").split())


def empty(value):
    return one_line(value) in {"", "—", "-"} or bool(re.search(r"<[^>]+>", one_line(value)))


# --- таблицы карточки


def read_table(path, heading):
    path = Path(path)
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    section = re.search(rf"(?ms)^## {re.escape(heading)}[ \t]*$(.*?)(?=^## |\Z)", text)
    if not section:
        return None
    lines = [line for line in section.group(1).splitlines() if line.startswith("|")]
    size = len(HEADERS[heading])
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in lines[2:]]
    if heading == LEVELS:
        rows = [[section_name(row[0]), *row[1:]] for row in rows]
    return [(row + ["—"] * size)[:size] for row in rows]


def table(columns, rows):
    lines = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    return "\n".join(lines + ["| " + " | ".join(one_line(cell) or "—" for cell in row) + " |" for row in rows])


def write_table(path, heading, rows):
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    body = f"## {heading}\n\n{table(HEADERS[heading], rows)}\n"
    section = re.search(rf"(?ms)^## {re.escape(heading)}[ \t]*$(.*?)(?=^## |\Z)", text)
    if section:
        notes = "\n".join(line for line in section.group(1).splitlines() if not line.startswith("|")).strip()
        body += f"\n{notes}\n" if notes else ""
        text = text[:section.start()] + body + ("\n" if section.end() < len(text) else "") + text[section.end():]
    else:
        text = text.rstrip("\n") + "\n\n" + body
    path.write_text(text, encoding="utf-8")


def set_field(path, field, value):
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    line = f"- {field}: {one_line(value)}"
    pattern = rf"(?m)^- {re.escape(field)}:.*$"
    path.write_text(re.sub(pattern, lambda _: line, text, count=1) if re.search(pattern, text) else text.rstrip("\n") + "\n" + line + "\n", encoding="utf-8")


def card(workspace):
    path = Path(workspace) / "task.md"
    if not path.is_file():
        raise ValueError(f"нет карточки {path}: сначала заведи задачу командой start")
    return path


def is_epic(workspace):
    return card_value(workspace, "Вид") == "эпик"


def new_card(name, title, epic=None):
    lines = [f"# Задача {name}: {title}", "", "- Запрос: дословно в `request.txt`"]
    if epic:
        lines.append(f"- Эпик: {epic}, слова человека — в его `request.txt`")
    lines += [f"- {field}: <{hint}>" for field, hint in CARD_FIELDS.items()]
    return "\n".join(lines) + "\n"


def add_tables(workspace, epic=None):
    """Место под погружение есть в карточке с первой минуты: чего в ней нет, то слабая модель пропускает."""
    path = card(workspace)
    if read_table(path, DIVE) is None:
        rows = [[name, TODO, "—", "—"] for name in TASK_DIVE]
        if epic:
            rows[0][1:] = [DONE, f"посмотрел для всего эпика {epic}", f"tasks/{epic}/task.md"]
            rows[1][1:] = [DONE, f"таск: часть эпика {epic}", f"tasks/{epic}/task.md"]
        write_table(path, DIVE, rows)
    if read_table(path, FOUND) is None:
        write_table(path, FOUND, [])


# --- список задач


def index_path(project):
    return Path(project) / "tasks" / "index.md"


def read_index(project):
    path = index_path(project)
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    positions = [number for number, line in enumerate(lines) if line.startswith("|")]
    if not positions:
        return "\n".join(lines).strip() or "# Задачи", [], ""
    cells = [[cell.strip() for cell in lines[number].strip().strip("|").split("|")] for number in positions]
    rows = []
    for values in cells[2:]:
        known = dict(zip(cells[0], values))
        rows.append({column: known.get(column) or "—" for column in INDEX_COLUMNS})
    after = [line for line in lines[positions[0]:] if not line.startswith("|")]
    return "\n".join(lines[:positions[0]]).strip() or "# Задачи", rows, "\n".join(after).strip()


def write_index(project, before, rows, after=""):
    path = index_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = before + "\n\n" + table(INDEX_COLUMNS, [[row[column] for column in INDEX_COLUMNS] for row in rows]) + "\n"
    path.write_text(text + (f"\n{after}\n" if after else ""), encoding="utf-8")


def row_name(row):
    return re.split(r"\s*:\s*", row["Задача"], maxsplit=1)[0]


def row_title(row):
    parts = re.split(r"\s*:\s*", row["Задача"], maxsplit=1)
    return parts[1] if len(parts) > 1 else parts[0]


def find_row(project, name):
    return next((row for row in read_index(project)[1] if row_name(row) == name), None)


def set_row(project, name, title=None, status=None, who=None, action=None, epic=None):
    before, rows, after = read_index(project)
    row = next((row for row in rows if row_name(row) == name), None)
    if row is None:
        row = {column: "—" for column in INDEX_COLUMNS}
        row["Задача"] = f"{name}: {one_line(title or name)}"
        rows.append(row)
    for column, value in (("Статус", status), ("Кого ждём", who), ("Следующее действие", action), ("Эпик", epic)):
        if value is not None:
            row[column] = one_line(value) or "—"
    row["Дата"] = date.today().isoformat()
    write_index(project, before, rows, after)


def set_status(workspace, status, who="—", action="—"):
    workspace = Path(workspace)
    if workspace.parent.name != "tasks":
        return
    if status not in STATUSES:
        raise ValueError(f"нет статуса «{status}»; бывают: {', '.join(STATUSES)}")
    if find_row(project_root(workspace), workspace.name) is None and not (workspace / "task.md").is_file():
        raise ValueError(f"задачи {workspace.name} нет в списке: сначала заведи её командой start")
    set_row(project_root(workspace), workspace.name, status=status, who=who, action=action)


def change_status(workspace, status, who="—", action="—"):
    """Статус вручную. То, что доказывают команды, словом не заменить."""
    workspace = Path(workspace)
    if status == LATER_PART and not DATED.search(action):
        raise ValueError("у «отложено» нужно --next: кто и когда это решил, с датой ГГГГ-ММ-ДД")
    if status == CANCELED:
        cancel(workspace, who, action)
        return
    if status in READY:
        if is_epic(workspace):
            raise ValueError(f"эпик закрывает отметка «{TOGETHER}», а не статус")
        steps = load_json(workspace / "steps.json", []) or []
        if not any(step.get("step") == "Z" and step.get("status") == "done" for step in steps):
            raise ValueError(f"«{status}» бывает только после итога: сначала next --stage package")
    set_status(workspace, status, who, action)


def cancel(workspace, who, action):
    """Задача больше не нужна. Это решает человек, и это не «готово»."""
    project = project_root(workspace)
    row = find_row(project, workspace.name)
    if not DATED.search(action) or len(re.sub(r"[\W\d]", "", action)) < 10:
        raise ValueError("у «отменена» нужно --next: почему, кто и когда это решил, с датой ГГГГ-ММ-ДД")
    if row and row["Статус"] in READY:
        raise ValueError(f"«{row_title(row)}» уже {row['Статус']}: готовое не отменяют. Убрать сделанное — это новая задача")
    set_status(workspace, CANCELED, who, action)
    # Эпик отменён — его недоделанные части тоже; готовые остаются готовыми.
    for part in parts(workspace) if is_epic(workspace) else []:
        if part["Статус"] not in READY and part["Статус"] != CANCELED:
            set_row(project, row_name(part), status=CANCELED, who=who, action=action)


# --- отметки


def call(name, workspace, tail=""):
    return f"python3 checks/run.py {name} {shlex.quote(str(workspace))}{' ' + tail if tail else ''}"


def mark(workspace, name, result=None, where=None, skip=None, need=None):
    """Одна команда на все отметки карточки: погружение, уровни, функции и события."""
    from events import take_mark

    path = card(workspace)
    given = [value for value in (result, skip, need) if value is not None]
    if len(given) != 1 or empty(given[0]):
        raise ValueError("нужно ровно одно: --result «что узнал или сделал», --skip «почему не нужно» или --need «что нужно на уровне», без <…>")
    taken = take_mark(workspace, name, result, where, skip, need)
    if taken:
        return taken
    wanted = section_name(re.sub(r"^\d+\.\s*", "", one_line(name))).lower()
    for heading in (DIVE, LEVELS):
        rows = read_table(path, heading) or []
        row = next((row for row in rows if row[0].lower() == wanted), None)
        if row:
            break
    else:
        known = [row[0] for heading in (DIVE, LEVELS) for row in read_table(path, heading) or []]
        raise ValueError(f"в карточке нет строки «{name}»; есть: {', '.join(known) or 'ничего, повтори команду start'}")
    if result is not None and empty(where) and row[0] != KIND:
        raise ValueError("добавь --where: файл, команда с выводом, ссылка или чьи слова. Без места отметка — догадка")
    if heading == DIVE:
        mark_dive(workspace, row, result, where, skip, need)
    elif need is not None:
        row[1:] = [OPEN, need, where or "—"]
    elif skip is not None:
        if row[0] in REASONED and len(re.sub(r"[\W\d_]", "", BARE.sub("", skip))) < 8:
            raise ValueError(f"«{row[0]}»: одного «не нужно» мало, назови причину. Например: «меняется только текст ошибки, новых событий нет»")
        row[1:] = [UNTOUCHED, skip, "—"]
    else:
        row[1:] = [CLOSED, result, where]
    write_table(path, heading, rows)
    if row[0] == TOGETHER:
        set_status(workspace, "закрыта")
    return f"Отмечено: {row[0]} — {row[1]}: {one_line(row[2])}"


def mark_dive(workspace, row, result, where, skip, need):
    if need is not None:
        raise ValueError("--need — только для уровней")
    if row[0] == JUDGE:
        raise ValueError("оценка следует из фактов, поэтому ставится командой judge:\n" + hint(workspace, JUDGE))
    if skip is not None:
        if row[0] not in MAY_SKIP:
            raise ValueError(f"«{row[0]}» пропустить нельзя")
        # Пока нет ответов на восемь вопросов, неизвестно, мелкая ли правка: тогда решит проверка ask.
        if row[0] == RESEARCH and not unanswered(impact_answers(workspace)) and research_reasons(workspace):
            raise ValueError(f"ресерч обязателен: {'; '.join(research_reasons(workspace))}. Отметь:\n{hint(workspace, RESEARCH).splitlines()[0]}")
        row[1:] = [NOT_NEEDED, skip, "—"]
        return
    if row[0] == KIND and not result.strip().lower().startswith("таск"):
        raise ValueError("для одной задачи пиши «таск: <почему результат один>»; для эпика — команда epic:\n" + hint(workspace, KIND))
    if row[0] == RESEARCH and not re.search(r"https?://", where) and not result.strip().lower().startswith("проверить не смог"):
        raise ValueError("у ресерча нужна ссылка на первоисточник в --where. Источник недоступен — напиши «проверить не смог: <почему>»")
    if row[0] == TOGETHER:
        rest = [part for part in parts(workspace) if part["Статус"] not in {*ACCEPTED, LATER_PART, CANCELED}]
        if rest:
            unfinished = [row_title(part) for part in rest if part["Статус"] not in READY]
            looking = [row_title(part) for part in rest if part["Статус"] in READY]
            raise ValueError("; ".join(filter(None, (
                f"части ещё не готовы: {', '.join(unfinished)}" if unfinished else "",
                f"человек ещё не принял: {', '.join(looking)}. Принял и слил — отметь: status <часть> слита" if looking else "",
            ))))
        if not any(part["Статус"] in ACCEPTED for part in parts(workspace)):
            raise ValueError("ни одна часть не готова: проверять вместе нечего. Эпик отложен, а больше не нужен — отмени его: status <эпик> отменена")
    row[1:] = [DONE, result, where or "—"]


def judge(workspace, solution=None, where=None, facts=None, proof=None, none=None):
    """Оценку выводит команда из пяти ответов: впечатление модели может быть неверным."""
    path = card(workspace)
    found = read_table(path, FOUND) or []
    dive = read_table(path, DIVE) or []
    row = next((row for row in dive if row[0] == JUDGE), None)
    if row is None:
        raise ValueError("в карточке нет строки «Оценил решения»: повтори команду start; у эпика её нет, оценивается каждая часть")
    if none is not None:
        if empty(none):
            raise ValueError("--none: напиши, где искал похожее")
        if found:
            raise ValueError("в карточке уже есть найденные решения, «похожего нет» с ними спорит")
        row[1:] = [DONE, "похожего нет", none]
        write_table(path, DIVE, dive)
        return "Оценка: похожего нет"
    if empty(solution) or empty(where):
        raise ValueError("нужны --solution «решение простыми словами» и --where «файл, коммит или документ»")
    answers = []
    for name, value in zip(FACTS, facts):
        match = re.fullmatch(r"(да|нет|не подходит)(?:\s*[,.:;—–-]\s*(.+))?", one_line(value), re.I)
        if not match:
            raise ValueError(f"«{name}»: начни ответ с «да», «нет» или «не подходит»")
        if match.group(1).lower() != "нет" and empty(match.group(2)):
            raise ValueError(f"«{name}»: после «{match.group(1).lower()}» нужно место или причина через запятую. Места нет — значит «нет»")
        answers.append(match.group(1).lower())
    if not empty(proof):
        verdict = f"костыль, {one_line(proof)}"
    elif "нет" not in answers and "да" in answers:
        verdict = "архитектурное"
    else:
        verdict = "не уверен"
    line = [solution, where, *facts, verdict]
    found = [item for item in found if item[0] != one_line(solution)] + [[one_line(cell) for cell in line]]
    write_table(path, FOUND, found)
    row[1:] = [DONE, "; ".join(f"{item[0]} — {item[-1].split(',')[0]}" for item in found), "таблица «Найденные решения»"]
    write_table(path, DIVE, dive)
    return f"Вывод: {verdict}"


# --- уровни


def sections_for(question):
    """Уровни берутся из таблицы масштаба: и по документам, и по скиллам, которыми закрывают вопрос."""
    documents, skills = ([part.strip() for part in column.split(",")] for column in SCALE_LAYERS[question])
    return sorted({DOCUMENT_SECTIONS[name] for name in documents if name in DOCUMENT_SECTIONS} | {SKILL_SECTIONS[name] for name in skills if name in SKILL_SECTIONS})


def touched_levels(answers):
    touched = {}
    for question in QUESTION_IDS:
        if answers.get(question, {}).get("answer") == "yes":
            for number in sections_for(question):
                touched.setdefault(number, []).append(question)
    return touched


def unanswered(answers):
    return [question for question in QUESTION_IDS if answers.get(question, {}).get("answer") not in {"yes", "no"} or not answers[question].get("evidence")]


def levels(workspace):
    """Подставляет уровни по восьми вопросам: по памяти их забывают."""
    path = card(workspace)
    answers = impact_answers(workspace)
    if unanswered(answers):
        raise ValueError(f"в impact.json нет ответа да/нет с доказательством на вопросы: {', '.join(unanswered(answers))}. Вопросы — в skills/scale/SKILL.md")
    touched = touched_levels(answers)
    known = {row[0]: row for row in read_table(path, LEVELS) or []}
    rows = []
    for number, name in enumerate(SECTIONS, 1):
        old = known.get(name)
        automatic = not old or old[1] == DECIDE or old[2] == SKIPPED_BY_ANSWERS or empty(old[2])
        if not automatic:
            rows.append(old)
        elif number in touched:
            rows.append([name, OPEN, "<что нужно на этом уровне>", f"вопросы: {', '.join(touched[number])}"])
        elif name in DEFAULT_NEEDS:
            rows.append([name, OPEN, DEFAULT_NEEDS[name], "—"])
        elif number <= 5 or not touched:
            rows.append([name, UNTOUCHED, SKIPPED_BY_ANSWERS, "—"])
        else:
            rows.append([name, DECIDE, "<задевает или нет и почему>", "—"])
    write_table(path, LEVELS, rows)
    shown = "Уровни задачи:\n" + "\n".join(f"- {row[0]} — {row[1]}: {row[2]}" for row in rows)
    waiting = [ABOUT[SECTIONS.index(row[0])] for row in rows if unread(workspace, row)]
    if waiting:
        shown += (
            "\nСкажи человеку сейчас, одним сообщением на все уровни. Ответа не жди, работай дальше:\n"
            f"«Сначала проверю, что уже записано о продукте, только в части, которую задевает задача: {'; '.join(waiting)}. Это займёт какое-то время. "
            "Зато потом покажу по каждому пункту, что записано, чего не хватает для этой задачи и что решать вам.»"
        )
    return shown


def set_level(workspace, name, state, text=None, where="—"):
    path = Path(workspace) / "task.md"
    rows = read_table(path, LEVELS) or []
    for row in rows:
        if row[0] == name and row[1] != UNTOUCHED:
            row[1:] = [state, text or DEFAULT_NEEDS.get(name, row[2]), where]
            write_table(path, LEVELS, rows)


def small(workspace):
    answers = impact_answers(workspace)
    return not unanswered(answers) and not touched_levels(answers)


# --- проверки


def research_reasons(workspace):
    """Почему без ресерча нельзя. Для мелкой правки, где на все восемь вопросов «нет», он не нужен."""
    if small(workspace):
        return []
    reasons = []
    rows = {row[0]: row for row in read_table(card(workspace), DIVE) or []}
    if "похожего нет" in rows.get(JUDGE, [""] * 3)[2]:
        reasons.append("похожего в проекте нет")
    weak = [row[0] for row in read_table(card(workspace), FOUND) or [] if not row[-1].startswith("архитектурное")]
    if weak:
        reasons.append(f"решение нельзя просто повторить: {', '.join(weak)}")
    if impact_answers(workspace).get("6", {}).get("answer") == "yes":
        reasons.append("задача касается денег, доступа или другого риска")
    return reasons


def check_dive(workspace):
    path = Path(workspace) / "task.md"
    rows = read_table(path, DIVE)
    if rows is None:
        return ["В карточке нет погружения: повтори команду start, она добавит таблицы"]
    if is_epic(workspace):
        return ["Это эпик: человеку показывают части, а разбирают каждую часть отдельно. Возьми часть: start <часть> --epic"]
    errors = [f"Погружение: не отмечено «{row[0]}»" for row in rows if row[1] not in {DONE, NOT_NEEDED} or empty(row[2])]
    missing = [name for name in TASK_DIVE if name not in {row[0] for row in rows}]
    errors += [f"Погружение: нет строки «{name}»" for name in missing]
    research = next((row for row in rows if row[0] == RESEARCH), None)
    if research and research[1] == NOT_NEEDED and research_reasons(workspace):
        errors.append(f"Ресерч обязателен: {'; '.join(research_reasons(workspace))}")
    return errors


def lost_cards(workspace, names):
    """Названные карточки, которых в conflicts.md нет."""
    known = {heading.split(".")[0] for text in conflict_texts(workspace) for heading, _ in conflict_cards(text)}
    return [name for name in names if name not in known]


def unread(workspace, row):
    """Чего не хватает, чтобы говорить о задетом слое с человеком: открыт ли документ и что в нём нашлось."""
    name, state, text, where = row
    number = SECTIONS.index(name) + 1 if name in SECTIONS else 0
    if state not in {OPEN, CLOSED} or number not in LAYER_DOCUMENTS or layer_disabled(workspace, ", ".join(LAYER_DOCUMENTS[number])):
        return ""
    if state == OPEN and not re.search(r"есть:.+нет:.+спросить:", text):
        return "не видно, что в документе есть, чего нет и о чём спросить"
    cards = re.findall(r"К-\d+", where)
    if not cards:
        return written(workspace, number, where)
    if lost_cards(workspace, cards):
        return f"карточки {', '.join(lost_cards(workspace, cards))} нет в conflicts.md"
    # Карточка с подключения говорит «документа нет», а не «чего не хватает этой задаче».
    task = Path(workspace).name
    about = [body for text in conflict_texts(workspace) for heading, body in conflict_cards(text) if heading.split(".")[0] in cards and task in body]
    return "" if about else with_titles(workspace, f"в карточке {', '.join(cards)} не сказано, чего не хватает этой задаче: допиши и назови {task}")


def layer_step(workspace, name):
    """Как разобрать задетый слой: скилл запускается сам, разрешения на это не спрашивают."""
    number = SECTIONS.index(name) + 1
    skill = next(skill for skill, section in SKILL_SECTIONS.items() if section == number)
    documents = " или ".join(LAYER_DOCUMENTS[number])
    return (
        f"Открой {documents}: есть ли там ответ для этой задачи. Нет — сам выполни skills/{skill}/SKILL.md в экспресс-режиме, только на задетую часть; разрешения не спрашивай, вопросы оставь для общего сообщения. "
        f"Нашёл ответ в источниках — запиши в документ. В источниках нет — это открытый вопрос, а не догадка: карточка в conflicts.md, в ней назови эту задачу. Отметь, место — {LAYER_DOCUMENTS[number][0]} «фраза оттуда» или К-N:\n"
        + call("mark", workspace, f"'{name}' --need '{FOUND_IN_DOCUMENT}' --where '<место>'")
    )


def layers_report(workspace):
    """Что сказать человеку о задетых слоях: те же строки, что стоят в карточке."""
    rows = [row for row in read_table(Path(workspace) / "task.md", LEVELS) or [] if row[0] in SECTIONS[:5] and row[1] != UNTOUCHED]
    if not rows:
        return []
    return ["По уровням, для сообщения человеку. Скажи прямо: проверена только часть, которую задевает задача, а не весь документ:"] + [with_titles(workspace, f"- {row[0]} — {row[2]}") for row in rows]


def not_transferred(workspace, name, text, where):
    """Решение закрытого уровня живёт в документе слоя, а не только в карточке задачи: карточку следующая задача не откроет."""
    number = SECTIONS.index(name) + 1
    if number not in LAYER_DOCUMENTS or layer_disabled(workspace, ", ".join(LAYER_DOCUMENTS[number])):
        return ""
    cards = re.findall(r"К-\d+", where)
    refused = re.search(r"не запис", where, re.I) and DATED.search(where) and re.search(r"[«\"].+[»\"]", where)
    if refused or (cards and not lost_cards(workspace, cards)):
        return ""
    problem = f"карточки {', '.join(lost_cards(workspace, cards))} нет в conflicts.md" if cards else written(workspace, number, where)
    if not problem:
        return ""
    document = LAYER_DOCUMENTS[number][0]
    return (
        f"Уровень «{name}»: решение не перенесено, {problem}. Запиши его в {' или '.join(LAYER_DOCUMENTS[number])} и отметь место:\n"
        + call("mark", workspace, f"'{name}' --result '{one_line(text)}' --where '{document} «<заголовок или фраза оттуда>»'")
        + "\nдокумента нет — спроси человека, завести ли. Не хочет: --where 'не записывать: «<его слова>», <кто>, ГГГГ-ММ-ДД'. Отложил: --where 'К-N'"
    )


def check_levels(workspace, stage):
    rows = read_table(Path(workspace) / "task.md", LEVELS)
    if rows is None:
        # Задачи, начатые до появления уровней, доводятся по прежним правилам.
        return [] if stage == "package" else ["В карточке нет уровней: ответь на восемь вопросов и запусти команду levels"]
    errors = []
    touched = {SECTIONS[number - 1] for number in touched_levels(impact_answers(workspace))}
    before_code = set(SECTIONS[:5])
    for name, state, text, where in rows:
        if state not in {DECIDE, OPEN, CLOSED, UNTOUCHED}:
            errors.append(f"Уровень «{name}»: неизвестное состояние «{state}»")
        elif name in touched and state == UNTOUCHED and text == SKIPPED_BY_ANSWERS:
            errors.append(f"Уровень «{name}»: ответы на вопросы изменились, повтори команду levels")
        elif state == DECIDE:
            errors.append(f"Уровень «{name}»: реши, задевает ли его задача, и запиши почему")
        elif empty(text):
            errors.append(f"Уровень «{name}»: не записано, что нужно")
        elif state == OPEN and (stage == "package" or (stage == "after-a" and name in before_code)):
            errors.append(f"Уровень «{name}» открыт: {text}")
        elif stage == "ask" and (lack := unread(workspace, [name, state, text, where])):
            errors.append(f"Уровень «{name}»: {lack}. {layer_step(workspace, name)}")
        elif state == CLOSED and stage == "package" and name in SECTIONS and (lost := not_transferred(workspace, name, text, where)):
            errors.append(lost)
    errors += [f"Нет уровня «{name}»: повтори команду levels" for name in SECTIONS if name not in {row[0] for row in rows}]
    return errors


# --- эпик


def parts(epic_workspace):
    epic_workspace = Path(epic_workspace)
    return [row for row in read_index(project_root(epic_workspace))[1] if row["Эпик"] == epic_workspace.name]


def parse_part(value):
    match = re.fullmatch(r"\s*([^\s/|:;]+)\s*:\s*([^;]+?)\s*(?:;\s*после\s+([^\s;]+)\s*)?", one_line(value))
    if not match or empty(match.group(2)):
        raise ValueError(f"часть «{value}»: пиши «имя-папки: Что получится» или «имя-папки: Что получится; после имя-другой-части»")
    return match.group(1), match.group(2), match.group(3) or "—"


def agree(workspace, decision):
    """Согласие записывается на показанные части. Добавленные позже ждут своего."""
    path = card(workspace)
    rows = read_table(path, PARTS)
    if not rows:
        raise ValueError("это не эпик: частей нет")
    if empty(decision) or not DATED.search(decision):
        raise ValueError("--agreed: кто и когда согласился, с датой ГГГГ-ММ-ДД")
    waiting = [row for row in rows if not DATED.search(row[3])]
    if not waiting:
        raise ValueError("на все части согласие уже есть")
    for row in waiting:
        row[3] = one_line(decision)
    write_table(path, PARTS, rows)
    before = card_value(workspace, "Решения человека")
    names = ", ".join(row[1].split(":", 1)[-1].strip() for row in waiting)
    set_field(path, "Решения человека", ("" if empty(before) else f"{before}; ") + f"{one_line(decision)} — {names}")
    set_row(project_root(workspace), Path(workspace).name, status="разработка", who="агент", action="взять часть")
    return f"Согласие записано: {names}"


def epic(workspace, done=None, together=None, new_parts=()):
    """Карточка из start сама становится эпиком: слова человека и погружение уже в ней."""
    workspace = Path(workspace)
    path = card(workspace)
    project = project_root(workspace)
    dive = {row[0]: row for row in read_table(path, DIVE) or []}
    was_epic = is_epic(workspace)
    if not was_epic:
        for name in (LOOK, RESEARCH):
            if dive.get(name, [name, TODO])[1] == TODO:
                raise ValueError(f"сначала отметь «{name}»:\n{hint(workspace, name, for_epic=True)}")
        if empty(done) or empty(together):
            raise ValueError("нужны --done «что человек сможет сделать, когда готово всё» и --together «какой путь пройти целиком и в какой части»")
    listed = {row_name(row): row for row in read_index(project)[1]}
    known = {name for name, row in listed.items() if row["Эпик"] == workspace.name}
    added = [parse_part(value) for value in new_parts]
    if len(known) + len(added) < 2 or not added:
        raise ValueError("у эпика не меньше двух частей: каждая — --part «имя-папки: Что получится»")
    names = list(known)
    for name, title, after in added:
        if name in names or name in listed or name == workspace.name:
            raise ValueError(f"имя «{name}» уже занято")
        if after != "—" and after not in names:
            raise ValueError(f"«{title}» идёт после «{after}», но такой части выше в списке нет")
        names.append(name)
    if not was_epic:
        title = path.read_text(encoding="utf-8").splitlines()[0].split(":", 1)[-1].strip()
        path.write_text("\n".join([
            f"# Эпик {workspace.name}: {title}", "", "- Запрос: дословно в `request.txt`", "- Вид: эпик", f"- Готово, когда: {one_line(done)}",
            f"- Проверка вместе: {one_line(together)}", "- Решения человека: <кто и когда согласился с частями и порядком>", "",
        ]), encoding="utf-8")
        rows = {LOOK: dive[LOOK], KIND: [KIND, DONE, f"эпик, частей: {len(added)}", "раздел «Части»"], RESEARCH: dive[RESEARCH], TOGETHER: [TOGETHER, TODO, "—", "—"]}
        write_table(path, DIVE, [rows[name] for name in EPIC_DIVE])
    existing = read_table(path, PARTS) or []
    write_table(path, PARTS, existing + [[str(number), f"{name}: {title}", after, "ждёт"] for number, (name, title, after) in enumerate(added, len(existing) + 1)])
    for name, title, after in added:
        set_row(project, name, title=title, status="в очереди", action=f"после {after}" if after != "—" else "—", epic=workspace.name)
    set_row(project, workspace.name, status="ждёт ответа", who="человек", action="согласиться с частями и порядком")
    lines = [f"{'Части добавлены' if was_epic else 'Эпик создан'}: {epic_title(workspace)}"]
    lines += [f"{number}. {row_title(row)} — {row['Статус']}" for number, row in enumerate(parts(workspace), 1)]
    return "\n".join(lines)


def epic_title(workspace):
    return row_title(find_row(project_root(workspace), Path(workspace).name) or {"Задача": Path(workspace).name})


def epic_of(workspace, given=None):
    """Эпик части: из списка задач. Часть берётся только после согласия человека с порядком."""
    workspace = Path(workspace)
    project = project_root(workspace)
    row = find_row(project, workspace.name)
    name = row["Эпик"] if row and row["Эпик"] != "—" else None
    if given and given != name:
        raise ValueError(f"в эпике «{given}» нет части «{workspace.name}». Части — в tasks/index.md; новую добавь командой epic --part")
    if name:
        epic_workspace = project / "tasks" / name
        part = next((row for row in read_table(epic_workspace / "task.md", PARTS) or [] if row[1].split(":")[0] == workspace.name), None)
        if not part or not DATED.search(part[3]):
            raise ValueError("человек ещё не согласился с этой частью. Покажи части, дождись ответа и запиши его:\n" + call("epic", epic_workspace, "--agreed '<кто согласился, ГГГГ-ММ-ДД>'"))
        earlier = held_by(epic_workspace, workspace.name)
        if earlier and row["Статус"] in IDLE:
            raise ValueError(
                f"«{row_title(row)}» идёт после «{row_title(earlier)}», а ту человек ещё не принял: сейчас «{earlier['Статус']}». Сначала закончи её: "
                "изменится она — переделывать придётся обе. " + free_parts(epic_workspace)
            )
    return name


def free_parts(epic_workspace):
    """Что из очереди можно взять сейчас."""
    free = [row_title(part) for part in parts(epic_workspace) if part["Статус"] == "в очереди" and not held_by(epic_workspace, row_name(part))]
    return f"Можно взять: {', '.join(free)}" if free else "Других частей, которые можно взять сейчас, нет. Скажи об этом человеку"


def leans_on(epic_workspace, name):
    """Строка части, после которой идёт эта; None — часть ни на что не опирается."""
    after = next((row[2] for row in read_table(Path(epic_workspace) / "task.md", PARTS) or [] if row[1].split(":")[0] == name), "—")
    return find_row(project_root(epic_workspace), after) if after != "—" else None


def held_by(epic_workspace, name):
    """Часть, из-за которой эту брать рано: человек её ещё не принял. Отменённая не держит."""
    earlier = leans_on(epic_workspace, name)
    return earlier if earlier and earlier["Статус"] not in {*ACCEPTED, CANCELED} else None


def canceled_base(workspace):
    """Предупреждение: часть, на которую опиралась эта, отменили."""
    workspace = Path(workspace)
    row = find_row(project_root(workspace), workspace.name)
    if not row or row["Эпик"] == "—":
        return ""
    earlier = leans_on(workspace.parent / row["Эпик"], workspace.name)
    if not earlier or earlier["Статус"] != CANCELED:
        return ""
    return f"Внимание: эта часть опиралась на «{row_title(earlier)}», а ту отменили. Спроси человека, нужна ли она теперь"


# --- переходы


def on_stage(workspace, stage, who="человек"):
    """Статус и уровни меняет команда, а не память агента. Возвращает то, что надо сказать человеку."""
    workspace = Path(workspace)
    if workspace.name == "init":
        return []
    if stage == "ask":
        if small(workspace):
            set_status(workspace, "анализ", "агент", "сказать человеку «Готово, когда» и пройти проверку перед кодом")
        else:
            set_status(workspace, "ждёт ответа", who, "ответить на вопросы")
    elif stage == "after-a":
        for name in (CODE, TESTS):
            set_level(workspace, name, OPEN)
        set_status(workspace, "разработка", "агент", "тесты, потом код")
    elif stage == "after-e":
        set_level(workspace, CODE, OPEN)
        set_level(workspace, TESTS, CLOSED, "проверки прошли на текущем коммите", "runs/after-e.json")
        set_status(workspace, "разработка", "ревью", "независимая проверка в отдельной сессии")
    elif stage == "J":
        set_level(workspace, CODE, CLOSED, "независимое ревью записано", "review.md")
        set_status(workspace, "разработка", "агент", "собрать итог")
    elif stage == "package":
        set_status(workspace, "у разработчика", "человек", "проверить итог и решить, что дальше")
        return update_map(workspace) + epic_progress(workspace)
    return []


def update_map(workspace):
    """Закрытый уровень меняет карту проекта. «Есть» команда не ставит: одна задача не закрывает весь раздел."""
    path = project_root(workspace) / "AGENTS.md"
    rows = read_table(Path(workspace) / "task.md", LEVELS) or []
    found = project_sections(workspace)
    changes, notes = [], []
    for name, state, text, _ in rows:
        number = SECTIONS.index(name) + 1 if name in SECTIONS else 0
        columns = found.get(number)
        if state != CLOSED or "открытый вопрос" in text.lower():
            continue
        if not columns or columns[0] != f"{number}. {name}" or section_mark(columns)[0] is None:
            notes.append(f"Карта проекта: у раздела «{name}» нет пометки, поставь её сам")
        elif section_mark(columns)[0] == "открытый вопрос":
            lines = path.read_text(encoding="utf-8").splitlines()
            position = next(index for index, line in enumerate(lines) if re.match(rf"^\|\s*{number}\.\s", line))
            lines[position] = "| " + " | ".join(columns[:-1] + [f"частично, {one_line(text)}"]) + " |"
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            changes.append(f"- {name}: был «открытый вопрос», стало «частично, {one_line(text)}»")
        elif section_mark(columns)[0] == "не нужно":
            notes.append(f"Карта проекта: «{name}» стоит «не нужно», а задача его задела. Спроси человека, какую пометку поставить")
    return (["На карте проекта изменилось:"] + changes if changes else []) + notes


def canceled(every):
    number = sum(part["Статус"] == CANCELED for part in every)
    return f", отменено {number}" if number else ""


def counted(every):
    """Сколько частей принято; отданные человеку названы отдельно: он ещё может их вернуть."""
    accepted = sum(part["Статус"] in ACCEPTED for part in every)
    looking = sum(part["Статус"] in READY for part in every) - accepted
    needed = sum(part["Статус"] != CANCELED for part in every)
    return f"принято {accepted} из {needed}" + (f", у вас на проверке {looking}" if looking else "") + canceled(every)


def epic_progress(workspace):
    row = find_row(project_root(workspace), Path(workspace).name)
    if not row or row["Эпик"] == "—":
        return []
    name = row["Эпик"]
    epic_workspace = Path(workspace).parent / name
    every = parts(epic_workspace)
    waiting = [part for part in every if part["Статус"] not in {*READY, LATER_PART, CANCELED}]
    looking = [part for part in every if part["Статус"] in READY and part["Статус"] not in ACCEPTED]
    free = [part for part in waiting if not held_by(epic_workspace, row_name(part))]
    action = "выбрать следующую часть" if free else "принять части" if looking else "решить про ждущие части" if waiting else "проверить все части вместе"
    set_row(project_root(workspace), name, status="ждёт ответа", who="человек", action=action)
    line = f"Эпик «{epic_title(epic_workspace)}»: {counted(every)}. "
    if free:
        return [line + f"Покажи список и спроси про следующую часть: «{row_title(free[0])}»"]
    if looking:
        held = f"Следующие части опираются на то, что у него на проверке: {', '.join(row_title(part) for part in waiting)}. " if waiting else ""
        return [line + f"{held}Эпик открыт, пока человек не примет все части. Ждут его: {', '.join(row_title(part) for part in looking)}. Принял и слил — отметь:\n"
                + call("status", epic_workspace.parent / row_name(looking[0]), "слита --who '<кто>' --next '<что дальше>'")]
    if waiting:
        return [line + f"Ждут отложенную часть: {', '.join(row_title(part) for part in waiting)}. Спроси человека, что с ними делать"]
    return [line + "Пройди весь путь целиком и отметь:\n" + call("mark", epic_workspace, f"'{TOGETHER}' --result '<что прошёл>' --where '<команда, протокол или кто принял>'")]


# --- что показать


def tick(state):
    return {DONE: "☑", CLOSED: "☑", NOT_NEEDED: "—", UNTOUCHED: "—"}.get(state, "☐")


def progress(workspace):
    path = Path(workspace) / "task.md"
    dive = read_table(path, DIVE) or []
    level_rows = [row for row in read_table(path, LEVELS) or [] if row[1] != UNTOUCHED]
    closed = sum(row[1] == CLOSED for row in level_rows)
    return dive, level_rows, closed


def describe(project, row, number):
    workspace = Path(project) / "tasks" / row_name(row)
    line = f"{number} {row_title(row)} — {row['Статус']}"
    if row["Статус"] in WAITING:
        line += f": {row['Кого ждём']}, {row['Следующее действие']}"
    elif row["Статус"] in IDLE:
        line += f", {row['Следующее действие']}" if row["Следующее действие"] != "—" else ""
    dive, level_rows, closed = progress(workspace)
    if level_rows:
        line += f"; закрыто уровней: {closed} из {len(level_rows)}"
    lines = [line]
    if row["Статус"] not in READY and row["Статус"] not in IDLE:
        rows = level_rows or dive
        lines += [f"   {tick(item[1])} {item[0]}" + ("" if empty(item[2]) else f": {item[2]}") for item in rows]
    return lines


def epic_state(row, every):
    if row["Статус"] == CANCELED:
        return f"отменён, {row['Следующее действие']}"
    return "закрыт" if row["Статус"] == "закрыта" else counted(every)


def task_list(project):
    """То, что видит человек по просьбе «покажи задачи»."""
    project = Path(project)
    rows = read_index(project)[1]
    if not rows:
        return "Задач пока нет"
    epics = [row for row in rows if any(other["Эпик"] == row_name(row) for other in rows)]
    lines = []
    for row in epics:
        every = [part for part in rows if part["Эпик"] == row_name(row)]
        lines.append(f"Эпик: {row_title(row)} — {epic_state(row, every)}")
        for number, part in enumerate(every, 1):
            earlier = {f"после {row_name(other)}": f"после части {position}" for position, other in enumerate(every, 1)}
            shown = {**part, "Следующее действие": earlier.get(part["Следующее действие"], part["Следующее действие"])}
            lines += describe(project, shown, f"{number}.")
        lines.append("")
    single = [row for row in rows if row not in epics and row["Эпик"] == "—"]
    if single:
        lines.append("Отдельные задачи:" if epics else "Задачи:")
        for row in single:
            lines += describe(project, row, "-")
    return "\n".join(lines).strip() + "\n\nПокажи человеку все строки, не сокращай"


def in_work(project):
    rows = [row for row in read_index(project)[1] if row["Статус"] not in {*IDLE, "закрыта"}]
    if not rows:
        return "В работе ничего нет"
    return "В работе:\n" + "\n".join(f"- {row['Задача']} — {row['Статус']}; ждём: {row['Кого ждём']}; дальше: {row['Следующее действие']}" for row in rows)


# --- следующий шаг


def hint(workspace, name, for_epic=False):
    if name == LOOK:
        return call("mark", workspace, f"'{LOOK}' --result '<что для задачи есть и чего нет>' --where '<файлы, документы, коммиты>'")
    if name == KIND:
        return (
            "одна задача:\n" + call("mark", workspace, f"'{KIND}' --result 'таск: <почему результат один>'")
            + f"\nэпик: сначала отметь «{RESEARCH}», чаще всего он не нужен, потом раздели:\n" + call("mark", workspace, f"'{RESEARCH}' --skip 'части видны из проекта'")
            + "\n" + call("epic", workspace, "--done '<что человек сможет сделать, когда готово всё>' --together '<какой путь пройти целиком и в какой части>' --part '<имя-папки>: <что получится>' --part '<имя-папки>: <что получится>; после <имя-папки>'")
        )
    if name == RUN:
        return call("mark", workspace, f"'{RUN}' --result '<что увидел>' --where '<команда и вывод>'") + "\nзапускать нечего:\n" + call("mark", workspace, f"'{RUN}' --skip '<почему>'")
    if name == JUDGE:
        return (
            "на каждое решение, важное для задачи; к «да» — место через запятую:\n"
            + call("judge", workspace, "--solution '<решение простыми словами>' --where '<файл>' --elsewhere '<да, где / нет>' --access '<да, где / нет>' --refusal '<да, где / нет>' --tests '<да, где / нет>' --why '<да, где / нет>' [--proof '<чем доказана поломка или где написано «временно»>']")
            + "\nпохожего нет:\n" + call("judge", workspace, "--none '<где искал>'")
        )
    if name == RESEARCH:
        if for_epic:
            return "части видны из проекта:\n" + call("mark", workspace, f"'{RESEARCH}' --skip 'части видны из проекта'") + "\nбез источника части не понять:\n" + call("mark", workspace, f"'{RESEARCH}' --result '<какие части нужны>' --where '<ссылка>'")
        return call("mark", workspace, f"'{RESEARCH}' --result '<варианты и вывод>' --where '<ссылка на первоисточник>'") + "\nмелкий баг либо есть хороший образец, и дело не касается денег, доступа и личных данных:\n" + call("mark", workspace, f"'{RESEARCH}' --skip '<почему>'")
    return ""


def next_mark(workspace):
    """Первая незакрытая отметка и готовая команда для неё; пусто, если разбор закончен."""
    path = card(workspace)
    if is_epic(workspace):
        if (find_row(project_root(workspace), Path(workspace).name) or {}).get("Статус") == "закрыта":
            return "Эпик закрыт. Скажи об этом человеку"
        if (find_row(project_root(workspace), Path(workspace).name) or {}).get("Статус") == CANCELED:
            return "Эпик отменён. Скажи об этом человеку и спроси, что делать с уже написанным кодом. Сам его не удаляй"
        waiting = [row[1].split(":", 1)[-1].strip() for row in read_table(path, PARTS) or [] if not DATED.search(row[3])]
        if waiting:
            return (
                f"Дальше обязательно: покажи человеку части и порядок (текст — pipelines/change.md, А3) и дождись согласия. Ждут согласия: {', '.join(waiting)}. Согласился — запиши:\n"
                + call("epic", workspace, "--agreed '<кто согласился, ГГГГ-ММ-ДД>'")
            )
        queued = next((row for row in parts(workspace) if row["Статус"] == "в очереди" and not held_by(workspace, row_name(row))), None)
        if queued:
            return "Дальше: возьми часть:\n" + call("start", Path(workspace).parent / row_name(queued), f"--epic {Path(workspace).name}")
        return "Дальше: покажи список командой tasks"
    for row in read_table(path, DIVE) or []:
        if row[1] == TODO:
            return f"Дальше обязательно: «{row[0]}». Как — pipelines/change.md, раздел А. Отметь:\n{hint(workspace, row[0])}"
    rows = read_table(path, LEVELS)
    if rows is None:
        return "Дальше обязательно: ответь на восемь вопросов из skills/scale/SKILL.md в impact.json и подставь уровни:\n" + call("levels", workspace)
    waiting = [row for row in rows if row[1] == DECIDE or (row[1] == OPEN and empty(row[2])) or unread(workspace, row)]
    if waiting:
        name = waiting[0][0]
        if unread(workspace, waiting[0]):
            return f"Дальше обязательно: уровень «{name}», {unread(workspace, waiting[0])}.\n{layer_step(workspace, name)}\nзадача его не задевает:\n" + call("mark", workspace, f"'{name}' --skip '<почему>'")
        text = f"Дальше обязательно: уровень «{name}». Что на нём нужно сделать:\n" + call("mark", workspace, f"'{name}' --need '<что нужно>'")
        return text + "\nзадача его не задевает:\n" + call("mark", workspace, f"'{name}' --skip '<почему>'")
    from events import next_event

    return next_event(workspace)
