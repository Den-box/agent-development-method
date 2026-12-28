"""Карта проекта: сначала сведения из записей, потом вид для терминала. Вид — обычный текст не шире 78 знаков."""
import re
import sys
import textwrap
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "nfr" / "scripts"))

from check_nfr import overview, state
from checks_core import (
    ABOUT, CONTRACT, CONTRACT_KINDS, NEEDLESS_DOC, OLD_SECTIONS, RISK, RUNBOOK, RUNBOOK_SECTIONS, SECTIONS, card_field, conflict_cards, contract_kind, document_rows, document_status, happens,
    is_open, load_json, project_root, project_sections, quality_run, section_mark, undo,
)
from onboarding import DEEP, WHOLE
from owners import CODE_SECTION, owners_file, repositories, who_reviews
from security import ANSWERS, CHECKLIST, PASSED, answers

WIDTH = 78
YES, PART, NO, NEEDLESS, UNKNOWN = "[x]", "[~]", "[ ]", "[-]", "[?]"
ICONS = {"есть": YES, "частично": PART, "открытый вопрос": NO, "не нужно": NEEDLESS, None: UNKNOWN}
# Что писать в «Сейчас», если у пометки нет пояснения через запятую.
NOW = {"есть": "есть", "частично": "описано не всё", "открытый вопрос": "не описано", "не нужно": "не нужно", None: "НЕ ЗАПОЛНЕНО"}
MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря")

# Раздел → его файлы: строка в карте документов, имя на карте, что в файле.
FILES = {
    1: (("business-analysis.md", "business-analysis.md", "зачем, кому, какая польза"), ("vision.md", "vision.md", "цели и границы")),
    2: (("product.md", "product.md", "роли и сценарии"),),
    3: (("design.md", "design.md", "экраны и состояния"),),
    4: (("spec.md", "spec.md", "правила, данные, нормы"), (CONTRACT, "контракт", "обмен с другими системами"), ("nfr.md", "nfr.md", "проверка качества")),
    5: (("architecture.md", "architecture.md", "части и связи"), ("ADR", "adr/", "почему решили так")),
    6: (("AGENTS.md", "AGENTS.md (записи)", "что вы ответили агенту"),),
    7: (("testing.md", "testing.md", "что проверяют тесты"),),
    8: (("environment.md", "environment.md", "рабочие команды, адреса"),),
    **dict(zip(RUNBOOK_SECTIONS, (((RUNBOOK, RUNBOOK, about),) for about in ("выкатка, откат, копии", "логи и оповещения", "обновления, чистка, сбои")))),
}
TEAM = "Документ ведёт команда"  # заголовок templates/team-document.md

# Шаг на карте → этапы, как работаем без него, какими словами вернуться.
STEPS = (
    ("Пароли", ("пароли",), "не искал", "проверь пароли"),
    ("Осмотр проекта", ("осмотр", "документы"), "проект не читал", "осмотри заново"),
    ("Команда", ("команда и процесс",), "обо всём спрашиваю вас", "вернёмся к команде"),
    ("Стенд и прод", ("где всё работает",), "стенд и прод не трогаю", "вернёмся к проду"),
    ("Права", ("права",), "только читаю код", "вернёмся к правам"),
    ("Где хранить записи", ("где хранить записи",), "только на этом компьютере", "сменим место записей"),
    ("Бизнес и продукт", ("бизнес и продукт",), "не описаны", "опишем бизнес и продукт"),
)
# Длиннее — не карта, а простыня: на карте сказано, что записано подробно, целиком это в отдельном виде.
SHORT, LONG = 75, "записано подробно"
DEEP_STEP, DEEP_WORDS = "Подробный разбор", "разбери весь проект"
# Этапы, как они назывались до переименования.
OLD_STAGES = {"чтение проекта": "осмотр"}

WEIGHTS = ("production", "критические данные")
GROUP_NAMES = {"Защищённость": "Защита от чужих", "Безопасность (физическая)": "Безопасность людей"}
# Каким скиллом закрывают вопрос → раздел карты: по нему вопрос попадает в подробный вид раздела.
SKILLS = {
    "business-analysis": (1,), "product-analysis": (2,), "interface-design": (3,), "system-analysis": (4,), "nfr": (4,), "technical-design": (5,),
    "review-and-accept": (6,), "testing": (7,), "acceptance": (8,), "release-and-observe": RUNBOOK_SECTIONS, "debugging": (11,),
}
IDS = r"(?:К|Н|В|Р|С)-?\d+"
SEVERAL = rf"{IDS}(?:\s*(?:[,;–—-]|и|…|\.\.\.)\s*{IDS})*"


