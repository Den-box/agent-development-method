import json
import re
import shlex
import subprocess
from pathlib import Path

from checks_core import ABOUT, AGREEMENT_FIELDS, SECTIONS, agreements, conflict_cards, conflict_texts, load_json, missing_documents, project_root, project_sections, quality_run, run_checks, section_mark, task_exceptions
from events import ask_to_record, show as show_events
from onboarding import begin, not_done, show, skipped
from owners import nobody_reviews
from security import check_security
from tracking import add_tables, epic_of, find_row, is_epic, layers_report, new_card, next_mark, on_stage, one_line, row_title, set_row, small

STAGES = ("init", "after-a", "after-e", "package")
ASK = "ask"
STEP_FOR_STAGE = {"init": "0", "after-a": "A", "after-e": "E", "package": "Z"}
FORBIDDEN_UNTIL = {
    "ask": "человеку о задаче ещё не пиши",
    "init": "проект не подключён, задачи не заводи",
    "after-a": "тесты и код не пиши",
    "after-e": "на ревью не отдавай",
    "J": "итог не собирай, ревью не записано",
    "package": "не говори «готово» и «можно отдавать», назови, что осталось",
}


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def scaffold(workspace):
    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    defaults = {
        "request.txt": "",
        "requirements.json": [],
        "evidence.json": {"change_type": "new", "red": []},
        "impact.json": {"answers": [], "files": []},
        "steps.json": [{"step": step, "status": "pending"} for step in ("0", "A", "B", "V", "G", "D", "E", "J", "Z")],
        "mode.json": {"mode": "closed", "work_mode": ""},
        "environment.json": {"commands": []},
        "storage.json": {"remote": ""},
        "orchestration.json": {"stage": "init", "commits": []},
        "conflicts.md": "# Дыры\n",
    }
    for name, value in defaults.items():
        path = workspace / name
        if not path.exists():
            if isinstance(value, str):
                path.write_text(value, encoding="utf-8")
            else:
                write_json(path, value)
    (workspace / "tests").mkdir(exist_ok=True)
    (workspace / "runs").mkdir(exist_ok=True)
    return workspace


def is_init(workspace):
    return Path(workspace).name == "init"


def project_connected(workspace):
    result = load_json(project_root(workspace) / "tasks" / "init" / "runs" / "init.json", {})
    return bool(result.get("passed"))


def start_task(workspace, title=None, request=None, epic=None):
    """Заводит задачу целиком или не создаёт ничего: папка без карточки задачей не считается."""
    workspace = Path(workspace)
    if is_init(workspace):
        scaffold(workspace)
        begin(workspace)
        return workspace
    if workspace.parent.name != "tasks":
        raise ValueError("Задача не заведена: путь должен быть вида projects/<проект>/tasks/<задача>/")
    if not project_connected(workspace):
        init = project_root(workspace) / "tasks" / "init"
        raise ValueError(
            "Задача не заведена: проект не подключён. Обязательно сначала подключение по pipelines/init.md, его проверка:\n"
            + command("next", init, "init")
        )
    project = project_root(workspace)
    epic = epic_of(workspace, epic)
    card = workspace / "task.md"
    request_path = workspace / "request.txt"
    saved_request = request_path.read_text(encoding="utf-8").strip() if request_path.is_file() else ""
    listed = find_row(project, workspace.name)
    title = one_line(title or "") or (row_title(listed) if epic else "")
    request = (request or "").strip() or (f"{title}." if epic else "")
    missing = []
    if not title and not (card.is_file() and listed):
        missing.append("--title")
    if not request and not saved_request:
        missing.append("--request")
    if missing:
        raise ValueError(f"Задача не заведена: нет {' и '.join(missing)}. Нужны название и слова человека дословно")
    fresh = not card.is_file()
    scaffold(workspace)
    if not saved_request:
        request_path.write_text(request + "\n", encoding="utf-8")
    if fresh:
        card.write_text(new_card(workspace.name, title, epic), encoding="utf-8")
    if not is_epic(workspace):
        add_tables(workspace, epic)
    if not listed or (epic and fresh):
        set_row(project, workspace.name, title=title, status="анализ", who="агент", action="проверить запуском" if epic else "посмотреть проект")
    if epic and fresh:
        set_row(project, epic, status="разработка", who="агент", action=f"часть «{title}»")
    return workspace


