"""Сквозная трассировка: из чего взяты сценарий, требование, решение, код и тест. Пишется связь вверх, вниз её выводит команда."""
import re
import shlex
import subprocess
from pathlib import Path

from adr import written
from checks_core import RUNBOOK, SECTIONS, conflict_cards, conflict_texts, load_json, project_root
from tracking import find_row, one_line, row_title

TRACE = "trace.md"
TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / TRACE
COLUMNS = ("Что", "Коротко", "Откуда", "Где", "Задача")
# Вид записи → место в цепочке, раздел карты, документ. Родитель всегда стоит выше.
KINDS = {
    "Ц": (1, 1, "vision.md"), "М": (2, 1, "vision.md"), "С": (3, 2, "product.md"), "Э": (4, 3, "design.md"), "ФТ": (5, 4, "spec.md"), "Н": (6, 4, "spec.md"),
    "ADR": (7, 5, "adr/"), "код": (8, 6, ""), "тест": (9, 7, ""), "стенд": (10, 8, ""), "выкатка": (11, 9, RUNBOOK), "наблюдение": (12, 10, RUNBOOK), "сопровождение": (13, 11, RUNBOOK),
}
GOAL, METRIC, SCENARIO, SCREEN, NEED, QUALITY, DECISION, CODE, TEST = tuple(KINDS)[:9]
WATCH = "наблюдение"
NUMBERED = (GOAL, METRIC, SCENARIO, SCREEN, NEED, QUALITY)
# Что проверяет критерий задачи.
PROVABLE = (SCENARIO, SCREEN, NEED, QUALITY, DECISION)
# Латинские буквы, неотличимые от русских на глаз.
LOOKALIKE = str.maketrans("CMHcmh", "СМНсмн")
NUMBER = re.compile(r"(Ц|М|С|Э|ФТ|Н)-0*(\d+)", re.I)
ADR = re.compile(r"ADR[- ]?0*(\d+)", re.I)
NONE = re.compile(r"нет\b[\s:,.—–-]*(.*)", re.I | re.S)
BY_HAND, REPOSITORY = "руками", "репозиторий проекта"
TEAM = "Документ ведёт команда"  # заголовок templates/team-document.md
LINK = re.compile(r"https?://")
COPIED = "acceptance_tests/"  # сюда checks/test_runner.py кладёт тесты задачи на время прогона


# ---------- номера и таблица ----------

def identify(text):
    """«фт-01» → «ФТ-1», «ADR 1» → «ADR-0001», «Код  cancel» → «код cancel». Не номер — пустая строка."""
    text = one_line(text).strip("`«» ")
    if match := ADR.fullmatch(text):
        return f"{DECISION}-{int(match.group(1)):04d}"
    if match := NUMBER.fullmatch(text.translate(LOOKALIKE)):
        return f"{match.group(1).upper()}-{int(match.group(2))}"
    word, _, rest = text.partition(" ")
    return f"{word.lower()} {rest.strip()}" if word.lower() in KINDS and rest.strip() else ""


def kind(name):
    return name.split("-")[0] if name.split("-")[0] in KINDS else name.split(" ")[0]


def rank(name):
    return KINDS[kind(name)][0]


def order(name):
    digits = re.search(r"\d+$", name) if kind(name) in (*NUMBERED, DECISION) else None
    return rank(name), int(digits.group()) if digits else 0, name


def reason(cell):
    """«нет: цель не названа» → «цель не названа»; у связи с номером — пусто."""
    match = NONE.fullmatch(one_line(cell))
    return match.group(1).strip() if match else ""


def parents(cell):
    return [] if NONE.fullmatch(one_line(cell)) else [found for part in re.split(r"[,;]", one_line(cell)) if (found := identify(part))]


def read(project):
    """Номер → строка таблицы."""
    path = Path(project) / TRACE
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines() if path.is_file() else []:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) == len(COLUMNS) and (name := identify(cells[0])):
            rows[name] = dict(zip(COLUMNS, [name, *cells[1:]]))
    return rows


