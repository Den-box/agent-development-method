"""Этапы подключения: команда подсказывает, что сказать человеку, и помнит, что пройдено и что пропущено."""
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "nfr" / "scripts"))

from check_nfr import DATE, QUESTIONS, empty, tables
from checks_core import AGREEMENT_FIELDS, ANY_DAY, CONTRACT, CONTRACT_KINDS, DOCUMENT_SECTIONS, LATER, RISK, RUNBOOK, SECTIONS, UNDO, WHEN, conflict_cards, conflict_texts, contract_kind, document_rows, document_status, load_json, project_root, with_titles

METHOD = Path(__file__).resolve().parents[1]
INIT = METHOD / "pipelines" / "init.md"
AGENTS_TEMPLATE = METHOD / "templates" / "project-AGENTS.md"
LAYERS_TEMPLATE = METHOD / "skills" / "onboard-project" / "assets" / "layers.md"
# Короткое подключение: этап → номер шага, который видит человек, и место в init.md с готовым текстом. Сами тексты и цена пропуска живут там.
STAGES = {
    "пароли": (1, None),
    "осмотр": (2, "**Перед осмотром:**"),
    "документы": (2, "**После осмотра:**"),
    "команда и процесс": (3, "### Команда и процесс"),
    "где всё работает": (3, "### Где всё работает"),
    "права": (3, "### Права"),
    "где хранить записи": (3, "### Где хранить записи"),
    "бизнес и продукт": (4, "### Бизнес и продукт"),
}
STEPS = 5
# Подробный разбор: только по словам человека «разбери весь проект».
DEEP = {
    "бизнес": "**Перед слоем «бизнес»:**",
    "продукт": "**Перед слоем «продукт»:**",
    "экраны": "**Перед слоем «экраны»:**",
    "правила": "**Перед слоем «правила»:**",
    "устройство": "**Перед слоем «устройство»:**",
    "тесты": "**Перед слоем «тесты»:**",
    "сверка": "### Сверка слоёв",
    "качество": "### Что система выдерживает",
}
EVERY = (*STAGES, *DEEP)
OVERVIEW, UNDERSTOOD, GUARD = "## Подробный разбор: слои", "**Как понял продукт:**", "**Защита и библиотеки.**"
# Слой → скилл, документы, которые он собирает, и столбец в сверке.
LAYERS = {
    "бизнес": ("business-analysis", ("business-analysis.md", "vision.md"), "Бизнес"),
    "продукт": ("product-analysis", ("product.md",), "Продукт"),
    "экраны": ("interface-design", ("design.md",), "Экраны"),
    "правила": ("system-analysis", ("spec.md", "Контракт"), "Правила"),
    "устройство": ("technical-design", ("architecture.md", RUNBOOK), "Устройство и код"),
    "тесты": ("testing", ("testing.md",), "Тесты"),
}
# Что этап оставляет после себя: без этого он не пройден, а при пропуске названо в карточке.
DOCUMENTS = {"бизнес и продукт": ("product.md", "vision.md"), **{name: documents for name, (_, documents, _) in LAYERS.items()}}
CHAIN, ASKED = "От цели до тестов", "Вопросы человеку"
# Записи stages.json, которые не этапы: когда начали, как человек решил идти и просил ли разобрать весь проект.
BEGIN, PACE, WHOLE, DIRECT = "начало", "как идём", "подробный разбор", "сразу к задаче"
PACES = ("по шагам", "всё подряд")
# Здесь ответ человека и есть работа: ждать его нужно всегда.
ASKING = ("документы", "команда и процесс", "где всё работает", "права", "где хранить записи", "бизнес и продукт")
NOT_DONE = {
    "пароли": "пароли не искал", "осмотр": "проект не читал", "документы": "о других документах не спросил",
    "команда и процесс": "о команде и процессе не спросил", "где всё работает": "стенд и прод не знаю", "права": "о правах не договорились",
    "где хранить записи": "место для записей не выбрали", "бизнес и продукт": "о самом продукте не спросил",
    "бизнес": "не собрал, зачем продукт и для кого", "продукт": "не собрал сценарии", "экраны": "не собрал экраны", "правила": "не собрал правила",
    "устройство": "не описал, как всё устроено", "тесты": "не разобрал, что проверяют тесты", "сверка": "не сверил слои между собой",
    "качество": "качество не проверял",
}
SKIPPED, SKIPPED_MANY = "Пропущен этап подключения", "Пропущены этапы подключения"
WORK = {
    "пароли": "О нём человеку уже сказало знакомство, он ответил «да». Проверь пути из просьбы по шагу 1 из pipelines/init.md и покажи находки. До этого не открывай ни одного файла проекта, даже README и AGENTS.md.",
    "осмотр": "Получил «да» — шаг 2 из pipelines/init.md: верхний уровень всех частей, сборка и тесты, какие есть документы, кто проверяет код (CODEOWNERS, CONTRIBUTING.md). Подробно код не читай. Сработавшие команды запиши в environment.md, входы в систему и важные данные — в AGENTS.md проекта, «Важнее всего» (шаблон templates/project-AGENTS.md).",
    "документы": "Прислал ссылку или путь — сначала поиск паролей, потом чтение, ссылка — в карту документов.",
    "где всё работает": "Последнюю поломку запиши в AGENTS.md проекта, «Важнее всего»; причину не устранили — это открытый вопрос.",
    "бизнес и продукт": "Ответил — запиши product.md и vision.md, по странице, только сказанное и найденное, а главные цели качества по порядку — в AGENTS.md проекта, «Важнее всего». Потом покажи, как понял, и дождись поправок:",
    "сверка": "Получил «да» — заполни layers.md по skills/onboard-project/assets/layers.md, на каждое расхождение заведи карточку и задай все вопросы одним сообщением: текст в pipelines/init.md, «Сверка слоёв».",
    "качество": "Получил «да» — работай по skills/nfr/SKILL.md, «Порядок для всей системы».",
    **{
        name: f"Получил «да» — выполни скилл {skill} по таблице и правилам из pipelines/init.md, «Слои по одному». Документ: {', '.join(documents)}. Вопросы не задавай сейчас, а записывай в layers.md."
        + (f" {RUNBOOK} собирай скиллом release-and-observe, режим «Описать как есть»." if RUNBOOK in documents else "")
        for name, (skill, documents, _) in LAYERS.items()
    },
}


