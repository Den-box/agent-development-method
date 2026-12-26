"""Этапы подключения: команда подсказывает, что сказать человеку, и помнит, что пройдено и что пропущено."""
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "nfr" / "scripts"))

from check_nfr import DATE, QUESTIONS, empty, tables
from checks_core import AGREEMENT_FIELDS, DOCUMENT_SECTIONS, SECTIONS, conflict_cards, conflict_texts, load_json, project_root

METHOD = Path(__file__).resolve().parents[1]
INIT = METHOD / "pipelines" / "init.md"
AGENTS_TEMPLATE = METHOD / "templates" / "project-AGENTS.md"
LAYERS_TEMPLATE = METHOD / "skills" / "onboard-project" / "assets" / "layers.md"
# Имя этапа → место в init.md, под которым лежит готовый текст для человека. Сами тексты и цена пропуска живут там.
STAGES = {
    "пароли": None,
    "осмотр": "**Перед осмотром:**",
    "документы": "### Блок 1.",
    "бизнес": "**Перед слоем «бизнес»:**",
    "продукт": "**Перед слоем «продукт»:**",
    "экраны": "**Перед слоем «экраны»:**",
    "правила": "**Перед слоем «правила»:**",
    "устройство": "**Перед слоем «устройство»:**",
    "тесты": "**Перед слоем «тесты»:**",
    "сверка": "### Сверка слоёв",
    "команда и процесс": "### Блок 2.",
    "где всё работает": "### Блок 3.",
    "права": "### Блок 4.",
    "где хранить записи": "### Блок 5.",
    "качество": "### Что система выдерживает",
}
OVERVIEW = "## 5. Прочитай проект по слоям"
# Слой → скилл, документы, которые он собирает, и столбец в сверке.
LAYERS = {
    "бизнес": ("business-analysis", ("business-analysis.md", "vision.md"), "Бизнес"),
    "продукт": ("product-analysis", ("product.md",), "Продукт"),
    "экраны": ("interface-design", ("design.md",), "Экраны"),
    "правила": ("system-analysis", ("spec.md", "Контракт"), "Правила"),
    "устройство": ("technical-design", ("architecture.md",), "Устройство и код"),
    "тесты": ("testing", ("testing.md",), "Тесты"),
}
CHAIN, ASKED = "От цели до тестов", "Вопросы человеку"
# Записи stages.json, которые не этапы: когда начали и как человек решил идти.
BEGIN, PACE = "начало", "как идём"
PACES = ("по шагам", "всё подряд")
# Здесь ответ человека и есть работа: ждать его нужно всегда.
ASKING = ("документы", "команда и процесс", "где всё работает", "права", "где хранить записи")
READING = tuple(STAGES)[1:10]
NOT_DONE = {
    "пароли": "пароли и личные данные не искал", "осмотр": "проект не осматривал", "документы": "о других документах не спросил",
    "бизнес": "не собрал, зачем продукт и для кого", "продукт": "не собрал сценарии", "экраны": "не собрал экраны", "правила": "не собрал правила",
    "устройство": "не описал, как всё устроено", "тесты": "не разобрал, что проверяют тесты", "сверка": "не сверил слои между собой",
    "команда и процесс": "о команде и процессе не спросил", "где всё работает": "про стенд и прод не спросил", "права": "о правах не договорились",
    "где хранить записи": "место для записей не выбрали", "качество": "не проверил, что система выдерживает",
}
SKIPPED, SKIPPED_MANY = "Пропущен этап подключения", "Пропущены этапы подключения"
WORK = {
    "пароли": "О нём человеку уже сказало знакомство, он ответил «да». Проверь пути из просьбы по шагу 0 и покажи находки. До этого не открывай ни одного файла проекта, даже README и AGENTS.md.",
    "осмотр": "Получил «да» — шаги 1–3 из pipelines/init.md и файл environment.md.",
    "сверка": "Получил «да» — заполни layers.md по skills/onboard-project/assets/layers.md, на каждое расхождение заведи карточку и задай все вопросы одним сообщением: текст в pipelines/init.md, «Сверка слоёв».",
    "качество": "Получил «да» — работай по skills/nfr/SKILL.md, «Порядок для всей системы».",
    **{
        name: f"Получил «да» — выполни скилл {skill} по таблице и правилам из pipelines/init.md, «Слои по одному». Документ: {', '.join(documents)}. Вопросы не задавай сейчас, а записывай в layers.md."
        for name, (skill, documents, _) in LAYERS.items()
    },
}


