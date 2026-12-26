"""Разобранная карточка мелкой правки для тестов: погружение отмечено, задевает только код и тесты."""
import json
from pathlib import Path

from checks_core import CARD_FIELDS, CHANGES, EXCEPTIONS, SECTIONS
from security import CHECKLIST, HEADING
from tracking import CODE, DIVE, DONE, EVENTS, FOUND, HEADERS, JUDGE, KIND, LEVELS, OPEN, RESEARCH, TASK_DIVE, TESTS, UNTOUCHED, table


def filled_card(**fields):
    values = {**{field: "заполнено" for field in CARD_FIELDS}, EXCEPTIONS: "нет", "Решения человека": "владелец подтвердил, 2026-12-25", CHANGES: "ФТ-1. Проверка"}
    values.update(fields)
    results = {KIND: "таск: результат один", JUDGE: "похожего нет"}
    dive = [[name, DONE, results.get(name, "проверено"), "https://docs.example.test" if name == RESEARCH else "main.py"] for name in TASK_DIVE]
    levels = [[name, OPEN, "нужно", "—"] if name in {CODE, TESTS} else [name, UNTOUCHED, "проверено", "—"] for name in SECTIONS]
    events = [["ФТ-1. Проверка", f"С{number}", "не подходит", "проверено", "—"] for number in range(1, 14)]
    lines = "\n".join(f"- {field}: {value}" for field, value in values.items())
    return f"{lines}\n\n## {DIVE}\n\n{table(HEADERS[DIVE], dive)}\n\n## {FOUND}\n\n{table(HEADERS[FOUND], [])}\n\n## {LEVELS}\n\n{table(HEADERS[LEVELS], levels)}\n\n## {EVENTS}\n\n{table(HEADERS[EVENTS], events)}\n"


def pass_ask(workspace):
    """Разбор уже проверен: записывает то же доказательство, что оставляет next --stage ask."""
    path = Path(workspace) / "runs" / "ask.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"stage": "ask", "passed": True}), encoding="utf-8")


def review_text(head, answer="пройдено", place="main.py:1"):
    """Отчёт ревью на коммите head с заполненной таблицей безопасности."""
    rows = [[str(number), name, answer, place] for number, name in enumerate(CHECKLIST, 1)]
    return f"{head} — независимая проверка\n\n## {HEADING}\n\n{table(('№', 'Проверка', 'Ответ', 'Где видно или почему'), rows)}\n"