def path_of(workspace):
    return Path(workspace) / "stages.json"


def passed(workspace):
    return {item["name"]: item for item in load_json(path_of(workspace), [])}


def deep(workspace):
    """Просил ли человек разобрать весь проект."""
    return WHOLE in passed(workspace)


def straight_to_task(workspace):
    """Человек торопился к задаче: карту ему не показывают, пока сам не попросит."""
    return DIRECT in passed(workspace)


def route(workspace):
    return [*STAGES, *(DEEP if deep(workspace) else ())]


# Что подключение узнаёт обо всей системе: строка в AGENTS.md проекта → этап, который её заполняет.
ESSENTIALS = {"Входы в систему": "осмотр", "Важные данные": "осмотр", "Последняя поломка": "где всё работает", "Главные цели качества": "бизнес и продукт"}


def check_essentials(workspace):
    """Этап пройден — его строка в «Важнее всего» заполнена, хотя бы словами «не названо»."""
    path = project_root(workspace) / "AGENTS.md"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    found = {field: re.search(rf"(?m)^- {field}:[ \t]*(\S.*)$", text) for field in ESSENTIALS}
    row = document_rows(workspace).get(CONTRACT.lower(), ["", "", ""])
    undecided = finished(workspace, "осмотр") and not straight_to_task(workspace) and not contract_kind(row[1]) and document_status(row[2])[0] not in {"не нужен", "отключён"}
    return ([f"Карта документов, «{CONTRACT}»: не решено, что проект обещает другим программам. Начни вторую колонку с одного из: {', '.join(CONTRACT_KINDS)}. Обещать нечего — статус «не нужен, <почему>»"] if undecided else []) + [
        f"AGENTS.md проекта, «Важнее всего»: не заполнено «{field}». Спроси человека; не знает — «не названо»"
        for field, stage in ESSENTIALS.items() if finished(workspace, stage) and (not found[field] or found[field].group(1).startswith("<"))
    ]


def finished(workspace, name):
    """Этап пройден, а не пропущен."""
    return passed(workspace).get(name, {}).get("status") == "пройден"


def current(workspace):
    found = passed(workspace)
    return next((name for name in route(workspace) if name not in found), None)


def words_for(name):
    """Готовый текст этапа: первая цитата под своим заголовком."""
    marker = STAGES[name][1] if name in STAGES else DEEP[name]
    return quote_under(marker) if marker else ""