# ---------- сведения ----------

def plain(text):
    """Слова для человека: без номеров карточек, требований и вопросов, без разметки."""
    text = re.sub(r"[`*]", "", text or "").strip()
    text = re.sub(rf"\s*\((?:см\.\s*)?{SEVERAL}\)", "", text)
    text = re.sub(r"(?<![\w-])К-\d+(?:\s*(?:[,;–—-]|и|…)\s*К-\d+)+(?!\w)", "открытые вопросы", text)
    text = re.sub(r"(?<![\w-])К-\d+(?!\w)", "открытый вопрос", text)
    text = re.sub(r"\s*(?<![\w-])[НВР]-\d+(?:\s*(?:[,;–—-]|и|…)\s*[НВР]-\d+)*(?!\w)", "", text)
    text = re.sub(r"\(\s*[,;]?\s*", "(", text)
    text = re.sub(r"\s*[,;]?\s*\)", ")", text).replace("()", "")
    text = re.sub(r"\b(\d{4})-(\d{2})-(\d{2})\b", r"\3.\2.\1", text)
    return re.sub(r"\s+([,.;:])(?=\s|$)", r"\1", re.sub(r"[ \t]+", " ", text)).strip(" ,;")


def day(value):
    """5 января; год — только если это не ближайшие месяцы."""
    text = f"{value.day} {MONTHS[value.month - 1]}"
    return text if abs((value - date.today()).days) < 300 else f"{text} {value.year}"


def dotted(iso):
    return ".".join(reversed(iso.split("-")))


def connected(project):
    if not load_json(project / "tasks" / "init" / "runs" / "init.json", {}).get("passed"):
        return "ещё не подключён"
    agents = project / "AGENTS.md"
    line = re.search(r"(?m)^- Коммит и дата инициализации:.*?(\d{4}-\d{2}-\d{2})", agents.read_text(encoding="utf-8") if agents.is_file() else "")
    dates = [item["date"] for item in load_json(project / "tasks" / "init" / "stages.json", []) if item.get("date")]
    when = line.group(1) if line else max(dates, default="")
    return f"подключён {dotted(when)}" if when else "подключён"


def file_state(project, rows, key, about):
    """Значок файла и что о нём сказать. Записан созданным, а файла нет — это не «есть»."""
    if key == "AGENTS.md":
        return YES, about
    name = {"Контракт": "contract.md", "ADR": "adr"}.get(key, key)
    path = project / name
    exists = any(path.glob("*.md")) if key == "ADR" else path.is_file()
    if key == "nfr.md":
        run = quality_run(project)
        return (NO, about) if run is None else (PART if run[0] else YES, "проверка не закончена" if run[0] else about)
    row = rows.get(key.lower(), ["", "", ""])
    place, status = row[1], document_status(row[2])[0]
    team = exists and key != "ADR" and TEAM in path.read_text(encoding="utf-8")
    if status == NEEDLESS_DOC and not exists:
        return None, about
    if status == "отключён":
        return NEEDLESS, "отказались вести"
    if status != "создан":
        return (PART if exists else NO), about
    if team or (exists and re.search(r"https?://", place)):
        return YES, "документ команды"
    if exists:
        return YES, about
    local = place.lower() in {"", "—", "-", "нет"} or re.search(rf"(?<![\w/.-]){re.escape(name)}(?![\w/])", place)
    return (NO, "записан, но файла нет") if local else (YES, "документ команды")


