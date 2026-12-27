#!/usr/bin/env python3
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from red import why_not_red


def sanitize(output, paths):
    for path in paths:
        output = output.replace(str(path), "<скрыто>")
    return output


def run_tests(repo, base_sha, tests, command, change_type=None, result_key="red", evidence=None, reset=False):
    repo = Path(repo).resolve()
    tests = Path(tests).resolve()
    base_sha = subprocess.check_output(["git", "-C", str(repo), "rev-parse", base_sha], encoding="utf-8", errors="replace").strip()
    if not (repo / ".git").exists():
        raise ValueError("repo должен быть git-репозиторием")
    if not tests.is_dir():
        raise ValueError("Каталог тестов не найден")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["git", "-C", str(repo), "worktree", "add", "--detach", tmp, base_sha], check=True, capture_output=True, encoding="utf-8", errors="replace")
        destination = Path(tmp) / "acceptance_tests"
        shutil.copytree(tests, destination)
        result = subprocess.run(command, cwd=tmp, shell=True, capture_output=True, encoding="utf-8", errors="replace")
        subprocess.run(["git", "-C", str(repo), "worktree", "remove", "--force", tmp], capture_output=True, encoding="utf-8", errors="replace")
    evidence = evidence or {"change_type": change_type or "new", "red": [], "green": [], "before": [], "after": []}
    if change_type:
        evidence["change_type"] = change_type
    evidence.setdefault("red", [])
    evidence.setdefault("green", [])
    evidence.setdefault("before", [])
    evidence.setdefault("after", [])
    if reset:
        evidence[result_key] = []
    else:
        evidence[result_key] = [run for run in evidence[result_key] if run.get("command") != command]
    evidence[result_key].append({
        "command": command,
        "exit_code": result.returncode,
        "output": sanitize(result.stdout + result.stderr, [tmp, repo]),
        "recorded_by": "orchestrator",
        "sha": base_sha,
    })
    return evidence


def main():
    parser = argparse.ArgumentParser(description="Execute-only запуск тестов на копии коммита")
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--base", required=True)
    parser.add_argument("--tests", required=True, type=Path)
    parser.add_argument("--command", required=True)
    parser.add_argument("--change-type", choices=("new", "defect", "refactoring", "dependency", "documentation"))
    parser.add_argument("--result", default="red", choices=("red", "green", "before", "after"))
    parser.add_argument("--reset", action="store_true")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        current = json.loads(args.out.read_text(encoding="utf-8")) if args.out.is_file() else None
        evidence = run_tests(args.repo, args.base, args.tests, args.command, args.change_type, args.result, current, reset=args.reset)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Ошибка запуска: {error}")
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for run in evidence[args.result]:
        print(f"exit={run['exit_code']}; sha={run['sha']}; {run['output']}")
    if args.result == "red" and (reason := why_not_red(evidence["red"][-1], evidence.get("change_type", "new"))):
        print(f"Красный НЕ ЗАСЧИТАН: {reason}")
        return 2
    return 0 if evidence[args.result][-1]["exit_code"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
