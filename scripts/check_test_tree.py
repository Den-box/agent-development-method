#!/usr/bin/env python3
import argparse
import hashlib
import json
from pathlib import Path

CACHE_DIRS = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".venv", "venv", "node_modules"}
# Обычные слова: в такой папке могут лежать и настоящие тесты, поэтому пропуск всегда называется вслух.
BUILD_DIRS = {"bin", "obj", "target", "dist", "build"}
EXCLUDED_DIRS = CACHE_DIRS | BUILD_DIRS


def file_hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def folder_parts(path, relative):
    return relative.parts if path.is_dir() else relative.parts[:-1]


def skipped_build_dirs(root):
    root = Path(root)
    skipped = set()
    for path in root.rglob("*"):
        if path.is_dir() and path.name in BUILD_DIRS:
            relative = path.relative_to(root)
            if not any(part in EXCLUDED_DIRS for part in relative.parts[:-1]):
                skipped.add(relative.as_posix())
    return sorted(skipped)


def tree_hashes(root, manifest=None):
    root = Path(root)
    if not root.is_dir():
        raise ValueError(f"Каталог не найден: {root}")
    manifest_resolved = Path(manifest).resolve() if manifest else None
    result = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if any(part in EXCLUDED_DIRS for part in folder_parts(path, relative)):
            continue
        if path.is_symlink():
            raise ValueError(f"Символические ссылки в дереве проверок не поддерживаются: {path}")
        if path.is_file() and path.resolve() != manifest_resolved:
            result[relative.as_posix()] = file_hash(path)
    return result


def write_snapshot(root, manifest):
    manifest = Path(manifest)
    data = {"version": 1, "files": tree_hashes(root, manifest), "skipped": skipped_build_dirs(root)}
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return len(data["files"])


def compare_snapshot(root, manifest):
    saved_path = Path(manifest)
    data = json.loads(saved_path.read_text(encoding="utf-8"))
    if data.get("version") != 1 or not isinstance(data.get("files"), dict):
        raise ValueError("Некорректный формат манифеста")
    saved = data["files"]
    current = tree_hashes(root, saved_path)
    return {
        "added": sorted(set(current) - set(saved)),
        "removed": sorted(set(saved) - set(current)),
        "changed": sorted(path for path in set(saved) & set(current) if saved[path] != current[path]),
    }


def print_skipped(root):
    skipped = skipped_build_dirs(root)
    if skipped:
        print(f"Не под охраной, похоже на папки сборки: {', '.join(skipped)}")
        print("Если там лежат тесты, переименуй папку: подмену в ней сторож не увидит")


def main():
    parser = argparse.ArgumentParser(description="Создаёт и проверяет манифест дерева приёмочных тестов")
    parser.add_argument("action", choices=("snapshot", "check"))
    parser.add_argument("root", type=Path)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "snapshot":
            count = write_snapshot(args.root, args.manifest)
            print(f"Манифест создан: {count} файлов")
            print_skipped(args.root)
            return 0
        differences = compare_snapshot(args.root, args.manifest)
        print_skipped(args.root)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"Ошибка проверки дерева: {error}")
        return 2
    if any(differences.values()):
        for kind in ("added", "removed", "changed"):
            for path in differences[kind]:
                print(f"{kind}: {path}")
        return 1
    print("Дерево приёмочных тестов не изменилось")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