def sections(project):
    """Одиннадцать разделов: значок, что сейчас, файлы. Строка со старым названием вне списка — не этот раздел."""
    found, rows = project_sections(project), document_rows(project)
    result = []
    for number, name in enumerate(SECTIONS, 1):
        cells = found.get(number, [])
        known = cells and cells[0] == f"{number}. {name}"
        mark, reason = section_mark(cells) if known else (None, "")
        files = []
        for key, shown, about in FILES[number]:
            if key == CONTRACT and (kind := contract_kind(rows.get(key.lower(), ["", ""])[1])):
                shown, about = f"контракт: {kind}", CONTRACT_KINDS[kind]
            icon, text = file_state(project, rows, key, about)
            # Предмета нет — нет и строки: карта показывает файлы этого проекта, а не полный список методики.
            if icon and not (mark == "не нужно" and icon in {NO, NEEDLESS}):
                files.append((icon, shown, text))
        now = plain(reason) or NOW[mark]
        now = f"{mark}, {now}" if mark == "не нужно" and reason else now
        if number == CODE_SECTION:
            # Кто пишет и кто смотрит код — главное в этом разделе, поэтому стоит на карте всегда, когда названо.
            who = plain(who_reviews(project)) if known else ""
            now = "; ".join(filter(None, (who, plain(reason)))) if who else now
            files += [(YES, "CODEOWNERS", "кто проверяет код")] if any(owners_file(folder) for folder in repositories(project)) else []
        result.append({"number": number, "name": name, "mark": mark, "icon": ICONS[mark], "now": now, "files": files, "cells": cells if known else [], "rows": rows})
    return result


def stages(project):
    """Шаги подключения. None — подключали до того, как этапы стали записывать."""
    path = project / "tasks" / "init" / "stages.json"
    if not path.is_file():
        return None
    # В подключённом проекте «ещё не дошли» неправда: этапа тогда не было, живём без него.
    ahead = "" if load_json(project / "tasks" / "init" / "runs" / "init.json", {}).get("passed") else "ещё не дошли"
    items = {OLD_STAGES.get(item["name"], item["name"]): item for item in load_json(path, [])}
    result = []
    for title, names, without, back in STEPS:
        found = [items[name] for name in names if name in items]
        done = [plain(item.get("result", "")) for item in found if item["status"] == "пройден"]
        if done:
            result.append((YES, title, ". ".join(filter(None, (text.rstrip(".") for text in done))) or "сделано", back))
        else:
            result.append((NO, title, without if found else ahead or without, back))
    done = [name for name in DEEP if items.get(name, {}).get("status") == "пройден"]
    if len(done) == len(DEEP):
        result.append((YES, DEEP_STEP, "весь проект разобран", DEEP_WORDS))
    elif done:
        result.append((PART, DEEP_STEP, f"разобрано: {', '.join(done)}", DEEP_WORDS))
    else:
        result.append((NO, DEEP_STEP, ahead if ahead and WHOLE in items else "начну с первой задачи", DEEP_WORDS))
    return result


def questions(project):
    """Открытые вопросы проекта и его задач: сначала то, чего не вернуть, потом неоценённое, потом остальное."""
    paths = [project / "conflicts.md", *sorted((project / "tasks").glob("*/conflicts.md"))]
    result, seen = [], set()
    for path in paths:
        for heading, body in conflict_cards(path.read_text(encoding="utf-8")) if path.is_file() else []:
            if heading in seen or not is_open(body):
                continue
            seen.add(heading)
            number, title = heading.split(". ", 1)
            weight = card_field(body, "Критичность").lower()
            result.append({
                "id": number, "title": plain(title), "risk": plain(card_field(body, RISK)), "when": happens(body), "undo": undo(body), "text": heading + body,
                "step": plain(card_field(body, "Следующий шаг")), "owner": plain(card_field(body, "Владелец")), "until": card_field(body, "Срок"),
                "weight": WEIGHTS.index(weight) if weight in WEIGHTS else len(WEIGHTS), "close": card_field(body, "Чем закрыть"),
            })
    dated = lambda item: item["when"] if isinstance(item["when"], date) else date.max
    return sorted(result, key=lambda item: ({False: 0, None: 1, True: 2}[item["undo"]], dated(item), item["weight"]))


def quality(project):
    """Числа по группам, худшие сверху; None — проверки не было."""
    journal = project / "nfr.md"
    if not journal.is_file():
        return None
    found = overview(journal)
    found["groups"] = sorted(found["groups"], key=lambda group: (-group["broken"], -group["unknown"], -group["held"]))
    for group in found["groups"]:
        group["name"] = GROUP_NAMES.get(group["name"], group["name"])
    found["problems"] = len(quality_run(project)[0])
    return found