def rules(workspace):
    """Договорённости согласованы один раз, поэтому их повторяют команды, после которых агент действует: новая сессия их не помнит."""
    found = agreements(workspace)
    path = project_root(workspace) / "AGENTS.md"
    if not found:
        return f"Договорённости с человеком не записаны. Прочитай права агента в {path}, если они там есть, и запиши раздел «Договорённости» по templates/project-AGENTS.md. До этого не отправляй код, не меняй стенд и production"
    lines = ["Договорённости с человеком действуют и сейчас:"]
    lines += [f"- {field}: {found.get(field, 'НЕ ЗАПИСАНО — спроси человека')}" for field in AGREEMENT_FIELDS]
    lines.append("Чего нет в списке: нельзя отменить, выходит за этот компьютер или сделано не тобой — сначала спроси")
    exceptions = task_exceptions(workspace)
    if exceptions:
        lines.append(f"Исключение только для этой задачи: {exceptions}. Перед таким действием повтори его человеку")
    return "\n".join(lines)


def project_map(workspace):
    """Карта одиннадцати разделов: человек может попросить её в любой момент."""
    path = project_root(workspace) / "AGENTS.md"
    # Строка со старым названием — не этот раздел: её пометку не показываем как настоящую.
    found = {number: columns for number, columns in project_sections(workspace).items() if columns[0] == f"{number}. {SECTIONS[number - 1]}"}
    if not found:
        return f"Карты проекта ещё нет: в {path} нет раздела «Карта проекта» с одиннадцатью разделами методики. Скажи об этом человеку и заполни карту по pipelines/init.md"
    lines = [
        connected_as(workspace),
        "",
        "Карта проекта — всё, что нужно продукту от идеи до сопровождения, и что из этого есть у вас.",
        "Пометки: «есть»; «частично» — есть не всё; «открытый вопрос» — нет или не знаем; «не нужно» — и почему.",
        "",
    ]
    waiting = []
    missing = missing_documents(workspace)
    for number, name in enumerate(SECTIONS, 1):
        mark = section_mark(found[number])[0] if number in found else None
        lines.append(f"{number}. {name} — {ABOUT[number - 1]}: {found[number][-1] if mark else 'НЕ ЗАПОЛНЕНО — проверь и поставь пометку'}" + (f". Файла {missing[number]} в папке проекта нет — проверь источник" if number in missing else ""))
        if mark in {None, "открытый вопрос", "частично"}:
            waiting.append(name)
    lines.append(f"Чего не хватает: {', '.join(waiting)}" if waiting else "Открытых вопросов в разделах нет")
    quality = quality_run(workspace)
    if quality is None:
        lines += ["", "Что система выдерживает: не проверяли"]
    else:
        lines += ["", "Что система выдерживает (8 групп, 37 признаков):", *quality[1]]
        if quality[0]:
            lines.append(f"Прогон по качеству не закончен, замечаний {len(quality[0])}: python3 skills/nfr/scripts/check_nfr.py {project_root(workspace) / 'nfr.md'}")
    lines += ["", *recorded(workspace)]
    lines.append(f"Для тебя, человеку не показывай: покажи отчёт целиком, не сокращай и не пересказывай. Пометка устарела — сначала поправь её в {path}, раздел «Карта проекта»")
    return "\n".join(lines)


def connected_as(workspace):
    """Как называть проект: пропущенное звучит всегда, иначе неполное подключение выглядит полным."""
    missed = [item["name"] for item in skipped(project_root(workspace) / "tasks" / "init")]
    state = "Проект подключён" if project_connected(workspace) else "Проект ещё не подключён: проверка подключения не пройдена"
    if not missed:
        return state
    return "\n".join([f"{state}, пропущено: {', '.join(missed)}. Чем это обходится:", *not_done(missed)])