def write(project, rows):
    path = Path(project) / TRACE
    text = path.read_text(encoding="utf-8") if path.is_file() else TEMPLATE.read_text(encoding="utf-8").replace("<проект>", Path(project).name, 1)
    lines = [f"| {' | '.join(one_line(row[column]) or '—' for column in COLUMNS)} |" for _, row in sorted(rows.items(), key=lambda item: order(item[0]))]
    table = "\n".join([f"| {' | '.join(COLUMNS)} |", "|" + "---|" * len(COLUMNS), *lines]) + "\n"
    found = re.search(rf"(?m)^\| {COLUMNS[0]} \|.*\n(?:\|.*(?:\n|\Z))*", text)
    path.write_text(text[:found.start()] + table + text[found.end():] if found else text.rstrip() + "\n\n" + table, encoding="utf-8")


def call(path, tail=""):
    return f"python3 checks/run.py trace {shlex.quote(str(path))}{' ' + tail if tail else ''}"


# ---------- запись ----------

def document_text(project, where):
    """Наш файл из колонки «Где» и его текст; ссылка, чужой путь или документ команды — (имя, None)."""
    match = None if LINK.search(where) else re.match(r"`?((?:[\w.-]+/)*[\w.-]+\.md)\b", where)
    if not match:
        return "", None
    path = Path(project) / match.group(1)
    if not path.is_file():
        raise ValueError(f"файла {match.group(1)} в записях проекта нет: сначала запиши в него содержание. Документ ведёт команда — укажи в --where ссылку на него")
    text = path.read_text(encoding="utf-8")
    return match.group(1), None if TEAM in text else text


def mentioned(text, name):
    """Стоит ли номер в тексте: «ФТ-1» — это не «ФТ-11» и не «НФТ-1»."""
    if kind(name) == DECISION:
        return bool(re.search(rf"ADR[- ]?0*{int(name.split('-')[1])}(?!\d)", text, re.I))
    letter, digits = name.split("-")
    return bool(re.search(rf"(?<![\w-]){letter}-0*{digits}(?!\d)", text.translate(LOOKALIKE)))


def take_parents(rows, name, value, workspace):
    """Проверенная колонка «Откуда»: номера выше по цепочке или честное «нет: почему»."""
    value = one_line(value)
    if NONE.fullmatch(value):
        why = reason(value)
        if len(re.sub(r"[\W\d]", "", why)) < 3 and not re.search(r"К-\d+", why):
            raise ValueError("у «нет» нужно сказать, почему: --from 'нет: <почему>' или --from 'нет: К-N'")
        cards = {match.group() for text in conflict_texts(workspace) for heading, _ in conflict_cards(text) if (match := re.match(r"К-\d+", heading))}
        lost = [card for card in re.findall(r"К-\d+", why) if card not in cards]
        if lost:
            raise ValueError(f"карточки {', '.join(lost)} нет в conflicts.md: сначала заведи её")
        return f"нет: {why}"
    parts = [part.strip() for part in re.split(r"[,;]", value) if part.strip()]
    unknown = [part for part in parts if not identify(part)]
    if not parts or unknown:
        raise ValueError(f"не понимаю, откуда взято: «{value}». Нужны номера выше по цепочке, например --from 'С-1', или --from 'нет: <почему>'")
    found = list(dict.fromkeys(identify(part) for part in parts))
    for parent in found:
        if parent not in rows:
            raise ValueError(f"{parent} в трассировке нет: сначала добавь его.\n{call(workspace, example(parent))}")
        if rank(parent) >= rank(name):
            raise ValueError(f"{parent} не может стоять над «{name}»: связь идёт вверх. Порядок: {', '.join(KINDS)}")
    return ", ".join(found)


def example(name):
    """Готовый хвост команды для номера, которого ещё нет."""
    where = KINDS[kind(name)][2] or "<место>"
    upper = "" if kind(name) == GOAL else " --from '<номер выше или нет: почему>'"
    return f"--add '{name}' --what '<коротко>'{upper} --where '{where}'"