def security(project):
    """Уровень и библиотеки — из AGENTS.md проекта, ответы на десять вопросов — из security.md."""
    agents, report = project / "AGENTS.md", project / "security.md"
    text = agents.read_text(encoding="utf-8") if agents.is_file() else ""

    def line(name):
        match = re.search(rf"(?m)^- {name}:[ \t]*(.*)$", text)
        return "" if not match or re.fullmatch(r"<.*>", match.group(1).strip()) else match.group(1).strip()

    level = re.match(r"\D{0,20}([123])\b", line("Уровень защиты"))
    reason = [part.strip() for part in line("Уровень защиты").split(";")[1:]]
    found = answers(report.read_text(encoding="utf-8")) if report.is_file() else None
    worst = re.search(r"(?m)^Опаснее всего:[ \t]*(.+)$", report.read_text(encoding="utf-8")) if report.is_file() else None
    worst = plain(worst.group(1)) if worst and "<" not in worst.group(1) else ""
    rows = [(name, *(found.get(name, ("", "")))) for name in CHECKLIST] if found is not None else None
    if rows and not worst:
        worst = next((f"{name}: {plain(place)}" for name, answer, place in rows if answer == "замечание"), "")
    return {"level": level.group(1) if level else "", "reason": plain(reason[0]) if reason else "", "libraries": plain(line("Библиотеки")), "rows": rows, "worst": worst}


# ---------- вид ----------

def wrap(text, width):
    lead = " " * (len(text) - len(text.lstrip()))
    return textwrap.wrap(text.lstrip(), width, initial_indent=lead, subsequent_indent=lead, break_on_hyphens=False) or [""]


def row(cells, widths, indent=2):
    """Строка таблицы: длинное переносится внутри своей колонки и никогда не обрезается."""
    columns = [wrap(cell, width if index == len(cells) - 1 else width - 2) for index, (cell, width) in enumerate(zip(cells, widths))]
    height = max(map(len, columns))
    return [(" " * indent + "".join((column[line] if line < len(column) else "").ljust(width) for column, width in zip(columns, widths))).rstrip() for line in range(height)]


def table(head, rows, widths):
    lines = [*row(head, widths), *row(["-" * (width - 2) for width in widths[:-1]] + ["-" * widths[-1]], widths)]
    return lines + [line for cells in rows for line in row(cells, widths)]


def titled(title, *body):
    return ["", "-" * WIDTH, *wrap(title, WIDTH), *(["", *body] if body else [])]


def screen(title, right, *body):
    """Экран целиком: шапка, тело, подвал. Справа — короткая пометка."""
    gap = WIDTH - len(title) - len(right)
    head = [title + " " * gap + right] if gap > 1 else [*wrap(title, WIDTH), *([right] if right else [])]
    return "\n".join(["=" * WIDTH, *[line.rstrip() for line in head], "=" * WIDTH, *body, "=" * WIDTH])


def plural(number, one, few, many):
    tail = number % 100 if 10 < number % 100 < 20 else number % 10
    return f"{number} {one if tail == 1 else few if 1 < tail < 5 else many}"


def where_files(project):
    return f"projects/{project.name}" if project.parent.name == "projects" else str(project)


def show_sections(project):
    found, rows, widths = sections(project), [], [5, 17, 29, 25]
    for item in found:
        rows += [("", "", "", "")] if rows else []
        rows.append((item["icon"], item["name"].upper(), ABOUT[item["number"] - 1], item["now"]))
        rows += [("", "", f"  {icon} {name}", text) for icon, name, text in item["files"]]
    lines = table(("", "Раздел", "О чём / файл", "Сейчас / что в файле"), rows, widths)
    legend = "  [x] есть   [~] частично   [ ] нет   [-] не нужно"
    if any(item["mark"] is None for item in found):
        legend += "   [?] не заполнено"
    return ["", "РАЗДЕЛЫ И ИХ ФАЙЛЫ: путь продукта от идеи до поддержки", "", *lines, "", legend, f"  Файлы лежат в {where_files(project)}"]