def path_of(workspace):
    return Path(workspace) / "stages.json"


def passed(workspace):
    return {item["name"]: item for item in load_json(path_of(workspace), [])}


def current(workspace):
    found = passed(workspace)
    return next((name for name in STAGES if name not in found), None)


def words_for(name):
    """Готовый текст этапа: первая цитата под своим заголовком."""
    return quote_under(STAGES[name]) if STAGES[name] else ""


def quote_under(marker):
    lines = INIT.read_text(encoding="utf-8").split(marker, 1)[1].splitlines()[1:]
    start = next(index for index, line in enumerate(lines) if line.startswith(">"))
    quote = []
    for line in lines[start:]:
        if not line.startswith(">"):
            break
        quote.append(line[1:].strip())
    return "\n".join(quote)


def price(name):
    """Чем обойдётся пропуск: последняя колонка таблицы этапов."""
    label = f"| {list(STAGES).index(name) + 1}. " if name in STAGES else f"| {name} "
    row = next(line for line in INIT.read_text(encoding="utf-8").splitlines() if line.startswith(label))
    return row.strip().strip("|").split("|")[-1].strip()


def not_done(names):
    """Что не сделано и чем это обойдётся, по строке на пропуск. Чтение, пропущенное целиком, — одна строка."""
    whole = set(READING) <= set(names)
    lines = []
    for name in STAGES:
        if name not in names or (whole and name in READING[1:]):
            continue
        said, cost = ("проект не читал", price("2–10 вместе")) if whole and name == READING[0] else (NOT_DONE[name], price(name))
        lines.append(f"- {said}: {cost[0].lower()}{cost[1:]}")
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