def take_where(project, name, where):
    """Место содержания. В нашем документе такой номер должен стоять на самом деле."""
    if kind(name) == DECISION and (not where or where.strip("`/ ").startswith("adr")):
        path = written(project).get(int(name.split("-")[1]))
        if not path:
            raise ValueError(f"{name} в папке adr/ нет: сначала напиши его по templates/adr.md. ADR ведёт команда — укажи в --where ссылку")
        return f"adr/{path.name}"
    where = one_line(where) or KINDS[kind(name)][2]
    if not where:
        raise ValueError(f"укажи, где это лежит: --where '<файл или ссылка>' у «{name}»")
    document, text = document_text(project, where)
    if text is not None and kind(name) in (*NUMBERED, DECISION) and not mentioned(text, name):
        raise ValueError(f"в {document} нет номера {name}: поставь его там рядом с содержанием, потом добавь связь")
    return where


def add(path, name, what=None, source=None, where=None):
    """Добавляет строку или правит названные колонки у существующей."""
    path = Path(path)
    project, found = project_root(path), identify(name)
    if not found:
        raise ValueError(f"не понимаю номер «{one_line(name)}». Нужен один из: Ц-1, М-1, С-1, Э-1, ФТ-1, Н-1, ADR-0001, «код <задача>», «тест <файл::имя>», «стенд …», «выкатка …», «наблюдение …», «сопровождение …»")
    rows = read(project)
    old = rows.get(found, {})
    if not one_line(what) and not old:
        raise ValueError(f"скажи коротко, что это: {call(path, example(found))}")
    if source is None and not old and kind(found) != GOAL:
        raise ValueError(f"скажи, откуда это взято: {call(path, example(found))}")
    rows[found] = {
        "Что": found,
        "Коротко": one_line(what) or old["Коротко"],
        "Откуда": take_parents(rows, found, source, path) if source is not None and kind(found) != GOAL else old.get("Откуда", "—"),
        "Где": take_where(project, found, where if where is not None else old.get("Где", "")),
        "Задача": path.name if path.parent.name == "tasks" else old.get("Задача", "—"),
    }
    write(project, rows)
    return rows[found]


# ---------- задача ----------

def criteria(workspace):
    found = load_json(Path(workspace) / "requirements.json", []) or []
    return [item for item in found if isinstance(item, dict)]


def linked(item):
    """Что проверяет критерий: номера из поля trace."""
    return parents(str(item.get("trace") or "нет"))


def tests(item):
    """Тесты критерия: строка, строка через «;» или список."""
    value = item.get("test") or []
    return [part.strip() for text in ([value] if isinstance(value, str) else value) for part in str(text).split(";") if part.strip()]


def by_hand(test):
    return test.lower().startswith(BY_HAND)


def find_test(workspace, repo, test):
    """Файл с этим тестом: в репозитории проекта или в папке задачи. Нет — None."""
    place, _, name = test.partition("::")
    wanted = name.split("::")[-1].split("[")[0].strip()
    place = place.removeprefix(COPIED)
    for root in (repo, workspace, Path(workspace) / "tests"):
        path = Path(root) / place if root else None
        if path and wanted and path.is_file() and wanted in path.read_text(encoding="utf-8", errors="replace"):
            return path
    return None


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, encoding="utf-8", errors="replace", check=True).stdout