def show_stages(project):
    found = stages(project)
    title = "ПОДКЛЮЧЕНИЕ: что уже сделали, а что вы пропустили"
    if found is None:
        return titled(title, "  Проект подключали раньше, по шагам не записано.")
    legend = "  [x] пройден   [ ] пропущен" + ("   [~] частично" if any(icon == PART for icon, *_ in found) else "")
    short = [(icon, name, LONG if len(what) > SHORT else what, back) for icon, name, what, back in found]
    note = [f"  Где «{LONG}», скажите «покажи подключение»"] if any(what == LONG for _, _, what, _ in short) else []
    return titled(title, *table(("", "Шаг", "Что вышло", "Чтобы вернуться, скажите"), short, [5, 20, 27, 24]), "", legend, *note)


def moment(item):
    if not isinstance(item["when"], date):
        return item["when"] or "не записано"
    return day(item["when"])


def show_lost(project):
    found = questions(project)
    lost = [item for item in found if item["undo"] is False]
    unrated = [item for item in found if item["undo"] is None]
    rest = len(found) - len(lost) - len(unrated)
    title = "НЕ ВЕРНУТЬ, ЕСЛИ СЛУЧИТСЯ: "
    # Проект не читали — «не нашёл» прозвучало бы как «опасного нет».
    read = next((icon != NO for icon, name, *_ in stages(project) or [] if name == STEPS[1][0]), True)
    if not found:
        return titled(title + ("открытых вопросов нет" if read else "не знаю, проект не читал"))
    body = [line for item in lost for line in row((moment(item), ("срок уже прошёл: " if isinstance(item["when"], date) and item["when"] < date.today() else "") + (item["risk"] or item["title"])), [14, 62])]
    notes = []
    if unrated:
        notes.append(f"У {plural(len(unrated), 'вопроса', 'вопросов', 'вопросов')} не записано, можно ли это вернуть: скажите «оцени открытые вопросы»")
    if rest:
        some = f"Остальные {rest}" if rest > 1 else "Ещё один"
        every = f"Все {rest}" if rest > 1 else f"{'Его' if read else 'Записанное'}"
        notes.append(f"{some if lost or unrated else every} можно починить потом: скажите «открытые вопросы»")
    elif lost and not unrated:
        notes.append("Подробно: скажите «открытые вопросы»")
    total = plural(len(found), "открытого вопроса", "открытых вопросов", "открытых вопросов")
    title += f"{len(lost)} из {total}" if lost else f"не оценено, открытых вопросов {len(found)}" if unrated else f"{'такого не нашёл' if read else 'не знаю, проект не читал'}, открытых вопросов {len(found)}"
    return titled(title, *body, *([""] if body and notes else []), *[line for note in notes for line in row((note,), [WIDTH - 2])])


def number(value):
    return str(value) if value else "-"


def show_quality(project):
    found = quality(project)
    if found is None:
        return titled("КАЧЕСТВО: что система выдерживает, ещё не проверяли", *row((f"В задачах проверяю только то, что меняем. Всю систему: скажите «{DEEP_WORDS}»",), [WIDTH - 2]))
    line = lambda cells: ("  " + cells[0].ljust(22) + "".join(cell.rjust(width) for cell, width in zip(cells[1:], (10, 14, 14)))).rstrip()
    counted = [group for group in found["groups"] if group["needs"]]
    body = [line(("Группа", "Держится", "Не держится", "Не проверено")), line(("-" * 20, "-" * 8, "-" * 11, "-" * 12))]
    body += [line((group["name"], number(group["held"]), number(group["broken"]), number(group["unknown"]))) for group in counted]
    notes = []
    if found["asked"]:
        notes.append(f"Ждут вашего ответа: {plural(len(found['asked']), 'вопрос', 'вопроса', 'вопросов')}. Скажите «качество»")
    refused = [group["name"] for group in found["groups"] if group["refused"] == group["signs"]]
    if refused:
        notes.append(f"Не нужно: {', '.join(refused)}")
    if found["problems"]:
        notes.append("Проверка не закончена, числа ещё изменятся")
    title = f"КАЧЕСТВО: что система выдерживает, а что нет, {plural(len(found['needs']), 'требование', 'требования', 'требований')}"
    return titled(title, *(body if counted else ["  Требований пока нет"]), *([""] if notes else []), *[text for note in notes for text in row((note,), [WIDTH - 2])])


