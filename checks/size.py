"""Размер проекта по списку файлов: сколько всего и из каких частей. Содержимое не печатает и не показывает модели."""
import os
import subprocess
from pathlib import Path

from checks_core import OFFICE_SUFFIXES, SENSITIVE_EXCLUDED_DIRS, UNREADABLE_SUFFIXES
from check_test_tree import BUILD_DIRS

CODE = set(
    ".py .pyi .js .jsx .mjs .cjs .ts .tsx .vue .svelte .java .kt .kts .scala .groovy .go .rs .rb .php .cs .fs .vb .c .h .cc .cpp .hpp .m .mm .swift .dart "
    ".ex .exs .erl .clj .hs .lua .pl .r .jl .sql .sh .bash .ps1 .html .css .scss .sass .less .proto .graphql .tf .1c .bsl".split()
)
DOCUMENTS = {".md", ".mdx", ".rst", ".adoc", ".txt"} | OFFICE_SUFFIXES | UNREADABLE_SUFFIXES
# Сборка, сгенерированное и чужие библиотеки, которые попали в git: в счёт не идут, но названы отдельной строкой.
FOREIGN_DIRS = BUILD_DIRS | {"vendor", "vendors", "third_party", "third-party", "external", "out", "generated", "__generated__", "gen", "coverage", "bower_components", "Pods", ".next", ".nuxt"}
FOREIGN_FILES = (".min.js", ".min.css", ".map", ".lock", "package-lock.json", "pnpm-lock.yaml", "go.sum", "_pb2.py", "_pb2_grpc.py", ".pb.go", ".g.dart", ".freezed.dart", ".designer.cs", ".g.cs")
# Папки, которые есть почти в каждом проекте, но сами по себе не его часть.
SERVICE_DIRS = {"test", "tests", "__tests__", "spec", "specs", "e2e", "testing", "fixtures", "docs", "doc", "migrations", "alembic", "scripts", "tools", "ci", "examples", "config", "configs", "assets", "static", "public"}
MANIFESTS = {
    "package.json", "pyproject.toml", "setup.py", "requirements.txt", "go.mod", "Cargo.toml", "pom.xml", "build.gradle", "build.gradle.kts", "composer.json",
    "Gemfile", "mix.exs", "pubspec.yaml", "Package.swift", "CMakeLists.txt", "Dockerfile",
}
PROJECT_FILES = (".csproj", ".fsproj", ".vbproj")


def listed(root):
    """Файлы под git, а без git — всё, кроме папок библиотек и кеша."""
    if root.is_file():
        return [Path(root.name)]
    result = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True)
    if result.returncode == 0 and result.stdout:
        return [Path(os.fsdecode(name)) for name in result.stdout.split(b"\0") if name and (root / os.fsdecode(name)).is_file()]
    return [path.relative_to(root) for path in sorted(root.rglob("*")) if path.is_file()]


def foreign(path):
    """Папка или файл, похожие на сборку, сгенерированный код или чужую библиотеку."""
    for index, name in enumerate(path.parts[:-1]):
        if name in FOREIGN_DIRS:
            return "/".join(path.parts[: index + 1]) + "/"
    return "отдельные файлы" if path.name.endswith(FOREIGN_FILES) else ""


def lines_in(path):
    try:
        return path.read_bytes().count(b"\n")
    except OSError:
        return 0


def service(path):
    return any(part in SERVICE_DIRS or part.startswith(".") for part in path.parts)