def sync(workspace, repo=None, base=None):
    """Строки «код» и «тест» собирает из критериев и коммита задачи: руками их пишут с пропусками."""
    workspace, project = Path(workspace), project_root(workspace)
    rows, covered, proofs = read(project), [], {}
    for item in criteria(workspace):
        known = [name for name in linked(item) if name in rows]
        covered += known
        for test in tests(item) if known else []:
            what = one_line(item.get("criterion") or item.get("result"))
            place = f"tasks/{workspace.name}" if by_hand(test) else None
            if not place:
                path = find_test(workspace, repo, test)
                if not path:
                    continue
                place = REPOSITORY if repo and path.is_relative_to(Path(repo)) else f"tasks/{workspace.name}"
            name = identify(f"{TEST} {test if not by_hand(test) else f'{BY_HAND}, {workspace.name}:{test[len(BY_HAND):].lstrip(": ")}'}")
            proof = proofs.setdefault(name, {"what": what, "from": [], "where": place})
            proof["from"] += known
    if not covered:
        return
    for name, proof in proofs.items():
        above = [*parents(rows[name]["Откуда"]), *proof["from"]] if name in rows else proof["from"]
        rows[name] = dict(zip(COLUMNS, (name, proof["what"], ", ".join(dict.fromkeys(above)), proof["where"], workspace.name)))
    # Тест этой задачи переименовали или убрали — строка о нём больше не правда.
    for name in [name for name, row in rows.items() if kind(name) == TEST and row["Задача"] == workspace.name and name not in proofs]:
        if by_hand(name[len(TEST) + 1:]) or not find_test(workspace, repo, name[len(TEST) + 1:]):
            del rows[name]
    if repo and base and (files := git(repo, "diff", "--name-only", f"{base}...HEAD").split("\n")[:-1]):
        name = f"{CODE} {workspace.name}"
        listed = find_row(project, workspace.name)
        decided = [other for other, row in rows.items() if kind(other) == DECISION and row["Задача"] == workspace.name]
        sha = git(repo, "rev-parse", "--short=8", "HEAD").strip()
        rows[name] = dict(zip(COLUMNS, (name, row_title(listed) if listed else workspace.name, ", ".join(dict.fromkeys(sorted([*covered, *decided], key=order))), f"{sha}; {', '.join(files)}", workspace.name)))
    write(project, rows)


def broken(rows, name, seen=()):
    """Номера, на которых цепочка вверх обрывается без объяснения."""
    if name not in rows:
        return [name]
    if kind(name) == GOAL or name in seen or reason(rows[name]["Откуда"]):
        return []
    above = parents(rows[name]["Откуда"])
    return [lost for parent in above for lost in broken(rows, parent, (*seen, name))] if above else [name]


def check_trace(workspace, repo=None):
    """Только то, чего касается задача. Верна ли связь, проверка не видит: лишь то, что она названа и ведёт к цели."""
    workspace = Path(workspace)
    rows, errors = read(project_root(workspace)), []
    documentation = (load_json(workspace / "evidence.json", {}) or {}).get("change_type") == "documentation"
    for item in criteria(workspace):
        label, value = item.get("id", "<без ID>"), one_line(item.get("trace"))
        named = linked(item) if value else []
        if not named:
            if len(re.sub(r"[\W\d]", "", reason(value))) < 3:
                errors.append(f"{label}: не сказано, какое требование он проверяет. В requirements.json добавь \"trace\": \"ФТ-N\", номер из spec.md. Требования нет, потому что это отказ, вне объёма или мелкий баг, — \"trace\": \"нет: <почему>\"")
            continue
        wrong = [name for name in named if kind(name) not in PROVABLE]
        if wrong:
            errors.append(f"{label}: критерий проверяет сценарий, экран, требование или решение, а не {', '.join(wrong)}")
        for lost in dict.fromkeys(lost for name in named if name not in wrong for lost in broken(rows, name)):
            errors.append(f"{label}: {lost} — {'не сказано, откуда взято' if lost in rows else 'нет в трассировке'}. Запиши:\n{call(workspace, example(lost))}")
        proofs = tests(item)
        if not proofs and not documentation:
            errors.append(f"{label}: не назван тест. В requirements.json добавь \"test\": \"<файл::имя>\"; проверяли руками — \"test\": \"{BY_HAND}: <что сделал и что увидел>\"")
        for test in proofs:
            if by_hand(test):
                if len(re.sub(r"[\W\d]", "", test[len(BY_HAND):])) < 10:
                    errors.append(f"{label}: проверяли руками — скажи, что сделал и что увидел")
            elif not find_test(workspace, repo, test):
                errors.append(f"{label}: теста «{test}» нет ни в репозитории, ни в папке задачи. Нужен вид <файл::имя>, путь от корня репозитория или папки задачи")
    return errors