def tally(rows):
    count = lambda answer: sum(found == answer for _, found, _ in rows)
    remark, passed, needless, unchecked = count("замечание"), count(PASSED), count("неприменимо"), count("не проверено")
    left = len(rows) - remark - passed - needless - unchecked
    parts = [plural(remark, "замечание", "замечания", "замечаний") if remark else "", f"{passed} в порядке" if passed else "",
             f"{needless} не {'нужен' if needless == 1 else 'нужны'}" if needless else "", f"{unchecked} не проверено" if unchecked else "", f"{left} без ответа" if left else ""]
    return ", ".join(filter(None, parts))


def level_title(found):
    return "БЕЗОПАСНОСТЬ: " + (f"уровень {found['level']} из 3" + (f", {found['reason']}" if found["reason"] else "") if found["level"] else "уровень защиты не определён")


def show_security(project):
    found = security(project)
    pairs = [("Опаснее всего", found["worst"])] if found["worst"] else []
    pairs.append(("Библиотеки", found["libraries"] or "не записано, проверяли ли их на известные уязвимости"))
    if found["rows"] is None:
        checked = "Проект целиком не проверяли, в задачах проверяю то, что меняем. Весь проект: скажите «проверь безопасность»"
    else:
        checked = f"Проверено по {len(CHECKLIST)} вопросам: {tally(found['rows'])}"
    return titled(level_title(found), *row((checked,), [WIDTH - 2]), "", *[line for pair in pairs for line in row(pair, [15, 61])])


def phrases(project):
    """Слова человека и что он увидит. Чего ещё нет, так и названо."""
    opened, checked, safe = len(questions(project)), quality(project), security(project)["rows"]
    needs = len(checked["needs"]) if checked else 0
    return [
        ("покажи карту", "этот экран"),
        ("покажи раздел Тесты", "что есть, чего нет, кто отвечает; так с любым"),
        ("открытые вопросы", f"{'все ' if opened > 1 else ''}{opened}: чем грозит и что предлагаю" if opened else "сейчас их нет"),
        ("качество", f"{'все ' if needs > 1 else ''}{plural(needs, 'требование', 'требования', 'требований')} и что не держится" if checked else "ещё не проверяли"),
        ("безопасность", f"все {len(CHECKLIST)} проверок: что нашёл и где" if safe is not None else "уровень защиты; проект целиком не проверяли"),
        ("трассировка", "цепочка от цели до теста и где она рвётся"),
        ("задачи", "что в работе и кого ждём"),
    ]


def map_view(project):
    """Вся карта одним экраном и подсказка агенту."""
    agents, unrated = project / "AGENTS.md", [item["id"] for item in questions(project) if item["undo"] is None]
    hints = [f"Для тебя, человеку не показывай: вставь карту целиком в блоке кода, не сокращай и не пересказывай. Пометка устарела — сначала поправь её в {agents}, раздел «Карта проекта»."]
    if unrated:
        hints.append(f"Не оценены {', '.join(unrated)}: открой conflicts.md и заполни «{RISK}», «Можно вернуть», «Когда» по templates/conflicts.md, потом напечатай карту снова.")
    if (run := quality_run(project)) and run[0]:
        hints.append(f"Что не закончено по качеству, скажет python3 skills/nfr/scripts/check_nfr.py {project / 'nfr.md'}")
    return screen(
        f"КАРТА ПРОЕКТА: {project.name}", connected(project), *show_sections(project), *show_stages(project), *show_lost(project), *show_quality(project), *show_security(project),
        *titled("ЧТО СКАЗАТЬ АГЕНТУ", *table(("Скажите", "Увидите"), phrases(project), [24, 45])),
    ), "\n".join(hints)


# ---------- подробно, по просьбе ----------

def pairs(items, indent=4, width=14):
    """Подпись и текст; пустое не показываем."""
    return [line for name, text in items if text for line in row((name, text), [width, WIDTH - indent - width], indent)]


def card_lines(item, index):
    until = f"до {plain(item['until'])}" if re.match(r"\d{4}-\d{2}-\d{2}", item["until"]) else ""
    who = item["owner"] if "<" not in item["owner"] else ""
    return [*row((f"{index}.", item["title"]), [4, WIDTH - 6]), *pairs([
        ("Когда", moment(item) if item["undo"] is False else ""), ("Чем грозит", item["risk"] or "не записано"), ("Предлагаю", item["step"]), ("Решает", ", ".join(filter(None, (who, until)))),
    ], 6, 13), ""]


