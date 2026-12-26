"""Разобранная карточка мелкой правки для тестов: погружение отмечено, задевает только код и тесты."""
import json
from pathlib import Path

from checks_core import CARD_FIELDS, EXCEPTIONS, SECTIONS
from tracking import CODE, DIVE, DONE, FOUND, HEADERS, JUDGE, KIND, LEVELS, OPEN, RESEARCH, TASK_DIVE, TESTS, UNTOUCHED, table


def filled_card(**fields):
    values = {**{field: "заполнено" for field in CARD_FIELDS}, EXCEPTIONS: "нет", "Решения человека": "владелец подтвердил, 2026-12-25"}
    values.update(fields)
    results = {KIND: "таск: результат один", JUDGE: "похожего нет"}
    dive = [[name, DONE, results.get(name, "проверено"), "https://docs.example.test" if name == RESEARCH else "main.py"] for name in TASK_DIVE]
    levels = [[name, OPEN, "нужно", "—"] if name in {CODE, TESTS} else [name, UNTOUCHED, "проверено", "—"] for name in SECTIONS]
    lines = "\n".join(f"- {field}: {value}" for field, value in values.items())
    return f"{lines}\n\n## {DIVE}\n\n{table(HEADERS[DIVE], dive)}\n\n## {FOUND}\n\n{table(HEADERS[FOUND], [])}\n\n## {LEVELS}\n\n{table(HEADERS[LEVELS], levels)}\n"


def pass_ask(workspace):
    """Разбор уже проверен: записывает то же доказательство, что оставляет next --stage ask."""
    path = Path(workspace) / "runs" / "ask.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"stage": "ask", "passed": True}), encoding="utf-8")