# ---------- чтение цепочки ----------

def children(rows, name):
    return [other for other, row in rows.items() if name in parents(row["Откуда"])]


def walk(rows, start, step):
    """Все номера в одну сторону от начала, ближние первыми."""
    found, queue = [], list(start)
    while queue:
        name = queue.pop(0)
        for other in step(name):
            if other not in found and other not in start:
                found.append(other)
                queue.append(other)
    return found


def above(rows, *names):
    return walk(rows, names, lambda name: [parent for parent in parents(rows[name]["Откуда"]) if parent in rows] if name in rows else [])


def below(rows, *names):
    return walk(rows, names, lambda name: children(rows, name))


def unlisted(project, rows):
    """Номера, которые стоят в наших документах, а в трассировку не попали: документ → номера."""
    found = {}
    for document in ("vision.md", "product.md", "design.md", "spec.md"):
        path = Path(project) / document
        kinds = [name for name in NUMBERED if KINDS[name][2] == document]
        text = path.read_text(encoding="utf-8").translate(LOOKALIKE) if path.is_file() else ""
        numbers = {f"{letter}-{int(digits)}" for letter, digits in re.findall(rf"(?<![\w-])({'|'.join(kinds)})-(\d+)(?!\d)", text)}
        if left := sorted(numbers - set(rows), key=order):
            found[document] = left
    if left := sorted(f"{DECISION}-{number:04d}" for number in written(project) if f"{DECISION}-{number:04d}" not in rows):
        found["adr/"] = left
    return found


def gaps(project, rows=None):
    """Где цепочка рвётся: что не так → номера. Это не ошибка записи, а то, что обсуждает человек."""
    rows = read(project) if rows is None else rows
    of = lambda *kinds: [name for name in rows if kind(name) in kinds]
    has = lambda name, *kinds: any(kind(other) in kinds for other in below(rows, name))
    found = {
        "Цель, а метрики нет": [name for name in of(GOAL) if METRIC not in map(kind, children(rows, name))],
        "Метрику никто не смотрит": [name for name in of(METRIC) if not has(name, WATCH)],
        "Цель, а сценария нет": [name for name in of(GOAL) if not has(name, SCENARIO)],
        "Сценарий, а требования нет": [name for name in of(SCENARIO) if not has(name, NEED, QUALITY)],
        "Требование, а кода нет": [name for name in of(NEED, QUALITY) if not has(name, CODE)],
        "Требование, а теста нет": [name for name in of(NEED, QUALITY) if not has(name, TEST)],
        "Не сказано, зачем это нужно": [f"{name} ({why})" if (why := reason(rows[name]["Откуда"])) else name for name in rows if kind(name) != GOAL and not parents(rows[name]["Откуда"])],
        "Ссылка на то, чего нет": [f"{name} → {parent}" for name in rows for parent in parents(rows[name]["Откуда"]) if parent not in rows],
    }
    found |= {f"Есть в {document}, а связи нет": names for document, names in unlisted(project, rows).items()}
    return {title: names for title, names in found.items() if names}


def search(rows, query):
    """По номеру, а если это не номер — по имени теста, файлу, коммиту или словам."""
    exact = identify(query)
    if exact and exact in rows:
        return [exact]
    wanted = one_line(query).strip("`«» ").casefold()
    places = lambda *columns: [name for name, row in rows.items() if any(wanted in row[column].casefold() for column in columns)]
    return (places("Что", "Где") or places("Коротко")) if wanted and not (exact and kind(exact) in (*NUMBERED, DECISION)) else []


# ---------- вид ----------

def shown(name):
    """«тест tests/a.py::b» на экране — просто имя теста, «код cancel» — имя задачи."""
    word, _, rest = name.partition(" ")
    return rest if rest and word in KINDS else name