def for_agent(items):
    return "Для тебя, человеку не показывай. Карточки по порядку: " + ", ".join(f"{index} — {item['id']}" for index, item in enumerate(items, 1)) if items else ""


def questions_view(project):
    """Все открытые вопросы целиком, в том же порядке, что на карте."""
    found, body, index = questions(project), [], 0
    parts = ((False, "НЕ ВЕРНУТЬ, ЕСЛИ СЛУЧИТСЯ"), (None, "НЕ ЗАПИСАНО, МОЖНО ЛИ ВЕРНУТЬ"), (True, "МОЖНО ПОЧИНИТЬ ПОТОМ"))
    for undo_state, title in parts:
        items = [item for item in found if item["undo"] is undo_state]
        if items:
            body += ["", f"{title}: {len(items)}", ""]
            for item in items:
                index += 1
                body += card_lines(item, index)
    return screen("ОТКРЫТЫЕ ВОПРОСЫ", str(len(found)), *(body or ["", "  Открытых вопросов нет", ""])), for_agent(found)


def section_number(name):
    """«Тесты» находит «Сборка и тесты»; старое название и номер тоже годятся."""
    wanted = name.strip().strip("«»\"'").lower()
    names = [title.lower() for title in SECTIONS]
    wanted = next((new.lower() for old, new in OLD_SECTIONS.items() if old.lower() == wanted), wanted)
    found = [number for number, title in enumerate(names, 1) if wanted in (title, str(number))] or [number for number, title in enumerate(names, 1) if wanted and wanted in title]
    if len(found) != 1:
        raise ValueError(f"раздела «{name}» нет или подходит несколько. Есть: {', '.join(SECTIONS)}")
    return found[0]


def section_view(project, name):
    """Раздел целиком: что есть, чего нет, кто отвечает, файлы и открытые вопросы о нём."""
    item = sections(project)[section_number(name) - 1]
    title = lambda text: ["", text, ""]
    dash = lambda text: "" if text in {"—", "-"} else plain(text)
    how, who, seen = (item["cells"] + [""] * 5)[1:4]
    body = ["", *row((ABOUT[item["number"] - 1],), [WIDTH - 2]), "", *pairs([
        ("Сейчас", item["now"]), ("Как у вас", dash(how)), ("Кто отвечает", dash(who)), ("Как узнаю", dash(seen)),
    ], 2)]
    body += title("ФАЙЛЫ")
    mentioned = " ".join(item["cells"])
    for (key, *_), (icon, shown, about) in zip([*FILES[item["number"]], ("CODEOWNERS",)], item["files"]):
        cells = (item["rows"].get(key.lower(), []) + [""] * 5)[:5]
        mentioned += " " + " ".join(cells)
        body += [*row((icon, shown, about), [5, 27, 44]), *pairs([("Откуда", dash(cells[1])), ("Проверено", dash(cells[3])), ("Подтвердил", dash(cells[4]))], 7, 13)]
    ids, files = set(re.findall(r"К-\d+", mentioned)), {key.lower() for key, *_ in FILES[item["number"]]} - {"agents.md", "adr", "контракт"}
    about = lambda card: card["id"] in ids or any(name in card["text"].lower() for name in files) or any(item["number"] in SKILLS[skill] for skill in SKILLS if re.search(rf"(?<![\w-]){skill}(?![\w-])", card["close"]))
    every = questions(project)
    found = [card for card in every if about(card)]
    body += title(f"ОТКРЫТЫЕ ВОПРОСЫ О НЁМ: {len(found)}")
    for index, card in enumerate(found, 1):
        body += card_lines(card, index)
    if len(every) > len(found):
        body += [f"  Все {len(every)}: скажите «открытые вопросы»"]
    return screen(f"РАЗДЕЛ: {item['name']}", f"{item['icon']} {item['mark'] or 'не заполнено'}", *body, ""), for_agent(found)


STATES = ("ДЕРЖИТСЯ", "НЕ ДЕРЖИТСЯ", "НЕ ПРОВЕРЕНО")