def quote_under(marker):
    lines = INIT.read_text(encoding="utf-8").split(f"\n{marker}", 1)[1].splitlines()[1:]
    start = next(index for index, line in enumerate(lines) if line.startswith(">"))
    quote = []
    for line in lines[start:]:
        if not line.startswith(">"):
            break
        quote.append(line[1:].strip())
    return "\n".join(quote)


def price(name):
    """Чем обойдётся пропуск: последняя колонка таблицы этапов."""
    row = next(line for line in INIT.read_text(encoding="utf-8").splitlines() if re.match(rf"\|\s*(?:\d+\.\s+)?{re.escape(name)}\s*\|", line, re.I))
    return row.strip().strip("|").split("|")[-1].strip()


def not_done(names):
    """Что не сделано и чем это обойдётся, по строке на пропуск. Осмотр и документы человек видит одним шагом."""
    lines = []
    for name in EVERY:
        if name not in names or (name == "документы" and "осмотр" in names):
            continue
        cost = price(name)
        lines.append(f"- {NOT_DONE[name]}: {cost[0].lower()}{cost[1:]}")
    return lines


def begin(workspace):
    """Отсчёт времени подключения: с первой команды."""
    if not path_of(workspace).is_file():
        save(workspace, {"name": BEGIN, "status": "начато"})