def lines(rows, names, links=True):
    """Записи по разделам. Справа — из чего взято; длинное переносится, а не обрезается."""
    from view import WIDTH, row

    body = []
    for number, section in enumerate(SECTIONS, 1):
        here = sorted((name for name in names if KINDS[kind(name)][1] == number), key=order)
        if not here:
            continue
        numbered = [name for name in here if " " not in name]
        places = ", ".join(dict.fromkeys(rows[name]["Где"] for name in numbered))
        gap = WIDTH - len(section) - len(places)
        body += ["", section.upper() + (" " * gap + places if gap > 1 and places else "")]
        body += row((places,), [WIDTH - 2]) if gap <= 1 else []
        for name in here:
            arrow = f"↑ {', '.join(map(shown, parents(rows[name]['Откуда']))) or 'нет'}" if links and kind(name) != GOAL else ""
            if name in numbered:
                body += row((name, rows[name]["Коротко"], arrow), [10, 48, 18])
                continue
            what, where, title = rows[name]["Коротко"], rows[name]["Где"], shown(name)
            if kind(name) == TEST and "::" in title:
                # Имя теста первым: путь к файлу длинный и у соседних тестов одинаковый.
                file, title = title.split("::", 1)
                where = file if where == REPOSITORY else f"{where}/{file}"
            body += row((title, arrow), [58, 18])
            body += row((f"{what}. {where}" if what != title else where,), [WIDTH - 6], 6)
    return body


def show(project):
    from view import WIDTH, row, screen, titled

    project = project_root(project)
    rows, holes = read(project), gaps(project)
    if not rows and not holes:
        return f"Связей ещё нет: ни цели, ни требования с номером не записано. Начни с задачи: номер в документе, потом\n{call(project, example('ФТ-1'))}"
    empty = [name for number, name in enumerate(SECTIONS, 1) if not any(KINDS[kind(found)][1] == number for found in rows)]
    body = [*lines(rows, rows)[1:]]
    if empty:
        body += ["", *row((f"Пока без связей: {', '.join(empty)}",), [WIDTH - 2])]
    total = sum(map(len, holes.values()))
    listed = [line for title, names in holes.items() for line in row((title, ", ".join(shown(name) for name in names)), [32, 44])]
    body += titled(f"РАЗРЫВЫ: {total}, где цепочка обрывается" if holes else "РАЗРЫВОВ НЕТ: каждая строка доходит от цели до теста", *listed)
    return screen(f"ТРАССИРОВКА: {project.name}", "↑ из чего взято", *body)


def show_of(project, query):
    """Два вопроса об одной строке: зачем она нужна и что заденет, если её поменять."""
    from view import WIDTH, row, screen, titled

    project = project_root(project)
    rows = read(project)
    found = search(rows, query)
    if not found:
        return f"Связей у «{one_line(query)}» нет. Это не значит, что правка ничего не заденет: проверь по коду. Вся цепочка:\n{call(project)}"
    up, down = above(rows, *found), below(rows, *found)
    ends = [f"{shown(name)}: выше связи нет, {why}" for name in [*found, *up] if (why := reason(rows[name]["Откуда"]))]
    text = lambda *notes: [line for note in notes for line in row((note,), [WIDTH - 2])]
    body = lines(rows, found)[1:]
    body += titled("ЗАЧЕМ ЭТО НУЖНО", *(lines(rows, up, links=False)[1:] if up else []), *([""] if up and ends else []), *text(*ends))
    if not up and not ends:
        body += ["", *text("Это верх цепочки." if all(kind(name) == GOAL for name in found) else "Не записано.")]
    body += titled("ЧТО ЗАДЕНЕТ, ЕСЛИ ПОМЕНЯТЬ", *(lines(rows, down)[1:] if down else text("Ниже ничего не записано. Это не значит, что правка ничего не заденет: проверь по коду.")))
    title = f"{shown(found[0])}" if len(found) == 1 else f"«{one_line(query)}»: найдено {len(found)}"
    return screen(f"СВЯЗИ: {title}", project.name, *body)