def quality_view(project):
    """Каждое требование один раз: сначала то, что не держится."""
    found = quality(project)
    if found is None:
        return screen("КАЧЕСТВО", "ещё не проверяли", "", *row((f"Это проверка, что будет, если нажать дважды, если сервер упадёт, если людей станет втрое больше. Начать: скажите «{DEEP_WORDS}»",), [WIDTH - 2]), ""), ""
    body, index, ids = [], 0, []
    for wanted in (1, 2, 0):
        rows = [need for need in found["needs"] if (state(need) if state(need) is not None else 2) == wanted]
        if rows:
            body += ["", f"{STATES[wanted]}: {len(rows)}", ""]
        for need in rows:
            index, groups = index + 1, [group["name"] for group in found["groups"] if need[0] in group["needs"]]
            ids.append(f"{index} — {need[0]}")
            now = need[8].split(":", 1)[-1].strip() if len(need) > 8 else ""
            body += [*row((f"{index}.", plain(need[2])), [4, WIDTH - 6]), *pairs([("Где", plain(need[1])), ("Норма", plain(need[3])), ("Сейчас", plain(now) or "не записано"), ("О чём", ", ".join(groups))], 6, 13), ""]
    if found["asked"]:
        body += ["", f"ЖДУТ ВАШЕГО ОТВЕТА: {len(found['asked'])}", "", *[line for number, text in enumerate(found["asked"], 1) for line in row((f"{number}.", plain(text)), [4, WIDTH - 6])], ""]
    if found["problems"]:
        body += ["  Проверка не закончена, числа ещё изменятся", ""]
    hint = f"Для тебя, человеку не показывай. Требования по порядку: {', '.join(ids)}" if ids else ""
    if found["problems"]:
        hint += ("\n" if hint else "Для тебя, человеку не показывай. ") + f"Что не закончено, скажет python3 skills/nfr/scripts/check_nfr.py {project / 'nfr.md'}"
    return screen("КАЧЕСТВО", plural(len(found["needs"]), "требование", "требования", "требований"), *body), hint


def security_view(project):
    """Все десять проверок с местом, где это видно."""
    found = security(project)
    body = ["", *pairs([("Уровень", f"{found['level']} из 3" + (f", {found['reason']}" if found["reason"] else "") if found["level"] else "не определён"),
                        ("Библиотеки", found["libraries"] or "не записано, проверяли ли их на известные уязвимости"), ("Опаснее", found["worst"])], 2, 14), ""]
    if found["rows"] is None:
        body += [*row(("Проект целиком не проверяли, в задачах проверяю то, что меняем. Начать: скажите «проверь безопасность»",), [WIDTH - 2]), ""]
    else:
        # Сначала то, что не в порядке.
        order = {"замечание": 0, "": 1, "не проверено": 2, PASSED: 3, "неприменимо": 4}
        rows = sorted(found["rows"], key=lambda item: order.get(item[1], 1))
        body += [*table(("Проверка", "Итог", "Что нашёл и где"), [(name, answer if answer in ANSWERS else "без ответа", plain(place) or "-") for name, answer, place in rows], [25, 14, 37]), "",
                 *row(("Это чтение кода, а не попытка взлома: чистая строка не значит, что уязвимостей нет",), [WIDTH - 2]), ""]
    return screen("БЕЗОПАСНОСТЬ", tally(found["rows"]) if found["rows"] else "целиком не проверяли", *body), ""


def stages_view(project):
    """Что вышло на каждом шаге подключения, без сокращений."""
    found = stages(project)
    if found is None:
        return screen("ПОДКЛЮЧЕНИЕ", "", "", "  Проект подключали раньше, по шагам не записано.", ""), ""
    body = [line for icon, name, what, back in found for line in ["", *row((icon, name), [5, WIDTH - 7]), *pairs([("Что вышло", what), ("Вернуться", f"скажите «{back}»")], 7, 13)]]
    return screen("ПОДКЛЮЧЕНИЕ", "по шагам", *body, ""), ""


VIEWS = {"questions": questions_view, "quality": quality_view, "security": security_view, "stages": stages_view}


def show(workspace, view=None, section=None):
    """Карта или один её блок подробно; подсказка агенту — после экрана, отдельно от того, что видит человек."""
    project = project_root(workspace)
    text, hint = section_view(project, section) if section else VIEWS.get(view, map_view)(project)
    return f"{text}\n{hint}".rstrip()