# Что человек найдёт в записях, его словами.
RECORDS = {
    "business-analysis.md": "зачем продукт, для кого и какая польза",
    "vision.md": "цели и границы на одной странице",
    "product.md": "кто пользуется и какие есть сценарии",
    "design.md": "экраны и их состояния",
    "spec.md": "правила, данные и что система должна выдерживать",
    "contract.md": "что система принимает и что отвечает",
    "architecture.md": "как всё устроено",
    "testing.md": "что проверяют тесты и как их запускать",
    "environment.md": "команды, которые точно работают",
    "runbook.md": "как выкатить и вернуть назад, как узнать о сбое, кто чинит",
    "layers.md": "сверка: каждый сценарий от цели до тестов",
    "nfr.md": "ход проверки по 37 признакам",
    "conflicts.md": "открытые вопросы",
}


def recorded(workspace):
    """Что записано, что пропущено и какими словами это вызвать."""
    project = project_root(workspace)
    lines = [f"Что записано (папка {project}):"]
    cards = [body for text in conflict_texts(project / "tasks" / "init") for _, body in conflict_cards(text)]
    waiting = [body for body in cards if re.search(r"(?m)^Статус:\s*открыт", body)]
    disputes = sum(bool(re.search(r"(?mi)^Тип:\s*противоречие", body)) for body in waiting)
    opened = f", сейчас {len(waiting)}" + (f", из них не сходится между собой: {disputes}" if disputes else "")
    for name, about in RECORDS.items():
        if (project / name).is_file():
            lines.append(f"- {name} — {about}" + (opened if name == "conflicts.md" else ""))
    absent = [about for name, about in RECORDS.items() if not (project / name).is_file()]
    if absent:
        lines += ["Ещё не записано:", *(f"- {about}" for about in absent)]
    missed = skipped(project / "tasks" / "init")
    lines += ["", "Как это вызвать — скажите агенту:", "- «покажи карту» — этот отчёт", "- «покажи открытые вопросы» — весь список", "- «покажи задачи» — что в работе и кого ждём"]
    lines += [f"- «вернёмся к этапу: {item['name']}» — продолжить с пропущенного места" for item in missed]
    return lines


def command(name, workspace, stage=None, repo=None, base=None):
    parts = ["python3 checks/run.py", name, shlex.quote(str(workspace))]
    if name == "record-step":
        parts += ["J", shlex.quote(str(Path(workspace) / "review.md"))]
    if stage:
        parts += ["--stage", stage]
    if name != "holes" and stage != ASK:
        parts += ["--repo", shlex.quote(str(repo)) if repo else "<репозиторий>"]
        if stage != "init":
            parts += ["--base", shlex.quote(str(base)) if base else "<SHA>"]
    return " ".join(parts)