def write_items(workspace, items):
    path_of(workspace).write_text(json.dumps(items, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def pace(workspace):
    chosen = [item for item in load_json(path_of(workspace), []) if item["name"] == PACE]
    return chosen[-1]["result"] if chosen else PACES[0]


def set_pace(workspace, chosen, said):
    chosen = chosen.strip().lower().replace("все подряд", PACES[1])
    if chosen not in PACES:
        raise ValueError(f"--pace: {' или '.join(PACES)}. Сразу к задаче — --skip-all")
    if not (said or "").strip() or said.strip().startswith("<"):
        raise ValueError("как идти, решает человек: нужны его слова в --said")
    save(workspace, {"name": PACE, "status": "выбрано", "result": chosen, "said": said.strip()})
    return f"Идём: {chosen}.\n\n{show(workspace)}"


def set_whole(workspace, said):
    """Подробный разбор включает только человек: это долго и нужно не всем."""
    if not (said or "").strip() or said.strip().startswith("<"):
        raise ValueError("разобрать весь проект просит человек: нужны его слова в --said")
    if not deep(workspace):
        save(workspace, {"name": WHOLE, "status": "включён", "said": said.strip()})
    return f"Подробный разбор включён.\n\n{show(workspace)}"


def spent(item):
    """Сколько занял этап вместе с ожиданием ответа; отдельно ожидание не известно."""
    if not item.get("started") or not item.get("finished"):
        return ""
    minutes = round((datetime.fromisoformat(item["finished"]) - datetime.fromisoformat(item["started"])).total_seconds() / 60)
    return f"{minutes} мин" if minutes else "меньше минуты"


def again(workspace, flags=""):
    return f"python3 checks/run.py stage {workspace}{flags}"


def refusal(workspace, flag="--skip"):
    return again(workspace, f" {flag} '<его слова>' --who '<кто>' --until <ГГГГ-ММ-ДД, когда вернуться>")


def title(name):
    if name in STAGES:
        return f"Шаг {STAGES[name][0]} из {STEPS}: {name}"
    return f"Подробный разбор, {list(DEEP).index(name) + 1} из {len(DEEP)}: {name}"


def show(workspace):
    name = current(workspace)
    if not name:
        items = load_json(path_of(workspace), [])
        took = spent({"started": items[0].get("finished"), "finished": items[-1].get("finished")}) if items else ""
        return f"Шаг {STEPS} из {STEPS}: итог. Все этапы пройдены или пропущены" + (f", прошло {took} вместе с ожиданием ответов" if took else "") + ". Дальше — шаг 5 из pipelines/init.md: карточки, AGENTS.md проекта, проверка и карта"
    waiting = pace(workspace) == PACES[0] or name in ASKING
    lines = [title(name)]
    if name in LAYERS and not set(LAYERS) & set(passed(workspace)):
        lines += ["До первого слоя скажи человеку обо всех сразу" + (" и дождись ответа:" if waiting else ":"), "", spoken(quote_under(OVERVIEW), waiting), ""]
        if waiting:
            lines += ["Назвал, что пропустить:", refusal(workspace) + " --which '<экраны, тесты>'", "Потом — сам слой."]
    if words_for(name):
        lines += ["Скажи человеку, подставив своё вместо <…>" + (", и дождись ответа:" if waiting else ". Идём всё подряд: ответа не жди, продолжай:"), "", spoken(words_for(name), waiting), ""]
    if name == "права":
        lines += ["Тем же сообщением назови уровень защиты и спроси про библиотеки; уровень определи по skills/security/SKILL.md, «Уровень защиты»:", "", quote_under(GUARD), ""]
    if name in WORK:
        lines.append(WORK[name] if waiting else re.sub(r"^Получил «да» — (.)", lambda match: match.group(1).upper(), WORK[name]))
    if name == "бизнес и продукт":
        lines += ["", quote_under(UNDERSTOOD), ""]
    lines += [
        "Человек ответил и записи сделаны:" if waiting else "Записи сделаны:", again(workspace, " --done '<что узнал или сделал, одной фразой до 70 знаков, словами человека: она встанет на карту>'"),
        "Человек отказался от этапа:", refusal(workspace),
        "Хочет сразу к задаче, пропустив всё остальное:", refusal(workspace, "--skip-all"),
    ]
    return "\n".join(lines)


def spoken(words, waiting):
    """Идём всё подряд — вопрос в конце лишний: человек решит, что от него ждут ответа."""
    return words if waiting else re.sub(r"\s*Делаем[^.?!]*\?\s*$", "", words)


def save(workspace, item):
    items = load_json(path_of(workspace), [])
    now = datetime.now().isoformat(timespec="seconds")
    times = {"started": items[-1].get("finished") if items else None, "finished": now}
    write_items(workspace, [*items, {**item, **{key: value for key, value in times.items() if value}}])


def finish(workspace, result):
    name = current(workspace)
    if not name:
        return show(workspace)
    if not result.strip() or result.strip().startswith("<"):
        raise ValueError("--done без результата: напиши, что узнал или сделал")
    # Слоя у проекта нет: интерфейса или кода ещё не существует, собирать нечего.
    absent = name in LAYERS and re.match(r"(?i)не нужно\s*[:,—-]\s*\w", result.strip())
    problems = [] if absent else unfinished(workspace, name)
    if problems:
        raise ValueError(f"этап «{name}» ещё не закончен: " + "; ".join(problems))
    close_card(workspace, name)
    save(workspace, {"name": name, "status": "пройден", "result": result.strip(), "date": date.today().isoformat()})
    took = spent(load_json(path_of(workspace), [])[-1])
    note = f", {took} вместе с ожиданием ответа" if took else ""
    return f"Этап «{name}» записан{note}.\n\n{show(workspace)}"


def unfinished(workspace, name):
    """Что должно лежать в записях, чтобы этап считался пройденным."""
    project = project_root(workspace)
    if name == "осмотр" and not (project / "environment.md").is_file():
        return [f"нет {project / 'environment.md'} с командами, которые сработали"]
    if name in DOCUMENTS:
        return [problem for document in DOCUMENTS[name] if document != "Контракт" and (problem := uncollected(workspace, document))]
    if name == "сверка":
        return check_layers(workspace)
    if name == "качество":
        from checks_core import quality_run

        run = quality_run(workspace)
        if run is None:
            return [f"нет {project / 'nfr.md'}"]
        return run[0] + [f"вопрос {item} человеку не задан" for item in not_asked(project)]
    return []


def uncollected(workspace, document):
    """Документ слоя собран, или есть карточка о том, что его не из чего собрать."""
    path = project_root(workspace) / document
    if path.is_file():
        text = path.read_text(encoding="utf-8")
        if re.search(r"(?m)^(?!#)\s*\S", text):
            return ""
        return f"{path} пустой: запиши, что нашёл и где"
    cards = [heading + body for text in conflict_texts(workspace) for heading, body in conflict_cards(text)]
    if any(document in card and re.search(r"(?m)^Чем закрыть:[ \t]*\S", card) for card in cards):
        return ""
    return f"нет {path}. Не нашёл ничего нигде — заведи карточку, где назван {document} и заполнено «Чем закрыть». Слоя у проекта нет — --done 'не нужно: <почему>'"


def check_layers(workspace):
    """Сверка: у каждого сценария в каждом слое есть место, карточка или причина, а противоречия показаны человеку."""
    path = project_root(workspace) / "layers.md"
    if not path.is_file():
        return [f"нет {path}: скопируй {LAYERS_TEMPLATE.relative_to(METHOD)}"]
    text = path.read_text(encoding="utf-8")
    found = tables(text)
    source = re.search(r"(?m)^- Откуда строки:[ \t]*(.*)$", text)
    errors = [] if source and not empty(source.group(1).strip()) else ["не сказано, откуда строки: сценарии и точки входа кода"]
    cards = {heading.split(".", 1)[0]: body for body_text in conflict_texts(workspace) for heading, body in conflict_cards(body_text)}
    left = {column for name, (_, _, column) in LAYERS.items() if name in {item["name"] for item in skipped(workspace)}}
    rows = [row for row in found.get(CHAIN, []) if row and not empty(row[0])]
    if not rows:
        errors.append(f"в разделе «{CHAIN}» нет ни одного сценария")
    named = []
    for row in rows:
        for column, cell in zip([column for _, _, column in LAYERS.values()], row[1:] + [""] * len(LAYERS)):
            numbers = re.findall(r"К-\d+", cell)
            named += numbers
            errors += [f"«{row[0]}», {column}: карточки {number} нет" for number in numbers if number not in cards]
            if numbers or (cell == "пропущен" and column in left) or re.match(r"(?i)не нужно\s*[:,—-]\s*[^\s<]", cell):
                continue
            if empty(cell) or not re.search(r"\w\.\w|/", cell):
                errors.append(f"«{row[0]}», {column}: нужны файл и раздел, номер карточки или «не нужно: <почему>»")
    questions = [row for row in found.get(ASKED, []) if len(row) > 2 and not empty(row[1])]
    errors += [f"вопрос «{row[1]}» человеку не задан: нет ответа с датой или «спросил, ждёт, ГГГГ-ММ-ДД»" for row in questions if not DATE.search(row[2])]
    shown = {number for row in questions for number in re.findall(r"К-\d+", row[0])}
    disputes = [number for number in dict.fromkeys(named) if re.search(r"(?mi)^Тип:\s*противоречие", cards.get(number, "")) and number not in shown]
    return errors + [with_titles(workspace, f"противоречие {number} человеку не показано: добавь его в «{ASKED}» и спроси") for number in disputes]


def not_asked(project):
    """Вопрос задан, если у ответа есть дата: ответили или «спросил, ждёт»."""
    rows = tables((Path(project) / "nfr.md").read_text(encoding="utf-8")).get(QUESTIONS, [])
    return [row[0] for row in rows if len(row) == 4 and "<" not in row[0] and not re.search(r"\d{4}-\d{2}-\d{2}", row[3])]


def skip(workspace, words, who, until, names=None):
    """Пропуск одного или нескольких этапов: одна карточка со словами человека."""
    left = [name for name in route(workspace) if name not in passed(workspace)]
    if not left:
        return show(workspace)
    names = [name for name in EVERY if name in names] if names else left[:1]
    if "осмотр" in names and "документы" in left:
        names = [name for name in left if name in {*names, "документы"}]  # для человека это один шаг
    if set(names) - set(left):
        raise ValueError(f"сейчас не пропустить, уже пройдены, пропущены или не начинались: {', '.join(name for name in names if name not in left)}")
    check_person(words, who, until)
    if "сверка" in left and not set(LAYERS) - set(names) - {item["name"] for item in skipped(workspace)}:
        names = [name for name in left if name in {*names, "сверка"}]  # сверять нечего
    today = date.today().isoformat()
    title = f"{SKIPPED}: {names[0]}" if len(names) == 1 else f"{SKIPPED_MANY}: {', '.join(names)}"
    cost = price(names[0]) if len(names) == 1 else "\n" + "\n".join(f"- {name}: {price(name)}" for name in names)
    documents = [document for name in names for document in DOCUMENTS.get(name, ())]
    number = add_card(
        workspace, title, f"Чем обойдётся: {cost}\n\n" + (f"Не собраны: {', '.join(documents)}\n\n" if documents else ""),
        "критические данные" if "пароли" in names else "обычная", who, "вернуться к этапу", f"вернуться к этапу: {', '.join(names)}", until, f"записать, «{words.strip()}», {who}, {today}",
        price(names[0]) if len(names) == 1 else ", ".join(NOT_DONE[name] for name in names),
    )
    for name in names:
        save(workspace, {"name": name, "status": "пропущен", "result": words.strip(), "who": who, "date": today, "card": f"К-{number}"})
    if "где хранить записи" in names:
        keep_here(workspace, words.strip(), who, today)
    if len(names) == 1:
        return f"Этап «{names[0]}» пропущен и записан как открытый вопрос К-{number} «{title}». Скажи человеку одной фразой, чем это обойдётся: {price(names[0])}. Не уговаривай.\n\n{show(workspace)}"
    cost_lines = "\n".join(not_done(names))
    return f"Пропущено: {', '.join(names)}. Записано одним открытым вопросом: К-{number} «{SKIPPED_MANY}». Скажи человеку, чем это обойдётся, и не уговаривай:\n{cost_lines}\n\n{show(workspace)}"


def check_person(words, who, until):
    if not (words or "").strip() or words.strip().startswith("<") or not (who or "").strip():
        raise ValueError("это решает человек: нужны его слова и имя в --who")
    try:
        date.fromisoformat(until or "")
    except ValueError:
        raise ValueError("--until — дата ГГГГ-ММ-ДД, когда вернуться. Не назвал — предложи свою и скажи ему") from None


def add_card(workspace, title, about, weight, who, step, closing, until, decision, risk):
    """Карточка открытого вопроса в журнале проекта; номер — следующий."""
    path = project_root(workspace) / "conflicts.md"
    text = path.read_text(encoding="utf-8") if path.is_file() else "# Реестр противоречий и дыр\n"
    numbers = [int(heading.split(".", 1)[0][2:]) for body in conflict_texts(workspace) for heading, _ in conflict_cards(body)]
    number = max(numbers, default=0) + 1
    path.write_text(text.rstrip() + (
        f"\n\n## К-{number}. {title}\n\n{about}Тип: дыра\nКритичность: {weight}\n{RISK}: {risk}\n{UNDO}: да\n{WHEN}: {ANY_DAY}\nДата открытия: {date.today().isoformat()}\nВладелец: {who}\n"
        f"Следующий шаг: {step}\nЧем закрыть: {closing}\nСрок: {until}\nСтатус: открыт\nРешение: {decision}\n"
    ), encoding="utf-8")
    return number


def skip_all(workspace, words, who, until):
    """Сразу к задаче: всё, что осталось, пропущено, записи готовы к проверке init."""
    left = [name for name in route(workspace) if name not in passed(workspace)]
    if not left:
        return show(workspace)
    save(workspace, {"name": DIRECT, "status": "выбрано", "said": words.strip()})
    skip(workspace, words, who, until, left)
    project, today = project_root(workspace), date.today().isoformat()
    fresh = draft_agents(workspace, who, today)
    missed = [item["name"] for item in skipped(workspace)]
    # Качество проверяют в подробном разборе: его не пропускали, но и не делали.
    lost = not_done(missed if deep(workspace) else [*missed, "качество"])
    lines = [
        f"Пропущено всё, что осталось: {', '.join(left)}. Карточка одна.",
        f"{project / 'AGENTS.md'}: " + (
            "черновик создан. Впиши репозитории и всё, что человек уже ответил" if fresh
            else "уже есть. Чего не узнал, пометь «открытый вопрос», у несобранных документов — «позже»; права пропустили — «Делаю сам: только читаю»"
        ) + ". Догадкой не заполняй.",
        "Записи закоммить и отправь в хранилище, если оно есть. Потом проверка, без неё задачу не завести:",
        f"python3 checks/run.py next {workspace} --stage init --repo <репозиторий>",
        "Прошла — скажи человеку, весь список, и переходи к задаче. Карту не показывай:", "",
        f"Хорошо, {'подключение' if set(STAGES) <= set(missed) else 'остальное'} пропускаем. Не сделано:", "",
        ";\n".join(lost) + ".", "",
        "Записал это открытыми вопросами, вернёмся, когда скажете. Какая задача?",
    ]
    return "\n".join(lines)


def keep_here(workspace, words, who, today):
    """Место для записей не обсуждали: они остаются на этом компьютере, решение — словами человека."""
    mode_path, storage_path = Path(workspace) / "mode.json", Path(workspace) / "storage.json"
    mode, storage = load_json(mode_path, {}) or {}, load_json(storage_path, {}) or {}
    if not mode.get("mode_quote"):
        mode_path.write_text(json.dumps({"mode": "closed", **mode, "mode_quote": words, "storage_quote": words, "approved_by": who, "approved_at": today}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not storage.get("remote") and not storage.get("decision"):
        storage_path.write_text(json.dumps({**storage, "decision": words, "approved_by": who, "approved_at": today}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def draft_agents(workspace, who, today):
    """Черновик AGENTS.md проекта: до чего не дошли — «открытый вопрос», а не догадка."""
    project = project_root(workspace)
    path = project / "AGENTS.md"
    if path.is_file():
        return False
    cautious = {
        "Делаю сам": "только читаю",
        "Сначала спрашиваю": "всё остальное, каждый раз",
        "Готовлю, отправляет человек": "всё, что уходит за этот компьютер",
        "Кого спрашивать": who,
        "Правила компании": "не названы, не спрашивал",
        "Согласовано": f"этап «права» пропущен, {who}, {today}",
    } if "права" in {item["name"] for item in skipped(workspace)} else {}
    missed = {document for item in skipped(workspace) for document in DOCUMENTS.get(item["name"], ())}
    lines = []
    for line in AGENTS_TEMPLATE.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")] if line.startswith("|") else []
        section = re.match(r"\| (\d+)\. ", line)
        field = next((name for name in AGREEMENT_FIELDS if line.startswith(f"- {name}:")), None)
        if cells and (cells[0] in DOCUMENT_SECTIONS or cells[0] in {"testing.md", "environment.md", RUNBOOK}):
            name = "contract.md" if cells[0] == "Контракт" else cells[0]
            status = "создан" if (project / name).is_file() else "нет ответа" if cells[0] in missed else LATER
            line = f"| {cells[0]} | — | {status} | не проверялся | нет |"
        elif section:
            line = f"| {section.group(1)}. {SECTIONS[int(section.group(1)) - 1]} | не названо | не названо | не названо | открытый вопрос |"
        elif field and field in cautious:
            line = f"- {field}: {cautious[field]}"
        elif field == "Никогда" and cautious:
            line = line.replace("<", "").replace(">", "")
        elif any(line.startswith(f"- {name}:") for name in ESSENTIALS):
            line = f"{line.split(':', 1)[0]}: не названо"
        elif line.startswith("- Коммит и дата инициализации:"):
            line = f"{line} {today}"
        elif line.startswith("- Режим:"):
            line = "- Режим: закрытый"
        lines.append(line)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return True


def back(workspace, name):
    """Вернуться к этапу, пропущенному или пройденному: он снова текущий, карточка пропуска закроется, когда этап пройден."""
    if name not in EVERY:
        raise ValueError(f"этапа «{name}» нет. Есть: {', '.join(EVERY)}")
    if name not in passed(workspace):
        raise ValueError(f"до этапа «{name}» ещё не дошли." + ("" if name in STAGES or deep(workspace) else f" Он входит в подробный разбор: {again(workspace)} --whole --said '<слова человека>'"))
    items = [item for item in load_json(path_of(workspace), []) if item["name"] != name]
    now = datetime.now().isoformat(timespec="seconds")
    write_items(workspace, [*items, {"name": "возврат", "status": f"вернулись к этапу «{name}»", "finished": now}])
    return show(workspace)


def close_card(workspace, name):
    """Этап прошли после пропуска. Вопрос закрыт, когда пройдены все этапы его карточки."""
    path = project_root(workspace) / "conflicts.md"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    done = {item["name"] for item in passed(workspace).values() if item["status"] == "пройден"} | {name}
    for heading, body in conflict_cards(text):
        match = re.search(rf"(?:{SKIPPED}|{SKIPPED_MANY}): (.+)$", heading)
        names = match.group(1).split(", ") if match else []
        if name in names and re.search(r"(?m)^Статус:\s*открыт", body):
            changed = re.sub(r"(?m)^(Решение:.*)$", rf"\1. Этап «{name}» пройден {date.today().isoformat()}", body, count=1)
            if set(names) <= done:
                changed = re.sub(r"(?m)^Статус:.*$", "Статус: разрешён", changed, count=1)
            path.write_text(text.replace(body, changed, 1), encoding="utf-8")
            return


def skipped(workspace):
    return [item for item in load_json(path_of(workspace), []) if item["status"] == "пропущен"]


def check_stages(workspace):
    name = current(workspace)
    if not name:
        return []
    left = [item for item in route(workspace) if item not in passed(workspace)]
    return [f"Этапы не пройдены и не пропущены: {', '.join(left)}. Продолжи: {again(workspace)}"]
