#!/usr/bin/env python3
"""Тесты check_ids.py.

Запуск: python3 test_check_ids.py
или:   python3 -m unittest discover -s scripts -p 'test_*.py' -v
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_ids import DEFAULT_PREFIXES, check  # noqa: E402

PREFIXES = DEFAULT_PREFIXES.split(",")

REPORT = """# Бизнес-анализ
- А-1 (решение) Основная группа.
- Ц-1 (решение) Цель.
- М-1 (предложение) Критерий.
- ГР-1 (снято) Прежняя граница.
"""

GOOD_VISION = """- Ключевые пробелы: нет
| А-1 (решение) | Основная группа | §1 |
| Ц-1 (решение) | Цель | §2 |
| М-1 (предложение) | Критерий (см. отчёт) | §2 |
"""

CASES = [
    # (название, отчёт, vision, ожидаемое число ошибок, обязательный фрагмент сообщения)
    ("все ID перенесены", REPORT, GOOD_VISION, 0, None),
    ("ID потерян в vision", REPORT,
     GOOD_VISION.replace("| Ц-1 (решение) | Цель | §2 |\n", ""), 1, "Ц-1 из отчёта"),
    ("ID исключён явно с причиной", REPORT,
     GOOD_VISION.replace("| Ц-1 (решение) | Цель | §2 |\n", "- Не перенесено: Ц-1 — уточняется\n"), 0, None),
    ("ID исключён без причины", REPORT,
     GOOD_VISION.replace("| Ц-1 (решение) | Цель | §2 |\n", "- Не перенесено: Ц-1\n"), 1, "не указана причина"),
    ("два исключения, у второго нет причины", REPORT,
     GOOD_VISION.replace("| Ц-1 (решение) | Цель | §2 |\n", "").replace("| М-1 (предложение) | Критерий (см. отчёт) | §2 |\n", "")
     + "- Не перенесено: Ц-1 — уточняется; М-1\n", 1, "для М-1"),
    ("ID в причине — ссылка, а не исключение", REPORT,
     GOOD_VISION.replace("| Ц-1 (решение) | Цель | §2 |\n", "- Не перенесено: Ц-1 — деталь учтена в М-1\n"), 0, None),
    ("ID в причине должен существовать", REPORT,
     GOOD_VISION.replace("| Ц-1 (решение) | Цель | §2 |\n", "- Не перенесено: Ц-1 — учтено в М-9\n"), 1, "М-9 нет"),
    ("другой статус", REPORT,
     GOOD_VISION.replace("| А-1 (решение)", "| А-1 (подтверждено)"), 1, "статус А-1"),
    ("повторное определение в vision", REPORT,
     GOOD_VISION + "| А-1 (решение) | Повтор | §1 |\n", 1, "повторно"),
    ("повторное определение в отчёте", REPORT + "- А-1 (решение) Ещё раз.\n",
     GOOD_VISION, 1, "повторно"),
    ("нет ссылки на раздел", REPORT,
     GOOD_VISION.replace("| Цель | §2 |", "| Цель | отчёт |"), 1, "нет ссылки"),
    ("ID отсутствует в отчёте", REPORT,
     GOOD_VISION + "| Ц-2 (решение) | Новая цель | §2 |\n", 1, "Ц-2 нет"),
    ("А-1а — ошибка, а не А-1", REPORT,
     GOOD_VISION.replace("| А-1 (решение) | Основная группа | §1 |", "| А-1а (решение) | Группа | §1 |"),
     2, "некорректный идентификатор"),
    ("НФТ-6 не считается ФТ-6", REPORT + "Связано с НФТ-6.\n",
     GOOD_VISION + "См. НФТ-6.\n", 0, None),
    ("опечатка в статусе", REPORT,
     GOOD_VISION.replace("| Ц-1 (решение)", "| Ц-1 (решене)"), 2, "неизвестный статус"),
]


class CheckIdsTest(unittest.TestCase):
    """По одному тесту на случай из CASES."""


def make_test(name, report, vision, expected, fragment):
    def test(self):
        with tempfile.TemporaryDirectory() as d:
            rp, vp = os.path.join(d, "r.md"), os.path.join(d, "v.md")
            with open(rp, "w", encoding="utf-8") as f:
                f.write(report)
            with open(vp, "w", encoding="utf-8") as f:
                f.write(vision)
            # Для проверки левой границы добавляем префикс «ФТ»: «НФТ-6» не должен читаться как «ФТ-6».
            prefixes = PREFIXES + ["ФТ"] if "НФТ" in name else PREFIXES
            errors, _, _ = check(rp, vp, prefixes)
            self.assertEqual(len(errors), expected, "\n".join(errors))
            if fragment is not None:
                self.assertTrue(any(fragment in e for e in errors), "\n".join(errors))
    test.__doc__ = name
    return test


for i, case in enumerate(CASES, 1):
    setattr(CheckIdsTest, f"test_{i:02d}", make_test(*case))


if __name__ == "__main__":
    unittest.main(verbosity=2)