def split(name, code):
    """Части одного репозитория: то, что собирается отдельно, а если такое одно — верхние папки с кодом."""
    units = {path.parent for path in code["manifests"] if not service(path.parent)}
    inner = {unit for unit in units if unit.parts and any(unit in path.parents for path in code["lines"])}
    outer = {unit for unit in inner if not any(other in unit.parents for other in inner)}
    if len(outer) > 1 or (outer and Path(".") in units and any(not service(path) and not any(unit in path.parents for unit in outer) for path in code["lines"])):
        return {str(unit): [path for path in code["lines"] if unit in path.parents] for unit in outer} | {
            f"{name}, остальное": [path for path in code["lines"] if not service(path) and not any(unit in path.parents for unit in outer)]
        }
    top = Path(".")
    while True:
        inside = [path for path in code["lines"] if not service(path) and (top == Path(".") or top in path.parents)]
        folders = {top / path.relative_to(top).parts[0] for path in inside if len(path.relative_to(top).parts) > 1}
        if len(folders) == 1 and all(len(path.relative_to(top).parts) > 1 for path in inside):
            top = folders.pop()
            continue
        break
    if len(folders) < 2:
        return {name: list(code["lines"])}
    return {str(folder): [path for path in inside if folder in path.parents] for folder in folders}


def measure(paths):
    files = documents = total = 0
    skipped, parts, missing = {}, {}, []
    roots = [Path(path) for path in paths]
    for root in roots:
        if not root.exists():
            missing.append(str(root))
            continue
        name, base = root.resolve().name, root.parent if root.is_file() else root
        code = {"lines": {}, "manifests": []}
        for path in listed(root):
            if any(part in SENSITIVE_EXCLUDED_DIRS for part in path.parts):
                continue
            strange = foreign(path)
            if strange:
                skipped[strange] = skipped.get(strange, 0) + 1
                continue
            files += 1
            if path.name in MANIFESTS or path.name.endswith(PROJECT_FILES):
                code["manifests"].append(path)
            if path.suffix.lower() in CODE:
                code["lines"][path] = lines_in(base / path)
            elif path.suffix.lower() in DOCUMENTS and path not in code["manifests"]:
                documents += 1
        total += sum(code["lines"].values())
        if not code["lines"]:
            continue
        found = split(name, code)
        for part, inside in found.items():
            if inside:
                label = part if len(roots) == 1 or part.startswith(name) else f"{name}/{part}"
                parts[label] = (len(inside), sum(code["lines"][path] for path in inside))
    return {"files": files, "lines": total, "documents": documents, "parts": parts, "foreign": skipped, "missing": missing}


def number(value, one, few, many):
    tail = "many" if value % 100 in range(11, 15) else {1: "one", 2: "few", 3: "few", 4: "few"}.get(value % 10, "many")
    return f"{value:,} ".replace(",", " ") + {"one": one, "few": few, "many": many}[tail]


def in_parts(count):
    """«в четырёх частях»; одна часть отдельно не называется."""
    words = {2: "двух", 3: "трёх", 4: "четырёх", 5: "пяти", 6: "шести", 7: "семи", 8: "восьми", 9: "девяти", 10: "десяти"}
    return f" в {words.get(count, count)} частях" if count > 1 else ""


def report(paths):
    found = measure(paths)
    if found["missing"]:
        raise ValueError(f"нет таких путей: {', '.join(found['missing'])}")
    parts = sorted(found["parts"].items(), key=lambda item: -item[1][1])
    said = number(found["files"], "файл", "файла", "файлов") + in_parts(len(parts))
    lines = [f"Размер: {said}, {number(found['lines'], 'строка', 'строки', 'строк')} кода, {number(found['documents'], 'документ', 'документа', 'документов')}"]
    lines += ["Части:", *(f"- {name}: {number(count, 'файл', 'файла', 'файлов')} с кодом, {number(size, 'строка', 'строки', 'строк')}" for name, (count, size) in parts)] if parts else ["Кода нет"]
    if found["foreign"]:
        folders = "; ".join(f"{name} — {number(count, 'файл', 'файла', 'файлов')}" for name, count in sorted(found["foreign"].items(), key=lambda item: -item[1]))
        lines.append(f"Похоже на сборку, сгенерированный код или чужие библиотеки, в счёт не вошли, не читай их: {folders}")
    return "\n".join([*lines, "", "В сообщение о подключении подставь:", f"У вас {said}."])
