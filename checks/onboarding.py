"""Этапы подключения: команда подсказывает, что сказать человеку, и помнит, что пройдено и что пропущено."""
import json
import re
from datetime import date
from pathlib import Path

from checks_core import conflict_cards, conflict_texts, load_json, project_root

INIT = Path(__file__).resolve().parents[1] / "pipelines" / "init.md"
# Имя этапа → место в init.md, под которым лежит готовый текст для человека. Сами тексты и цена пропуска живут там.
STAGES = {
    "пароли": None,
    "чтение проекта": "**Перед чтением проекта**",
    "документы": "### Блок 1.",
    "команда и процесс": "### Блок 2.",
    "где всё работает": "### Блок 3.",
    "права": "### Блок 4.",
    "где хранить записи": "### Блок 5.",
    "качество": "### Что система выдерживает",
}
SKIPPED = "Пропущен этап подключения"
WORK = {
    "пароли": "О нём человеку уже сказало знакомство, он ответил «да». Проверь пути из просьбы по шагу 0 и покажи находки. До этого не открывай ни одного файла проекта, даже README и AGENTS.md.",
    "чтение проекта": "Получил «да» — шаги 1–3 из pipelines/init.md и файл environment.md.",
    "качество": "Получил «да» — работай по skills/nfr/SKILL.md, «Порядок для всей системы».",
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
    if not STAGES[name]:
        return ""
    lines = INIT.read_text(encoding="utf-8").split(STAGES[name], 1)[1].splitlines()[1:]
    start = next(index for index, line in enumerate(lines) if line.startswith(">"))
    quote = []
    for line in lines[start:]:
        if not line.startswith(">"):
            break
        quote.append(line[1:].strip())
    return "\n".join(quote)


def price(name):
    """Чем обойдётся пропуск: последняя колонка таблицы этапов."""
    number = list(STAGES).index(name) + 1
    row = next(line for line in INIT.read_text(encoding="utf-8").splitlines() if line.startswith(f"| {number}. "))
    return row.strip().strip("|").split("|")[-1].strip()


def again(workspace, flags=""):
    return f"python3 checks/run.py stage {workspace}{flags}"


def show(workspace):
    name = current(workspace)
    if not name:
        return "Все этапы подключения пройдены или пропущены. Дальше — шаги 7–9 из pipelines/init.md: карточки, AGENTS.md проекта, проверка и отчёт"
    number = list(STAGES).index(name) + 1
    lines = [f"Этап {number} из {len(STAGES)}: {name}"]
    if words_for(name):
        lines += ["Скажи человеку, подставив своё вместо <…>. Что это даст и что этап можно пропустить — не выбрасывай:", "", words_for(name), ""]
    if name in WORK:
        lines.append(WORK[name])
    lines += [
        "Человек ответил и записи сделаны:", again(workspace, " --done '<что узнал или сделал>'"),
        "Человек отказался от этапа:", again(workspace, " --skip '<его слова>' --who '<кто>' --until <ГГГГ-ММ-ДД, когда вернуться>"),
    ]
    return "\n".join(lines)


def save(workspace, item):
    items = load_json(path_of(workspace), [])
    path_of(workspace).write_text(json.dumps([*items, item], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def finish(workspace, result):
    name = current(workspace)
    if not name:
        return show(workspace)
    if not result.strip() or result.strip().startswith("<"):
        raise ValueError("--done без результата: напиши, что узнал или сделал")
    problems = unfinished(workspace, name)
    if problems:
        raise ValueError(f"этап «{name}» ещё не закончен: " + "; ".join(problems))
    close_card(workspace, name)
    save(workspace, {"name": name, "status": "пройден", "result": result.strip(), "date": date.today().isoformat()})
    return f"Этап «{name}» записан.\n\n{show(workspace)}"


def unfinished(workspace, name):
    """Что должно лежать в записях, чтобы этап считался пройденным."""
    project = project_root(workspace)
    if name == "чтение проекта" and not (project / "environment.md").is_file():
        return [f"нет {project / 'environment.md'} с командами, которые сработали"]
    if name == "качество":
        from checks_core import quality_run

        run = quality_run(workspace)
        if run is None:
            return [f"нет {project / 'nfr.md'}"]
        return run[0] + [f"вопрос {item} человеку не задан" for item in not_asked(project)]
    return []


def not_asked(project):
    """Вопрос задан, если у ответа есть дата: ответили или «спросил, ждёт»."""
    from check_nfr import QUESTIONS, tables

    rows = tables((Path(project) / "nfr.md").read_text(encoding="utf-8")).get(QUESTIONS, [])
    return [row[0] for row in rows if len(row) == 4 and "<" not in row[0] and not re.search(r"\d{4}-\d{2}-\d{2}", row[3])]


def skip(workspace, words, who, until):
    name = current(workspace)
    if not name:
        return show(workspace)
    if not words.strip() or words.strip().startswith("<") or not (who or "").strip():
        raise ValueError("пропуск решает человек: нужны его слова в --skip и имя в --who")
    try:
        date.fromisoformat(until or "")
    except ValueError:
        raise ValueError("--until — дата ГГГГ-ММ-ДД, когда вернуться. Не назвал — предложи свою и скажи ему") from None
    project = project_root(workspace)
    path = project / "conflicts.md"
    text = path.read_text(encoding="utf-8") if path.is_file() else "# Реестр противоречий и дыр\n"
    numbers = [int(heading.split(".", 1)[0][2:]) for body in conflict_texts(workspace) for heading, _ in conflict_cards(body)]
    number = max(numbers, default=0) + 1
    today = date.today().isoformat()
    text = text.rstrip() + (
        f"\n\n## К-{number}. {SKIPPED}: {name}\n\nЧем обойдётся: {price(name)}\n\nТип: дыра\n"
        f"Критичность: {'критические данные' if name == 'пароли' else 'обычная'}\nДата открытия: {today}\nВладелец: {who}\n"
        f"Следующий шаг: вернуться к этапу\nЧем закрыть: вернуться к этапу «{name}»\nСрок: {until}\nСтатус: открыт\nРешение: записать, «{words.strip()}», {who}, {today}\n"
    )
    path.write_text(text, encoding="utf-8")
    save(workspace, {"name": name, "status": "пропущен", "result": words.strip(), "who": who, "date": today, "card": f"К-{number}"})
    return f"Этап «{name}» пропущен, карточка К-{number} заведена. Скажи человеку одной фразой, чем это обойдётся: {price(name)}. Не уговаривай.\n\n{show(workspace)}"


def back(workspace, name):
    """Вернуться к пропущенному этапу: он снова становится текущим, карточка закроется, когда этап пройден."""
    items = load_json(path_of(workspace), [])
    if name not in {item["name"] for item in skipped(workspace)}:
        names = ", ".join(item["name"] for item in skipped(workspace)) or "таких нет"
        raise ValueError(f"этап «{name}» не пропускали. Пропущенные: {names}")
    kept = [item for item in items if item["name"] != name]
    path_of(workspace).write_text(json.dumps(kept, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return show(workspace)


def close_card(workspace, name):
    """Этап прошли после пропуска: его открытый вопрос закрыт."""
    path = project_root(workspace) / "conflicts.md"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    for heading, body in conflict_cards(text):
        if heading.endswith(f"{SKIPPED}: {name}") and re.search(r"(?m)^Статус:\s*открыт", body):
            closed = re.sub(r"(?m)^Статус:.*$", "Статус: разрешён", body, count=1)
            closed = re.sub(r"(?m)^(Решение:.*)$", rf"\1. Этап пройден {date.today().isoformat()}", closed, count=1)
            path.write_text(text.replace(body, closed, 1), encoding="utf-8")
            return


def skipped(workspace):
    return [item for item in load_json(path_of(workspace), []) if item["status"] == "пропущен"]


def check_stages(workspace):
    name = current(workspace)
    if not name:
        return []
    left = [item for item in STAGES if item not in passed(workspace)]
    return [f"Этапы не пройдены и не пропущены: {', '.join(left)}. Продолжи: {again(workspace)}"]