def show(workspace):
    name = current(workspace)
    if not name:
        items = load_json(path_of(workspace), [])
        took = spent({"started": items[0].get("finished"), "finished": items[-1].get("finished")}) if items else ""
        return "Все этапы подключения пройдены или пропущены" + (f", прошло {took} вместе с ожиданием ответов" if took else "") + ". Дальше — шаги 7–9 из pipelines/init.md: карточки, AGENTS.md проекта, проверка и отчёт"
    number = list(STAGES).index(name) + 1
    lines = [f"Этап {number} из {len(STAGES)}: {name}"]
    waiting = pace(workspace) == PACES[0] or name in ASKING
    if name in LAYERS and not set(LAYERS) & set(passed(workspace)):
        lines += ["До первого слоя скажи человеку обо всех сразу" + (" и дождись ответа:" if waiting else ":"), "", spoken(quote_under(OVERVIEW), waiting), ""]
        if waiting:
            lines += ["Назвал, что пропустить:", refusal(workspace) + " --which '<экраны, тесты>'", "Потом — сам слой."]
    if words_for(name):
        lines += [
            "Скажи человеку, подставив своё вместо <…>" + (", и дождись ответа." if waiting else ". Идём всё подряд: ответа не жди, продолжай.") + " Что это даст и что этап можно пропустить — не выбрасывай:",
            "", spoken(words_for(name), waiting), "",
        ]
    if name in WORK:
        lines.append(WORK[name] if waiting else re.sub(r"^Получил «да» — (.)", lambda match: match.group(1).upper(), WORK[name]))
    lines += [
        "Человек ответил и записи сделаны:" if waiting else "Записи сделаны:", again(workspace, " --done '<что узнал или сделал>'"),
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
    if name == "осмотр" and took:
        note += f". Скажи человеку: «На осмотр ушло {took} вместе с ожиданием ответа»"
    return f"Этап «{name}» записан{note}.\n\n{show(workspace)}"


def unfinished(workspace, name):
    """Что должно лежать в записях, чтобы этап считался пройденным."""
    project = project_root(workspace)
    if name == "осмотр" and not (project / "environment.md").is_file():
        return [f"нет {project / 'environment.md'} с командами, которые сработали"]
    if name in LAYERS:
        return [problem for document in LAYERS[name][1] if document != "Контракт" and (problem := uncollected(workspace, document))]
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
    return errors + [f"противоречие {number} человеку не показано: добавь его в «{ASKED}» и спроси" for number in disputes]


def not_asked(project):
    """Вопрос задан, если у ответа есть дата: ответили или «спросил, ждёт»."""
    rows = tables((Path(project) / "nfr.md").read_text(encoding="utf-8")).get(QUESTIONS, [])
    return [row[0] for row in rows if len(row) == 4 and "<" not in row[0] and not re.search(r"\d{4}-\d{2}-\d{2}", row[3])]


def skip(workspace, words, who, until, names=None):
    """Пропуск одного или нескольких этапов: одна карточка со словами человека."""
    left = [name for name in STAGES if name not in passed(workspace)]
    if not left:
        return show(workspace)
    names = [name for name in STAGES if name in names] if names else left[:1]
    if set(names) - set(left):
        raise ValueError(f"уже пройдены или пропущены: {', '.join(name for name in names if name not in left)}")
    check_person(words, who, until)
    if "сверка" in left and not set(LAYERS) - set(names) - {item["name"] for item in skipped(workspace)}:
        names = [name for name in left if name in {*names, "сверка"}]  # сверять нечего
    today = date.today().isoformat()
    title = f"{SKIPPED}: {names[0]}" if len(names) == 1 else f"{SKIPPED_MANY}: {', '.join(names)}"
    cost = price(names[0]) if len(names) == 1 else "\n" + "\n".join(f"- {name}: {price(name)}" for name in names)
    documents = [document for name in names if name in LAYERS for document in LAYERS[name][1]]
    number = add_card(
        workspace, title, f"Чем обойдётся: {cost}\n\n" + (f"Не собраны: {', '.join(documents)}\n\n" if documents else ""),
        "критические данные" if "пароли" in names else "обычная", who, "вернуться к этапу", f"вернуться к этапу: {', '.join(names)}", until, f"записать, «{words.strip()}», {who}, {today}",
    )
    for name in names:
        save(workspace, {"name": name, "status": "пропущен", "result": words.strip(), "who": who, "date": today, "card": f"К-{number}"})
    if "где хранить записи" in names:
        keep_here(workspace, words.strip(), who, today)
    if len(names) == 1:
        return f"Этап «{names[0]}» пропущен, карточка К-{number} заведена. Скажи человеку одной фразой, чем это обойдётся: {price(names[0])}. Не уговаривай.\n\n{show(workspace)}"
    cost_lines = "\n".join(not_done(names))
    return f"Пропущено: {', '.join(names)}. Карточка одна, К-{number}. Скажи человеку, чем это обойдётся, и не уговаривай:\n{cost_lines}\n\n{show(workspace)}"


def check_person(words, who, until):
    if not (words or "").strip() or words.strip().startswith("<") or not (who or "").strip():
        raise ValueError("это решает человек: нужны его слова и имя в --who")
    try:
        date.fromisoformat(until or "")
    except ValueError:
        raise ValueError("--until — дата ГГГГ-ММ-ДД, когда вернуться. Не назвал — предложи свою и скажи ему") from None


def add_card(workspace, title, about, weight, who, step, closing, until, decision):
    """Карточка открытого вопроса в журнале проекта; номер — следующий."""
    path = project_root(workspace) / "conflicts.md"
    text = path.read_text(encoding="utf-8") if path.is_file() else "# Реестр противоречий и дыр\n"
    numbers = [int(heading.split(".", 1)[0][2:]) for body in conflict_texts(workspace) for heading, _ in conflict_cards(body)]
    number = max(numbers, default=0) + 1
    path.write_text(text.rstrip() + (
        f"\n\n## К-{number}. {title}\n\n{about}Тип: дыра\nКритичность: {weight}\nДата открытия: {date.today().isoformat()}\nВладелец: {who}\n"
        f"Следующий шаг: {step}\nЧем закрыть: {closing}\nСрок: {until}\nСтатус: открыт\nРешение: {decision}\n"
    ), encoding="utf-8")
    return number


def skip_all(workspace, words, who, until):
    """Сразу к задаче: всё, что осталось, пропущено, записи готовы к проверке init."""
    left = [name for name in STAGES if name not in passed(workspace)]
    if not left:
        return show(workspace)
    skip(workspace, words, who, until, left)
    project, today = project_root(workspace), date.today().isoformat()
    fresh = draft_agents(workspace, who, today)
    missed = [item["name"] for item in skipped(workspace)]
    lines = [
        f"Пропущено всё, что осталось: {', '.join(left)}. Карточка одна.",
        f"{project / 'AGENTS.md'}: " + (
            "черновик создан. Впиши репозитории и всё, что человек уже ответил" if fresh
            else "уже есть. Чего не узнал, пометь «открытый вопрос», у несобранных документов — «нет ответа»; права пропустили — «Делаю сам: только читаю»"
        ) + ". Догадкой не заполняй.",
        "Записи закоммить и отправь в хранилище, если оно есть. Потом проверка, без неё задачу не завести:",
        f"python3 checks/run.py next {workspace} --stage init --repo <репозиторий>",
        "Прошла — скажи человеку, весь список, и переходи к задаче. Отчёт не показывай:", "",
        f"Хорошо, {'подключение' if len(missed) == len(STAGES) else 'остальное'} пропускаем. Не сделано:", "",
        ";\n".join(not_done(missed)) + ".", "",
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
    lines = []
    for line in AGENTS_TEMPLATE.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")] if line.startswith("|") else []
        section = re.match(r"\| (\d+)\. ", line)
        field = next((name for name in AGREEMENT_FIELDS if line.startswith(f"- {name}:")), None)
        if cells and (cells[0] in DOCUMENT_SECTIONS or cells[0] in {"testing.md", "environment.md"}):
            name = "contract.md" if cells[0] == "Контракт" else cells[0]
            line = f"| {cells[0]} | — | {'создан' if (project / name).is_file() else 'нет ответа'} | не проверялся | нет |"
        elif section:
            line = f"| {section.group(1)}. {SECTIONS[int(section.group(1)) - 1]} | не названо | не названо | не названо | открытый вопрос |"
        elif field and field in cautious:
            line = f"- {field}: {cautious[field]}"
        elif field == "Никогда" and cautious:
            line = line.replace("<", "").replace(">", "")
        elif line.startswith("- Коммит и дата инициализации:"):
            line = f"{line} {today}"
        elif line.startswith("- Режим:"):
            line = "- Режим: закрытый"
        lines.append(line)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return True


def back(workspace, name):
    """Вернуться к пропущенному этапу: он снова становится текущим, карточка закроется, когда этап пройден."""
    items = load_json(path_of(workspace), [])
    if name not in {item["name"] for item in skipped(workspace)}:
        names = ", ".join(item["name"] for item in skipped(workspace)) or "таких нет"
        raise ValueError(f"этап «{name}» не пропускали. Пропущенные: {names}")
    kept = [item for item in items if item["name"] != name]
    now = datetime.now().isoformat(timespec="seconds")
    write_items(workspace, [*kept, {"name": "возврат", "status": f"вернулись к этапу «{name}»", "finished": now}])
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
    left = [item for item in STAGES if item not in passed(workspace)]
    return [f"Этапы не пройдены и не пропущены: {', '.join(left)}. Продолжи: {again(workspace)}"]