def next_action(workspace, done, repo=None, base=None):
    """Следующий обязательный шаг после выполненного: его печатают команды, чтобы порядок не держался на памяти."""
    if is_init(workspace):
        if done == "init":
            task = Path(workspace).parent / "<задача>"
            return f"Дальше обязательно: покажи отчёт «вы здесь» — его печатает checks/run.py map. Каждая задача, даже мелкий баг, начинается с карточки:\npython3 checks/run.py start {task} --title '<название>' --request '<слова человека дословно>'"
        if done == "start":
            return "Дальше обязательно — этапы подключения по одному, эту команду повторяй после каждого:\n\n" + show(workspace)
        return "Дальше обязательно: заверши подключение по pipelines/init.md и проверь его:\n" + command("next", workspace, "init", repo)
    if done == "start":
        return "Дальше обязательно: прочитай открытые вопросы проекта. Человеку потом назови только те, что касаются этой задачи:\n" + command("holes", workspace)
    if done in {"holes", "mark"}:
        # Отметка на поздних этапах не возвращает к разбору: дальше ведёт сам этап.
        if step_done(workspace, "A"):
            return ""
        return next_mark(workspace) or "Разбор записан. Дальше обязательно: проверь его, до ответа «Проверки пройдены» человеку о задаче не пиши:\n" + command("next", workspace, ASK)
    if done == ASK:
        confirm = "Запусти, до ответа «Проверки пройдены» тесты и код не пиши:\n" + command("next", workspace, "after-a", repo, base)
        if small(workspace):
            return "Дальше обязательно: скажи человеку одним коротким сообщением, что нашёл и «Готово, когда» (текст — pipelines/change.md, А8), и заполни карточку. Есть вопрос — дождись ответа, нет — продолжай. " + confirm
        return (
            "Дальше обязательно: напиши человеку по уровням, что нашёл, и задай вопросы (текст — pipelines/change.md, А6). Дождись ответов.\n"
            "Получил ответы — покажи «Готово, когда» (А7) и отметь, что ждёшь «да»:\n"
            f"python3 checks/run.py status {shlex.quote(str(workspace))} 'ждёт «да»' --who '<кто>' --next 'подтвердить «Готово, когда»'\n"
            "Получил «да» — запиши в карточку, кто и когда его сказал, и закрой уровни до кода командой mark --result --where. " + confirm
        )
    if done == "after-a":
        return "Теперь можно писать тесты, потом код. После кода обязательно:\n" + command("next", workspace, "after-e", repo, base)
    if done == "after-e":
        return "Дальше обязательно: ревью отдельной сессией по skills/review-and-accept/SKILL.md, отчёт с таблицей безопасности в review.md, затем:\n" + command("record-step", workspace, None, repo, base)
    if done == "J":
        question = ask_to_record(workspace)
        return (f"Дальше обязательно: {question}\nПотом" if question else "Дальше обязательно:") + " оформи package.md и запусти:\n" + command("next", workspace, "package", repo, base)
    if done == "package":
        alone = "\nКод в проекте никто не смотрит, скажи и это: «Ваш код никто не смотрит, решение о слиянии только за вами»." if nobody_reviews(workspace) else ""
        return f"Скажи человеку, что готово, что изменилось на карте проекта и что не проверено (текст — pipelines/change.md, шаг З).{alone}\nЗадачу можно отдавать разработчику. Перед слиянием или выкаткой обязательно:\n" + command("merge-gate", workspace, None, repo, base)
    return ""


def step_done(workspace, step_id):
    steps = load_json(Path(workspace) / "steps.json", []) or []
    return any(step.get("step") == step_id and step.get("status") == "done" for step in steps)


def stop_action(workspace, stage, repo=None, base=None):
    again = command("record-step", workspace, None, repo, base) if stage == "J" else command("next", workspace, stage, repo, base)
    return f"Стоп: {FORBIDDEN_UNTIL[stage]}. Исправь названное выше и повтори:\n" + again


def next_stage(workspace, stage, repo=None, base=None, skip=None, attempt=1, approved_by=None, approved_at=None, skip_reason=None, history=False, who="человек"):
    workspace = Path(workspace)
    result = run_checks(workspace, stage, repo, base, history=history, skip=skip, attempt=attempt, approved_by=approved_by, approved_at=approved_at, skip_reason=skip_reason)
    # Список событий агент видит и при отказе: по нему он закрывает пустое.
    events = [show_events(workspace)] if stage == ASK and (workspace / "task.md").is_file() else []
    result["notes"] = [text for text in events if text]
    if not result["passed"]:
        return result
    evidence = workspace / "runs" / f"{result['stage']}.json"
    write_json(evidence, {name: value for name, value in result.items() if name != "notes"})
    result["notes"] += on_stage(workspace, stage, who)
    if stage == ASK:
        result["notes"] += layers_report(workspace)
        return result
    steps_path = workspace / "steps.json"
    steps = json.loads(steps_path.read_text(encoding="utf-8"))
    current_step = STEP_FOR_STAGE[stage]
    for step in steps:
        if step.get("step") == current_step:
            step["status"] = "done"
            step["evidence"] = str(evidence.relative_to(workspace))
            step["exit_code"] = 0
            step["command"] = f"checks/run.py next --stage {stage}"
            if repo and base:
                step["sha"] = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], encoding="utf-8", errors="replace").strip()
    write_json(steps_path, steps)
    orchestration_path = workspace / "orchestration.json"
    orchestration = json.loads(orchestration_path.read_text(encoding="utf-8"))
    if repo and base:
        commits = subprocess.check_output(["git", "-C", str(repo), "rev-list", "--ancestry-path", f"{base}..HEAD"], encoding="utf-8", errors="replace").splitlines()
        for sha in commits:
            if sha not in orchestration["commits"]:
                orchestration["commits"].append(sha)
    current = STAGES.index(stage)
    orchestration["stage"] = STAGES[min(current + 1, len(STAGES) - 1)]
    write_json(orchestration_path, orchestration)
    return result


