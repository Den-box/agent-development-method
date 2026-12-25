#!/usr/bin/env python3
import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from checks_core import run_checks
from orchestrator import is_init, next_action, next_stage, project_map, record_holes, record_step, rules, start_task, stop_action

CHECK_NAMES = ("request", "tests", "steps", "sensitive", "invisible", "agents", "conflicts", "impact", "worktree", "environment_init", "storage_init", "work_mode", "code_before_a", "review_head", "package_impact", "project_map", "card", "agreements")


def common(parser):
    parser.add_argument("--repo", type=Path)
    parser.add_argument("--base")
    parser.add_argument("--history", action="store_true")
    parser.add_argument("--skip-check", action="append", default=[], choices=CHECK_NAMES)
    parser.add_argument("--attempt", type=int, default=1, choices=(1, 2, 3))
    parser.add_argument("--approved-by")
    parser.add_argument("--approved-at")
    parser.add_argument("--skip-reason")


def main():
    parser = argparse.ArgumentParser(description="Оркестратор и проверки задачи")
    sub = parser.add_subparsers(dest="command")
    start = sub.add_parser("start")
    start.add_argument("workspace", type=Path)
    start.add_argument("--title", help="название задачи одной строкой")
    start.add_argument("--request", help="слова человека дословно")
    next_parser = sub.add_parser("next")
    next_parser.add_argument("workspace", type=Path)
    next_parser.add_argument("--stage", required=True, choices=("init", "after-a", "after-e", "package"))
    common(next_parser)
    rules_parser = sub.add_parser("rules")
    rules_parser.add_argument("workspace", type=Path)
    map_parser = sub.add_parser("map")
    map_parser.add_argument("workspace", type=Path)
    holes = sub.add_parser("holes")
    holes.add_argument("workspace", type=Path)
    record = sub.add_parser("record-step")
    record.add_argument("workspace", type=Path)
    record.add_argument("step")
    record.add_argument("evidence", type=Path)
    record.add_argument("--repo", type=Path)
    record.add_argument("--base")
    gate = sub.add_parser("merge-gate")
    gate.add_argument("workspace", type=Path)
    common(gate)
    check = sub.add_parser("check")
    check.add_argument("workspace", type=Path)
    check.add_argument("--stage", choices=("init", "after-a", "after-e", "package"), default="package")
    common(check)
    args = parser.parse_args()
    try:
        if args.command == "start":
            workspace = start_task(args.workspace, args.title, args.request)
            print(f"Рабочая папка создана: {workspace}" if is_init(workspace) else f"Карточка задачи создана: {workspace / 'task.md'}")
            if not is_init(workspace):
                print(rules(workspace))
            print(next_action(workspace, "start"))
            return 0
        if args.command in {"rules", "map"}:
            if not args.workspace.is_dir():
                raise ValueError(f"нет папки проекта: {args.workspace}")
            print(rules(args.workspace) if args.command == "rules" else project_map(args.workspace))
            return 0
        if args.command == "next":
            result = next_stage(args.workspace, args.stage, args.repo, args.base, args.skip_check, args.attempt, args.approved_by, args.approved_at, args.skip_reason, history=args.history)
        elif args.command == "holes":
            print(record_holes(args.workspace))
            if not is_init(args.workspace):
                print(rules(args.workspace))
            print(next_action(args.workspace, "holes"))
            return 0
        elif args.command == "record-step":
            record_step(args.workspace, args.step, args.evidence, args.repo, args.base)
            print(f"Шаг {args.step} записан")
            print(rules(args.workspace))
            print(next_action(args.workspace, args.step, args.repo, args.base))
            return 0
        elif args.command == "merge-gate":
            result = run_checks(args.workspace, "package", args.repo, args.base, args.history, args.skip_check, args.attempt, args.approved_by, args.approved_at, args.skip_reason)
        else:
            result = run_checks(args.workspace, args.stage, args.repo, args.base, args.history, args.skip_check, args.attempt, args.approved_by, args.approved_at, args.skip_reason)
    except subprocess.CalledProcessError as error:
        print(f"Ошибка проверки: не удалось прочитать Git или выполнить проверку; проверьте --repo и --base")
        return 2
    except (OSError, ValueError) as error:
        print(f"Ошибка проверки: {error}")
        return 2
    for check_result in result["checks"]:
        for error in check_result["errors"]:
            print(f"{check_result['name']}: {error}")
    for warning in result.get("warnings", []):
        print(f"warning: {warning}")
    print("Проверки пройдены" if result["passed"] else "Есть непройденные проверки")
    if args.command in {"next", "merge-gate"} and not is_init(args.workspace):
        print(rules(args.workspace))
    if args.command == "next":
        action = next_action if result["passed"] else stop_action
        print(action(args.workspace, args.stage, args.repo, args.base))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
