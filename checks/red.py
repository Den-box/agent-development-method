"""Красный прогон: тест упал на проверке результата или до неё вовсе не дошло."""
import re

# Сборка, импорт, запуск: до проверки результата дело не дошло.
BROKEN = (
    r"ModuleNotFoundError: .+", r"ImportError: .+", r"(?:SyntaxError|IndentationError|TabError)\b.*", r"fixture '[^']+' not found", r"ERROR collecting .+", r"no tests ran\b.*", r"collected 0 items",
    r"Cannot find module .+", r"error TS\d+.*", r"Test suite failed to run", r"No test files? found.*",
    r"COMPILATION ERROR.*", r"error: cannot find symbol", r"Unresolved reference.*", r"(?:ClassNotFoundException|NoClassDefFoundError)\b.*", r"Compilation failed.*",
    r"\[(?:build|setup) failed\]", r"no required module provides package.*", r"error CS\d+.*", r"error\[E\d+\].*", r"could not compile .+",
    r"\bLoadError\b.*", r"uninitialized constant .+", r"Class \"[^\"]+\" not found", r"Call to undefined (?:function|method).*",
    r"command not found.*", r"can't open file .+", r"file or directory not found: .+",
)
# Новое поведение: функции ещё нет, и тест споткнулся об имя. У дефекта такая ошибка может быть самим дефектом.
ABSENT = (r"NameError: .+", r"module '[^']+' has no attribute .+", r"\S+ is not a function", r"ReferenceError: .+")
ADVICE = (
    "Проверяй через то, чем пользуется человек: адрес, команду, экран — тогда тест упадёт по делу. Нужна именно функция — сделай пустую заготовку с тем же именем, "
    "которая возвращает пусто, закоммить её и запусти красный на этом коммите: --base <коммит заготовки>"
)


def why_not_red(run, change_type="new"):
    """Почему прогон не доказывает, что тест что-то проверяет; пусто — доказывает или вид падения не распознан."""
    if run.get("exit_code") == 0:
        return "тест прошёл до правки, значит, нужного он не проверяет"
    for pattern in BROKEN + (ABSENT if change_type == "new" else ()):
        if found := re.search(pattern, run.get("output") or ""):
            return f"упал не на проверке результата, а раньше: «{found.group().strip()[:120]}». {ADVICE}"
    return ""