def record_step(workspace, step_id, evidence, repo=None, base=None):
    workspace = Path(workspace).resolve()
    evidence_path = Path(evidence).resolve()
    if not evidence_path.is_file() or evidence_path.stat().st_size == 0:
        raise ValueError(f"Файл доказательства не найден или пуст: {evidence_path}")
    try:
        relative = evidence_path.relative_to(workspace)
    except ValueError as error:
        raise ValueError("Доказательство должно находиться внутри рабочей папки") from error
    head = None
    if step_id == "J":
        if not repo:
            raise ValueError("Для ревью нужен repo и сверка с HEAD")
        head = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], encoding="utf-8", errors="replace").strip()
        first_line = evidence_path.read_text(encoding="utf-8").splitlines()[0]
        match = re.search(r"\b[0-9a-f]{7,40}\b", first_line)
        if not match or not head.startswith(match.group(0)):
            raise ValueError("Первая строка ревью должна содержать коммит HEAD")
        if errors := check_security(workspace, repo, base):
            raise ValueError("отчёт ревью неполный.\n" + "\n".join(errors))
    steps_path = workspace / "steps.json"
    steps = json.loads(steps_path.read_text(encoding="utf-8"))
    for step in steps:
        if step.get("step") == step_id:
            step["status"] = "done"
            step["evidence"] = str(relative)
            step["command"] = "independent-review"
            if repo and base:
                step["sha"] = head or subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], encoding="utf-8", errors="replace").strip()
            break
    else:
        raise ValueError(f"Неизвестный шаг: {step_id}")
    write_json(steps_path, steps)
    on_stage(workspace, step_id)


def record_holes(workspace):
    workspace = Path(workspace)
    text = summary(workspace)
    runs = workspace / "runs"
    runs.mkdir(exist_ok=True)
    (runs / "holes.txt").write_text(text + "\n", encoding="utf-8")
    steps_path = workspace / "steps.json"
    steps = json.loads(steps_path.read_text(encoding="utf-8"))
    for step in steps:
        if step.get("step") == "0":
            step["status"] = "done"
            step["evidence"] = "runs/holes.txt"
            step["exit_code"] = 0
    write_json(steps_path, steps)
    return text


def summary(workspace):
    groups = {}
    for text in conflict_texts(workspace):
        for heading, body in conflict_cards(text):
            match = re.match(r"(К-\d+)\. (.+)", heading)
            fields = {field: (re.search(rf"(?m)^{field}:\s*(.+)$", body).group(1) if re.search(rf"(?m)^{field}:\s*(.+)$", body) else "") for field in ("Тип", "Критичность", "Дата открытия", "Владелец", "Следующий шаг", "Срок", "Статус", "Решение")}
            if fields["Статус"] in {"разрешён", "принят как факт"}:
                continue
            owner = fields["Владелец"] or "не назначен"
            groups.setdefault(owner, []).append((match.group(1), match.group(2), fields))
    lines = []
    for owner, items in sorted(groups.items()):
        lines.append(f"{owner}:")
        for identifier, title, fields in items:
            lines.append(f"- {identifier} {title} — {fields['Следующий шаг']}")
    return "\n".join(lines) if lines else "Открытых дыр нет"
