#!/usr/bin/env python3
import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from checks_core import run_checks
from onboarding import EVERY as ONBOARDING_STAGES, back, finish, set_pace, set_whole, show, skip, skip_all
from adr import begin_base
from size import report
from orchestrator import is_init, next_action, next_stage, project_map, record_holes, record_step, rules, start_task, stop_action
from tracing import add as add_link, show as show_trace, show_of
from tracking import agree, canceled_base, change_status, epic, in_work, judge, levels, mark, task_list

CHECK_NAMES = ("request", "tests", "steps", "sensitive", "invisible", "agents", "conflicts", "impact", "worktree", "environment_init", "storage_init", "work_mode", "code_before_a", "review_head", "package_impact", "project_map", "card", "agreements", "quality", "stages", "base_decisions", "answers", "dive", "levels", "events", "adr", "trace", "security", "schema", "reviewer", "runbook", "essentials", "ask")

# Флаги команды judge по порядку вопросов FACTS.
JUDGE_FACTS = ("--elsewhere", "--access", "--refusal", "--tests", "--why")


def common(parser):
    parser.add_argument("--repo", type=Path)
    parser.add_argument("--base")
    parser.add_argument("--history", action="store_true")
    parser.add_argument("--skip-check", action="append", default=[], choices=CHECK_NAMES)
    parser.add_argument("--attempt", type=int, default=1, choices=(1, 2, 3))
    parser.add_argument("--approved-by")
    parser.add_argument("--approved-at")
    parser.add_argument("--skip-reason")


def stage_names(value):
    names = [name.strip().lower() for name in (value or "").split(",") if name.strip()]
    unknown = [name for name in names if name not in ONBOARDING_STAGES]
    if unknown:
        raise ValueError(f"нет таких этапов: {', '.join(unknown)}. Есть: {', '.join(ONBOARDING_STAGES)}")
    return names


def main():
    parser = argparse.ArgumentParser(description="Оркестратор и проверки задачи")
    sub = parser.add_subparsers(dest="command")
    start = sub.add_parser("start")
    start.add_argument("workspace", type=Path)
    start.add_argument("--title", help="название задачи одной строкой")
    start.add_argument("--request", help="слова человека дословно")
    start.add_argument("--epic", help="имя эпика, если берёшь его часть")
    start.add_argument("--new-product", action="store_true", help="продукт с нуля: завести таблицу базовых решений")
    mark_parser = sub.add_parser("mark", help="отметка в карточке: погружение или уровень")
    mark_parser.add_argument("workspace", type=Path)
    mark_parser.add_argument("name")
    for name in ("--result", "--where", "--skip", "--need"):
        mark_parser.add_argument(name)
    judge_parser = sub.add_parser("judge", help="оценка найденного решения по пяти фактам")
    judge_parser.add_argument("workspace", type=Path)
    for name in ("--solution", "--where", *JUDGE_FACTS, "--proof", "--none"):
        judge_parser.add_argument(name)
    levels_parser = sub.add_parser("levels", help="подставить уровни по восьми вопросам")
    levels_parser.add_argument("workspace", type=Path)
    epic_parser = sub.add_parser("epic", help="разделить задачу на части")
    epic_parser.add_argument("workspace", type=Path)
    epic_parser.add_argument("--done")
    epic_parser.add_argument("--together")
    epic_parser.add_argument("--part", action="append", default=[])
    epic_parser.add_argument("--agreed", help="кто и когда согласился с показанными частями")
    status_parser = sub.add_parser("status", help="статус, которого команды не видят")
    status_parser.add_argument("workspace", type=Path)
    status_parser.add_argument("status")
    status_parser.add_argument("--who", default="—")
    status_parser.add_argument("--next", default="—")
    tasks_parser = sub.add_parser("tasks", help="все задачи и эпики проекта")
    tasks_parser.add_argument("workspace", type=Path)
    next_parser = sub.add_parser("next")
    next_parser.add_argument("workspace", type=Path)
    next_parser.add_argument("--stage", required=True, choices=("init", "ask", "after-a", "after-e", "package"))
    next_parser.add_argument("--who", default="человек", help="кто отвечает на вопросы")
    common(next_parser)
    rules_parser = sub.add_parser("rules")
    rules_parser.add_argument("workspace", type=Path)
    stage_parser = sub.add_parser("stage", help="этапы подключения: что сказать человеку, что пройдено, что пропущено")
    stage_parser.add_argument("workspace", type=Path)
    stage_parser.add_argument("--done", help="что узнал или сделал")
    stage_parser.add_argument("--skip", help="слова человека, который отказался от этапа")
    stage_parser.add_argument("--pace", metavar="КАК", help="как человек решил идти: по шагам или всё подряд")
    stage_parser.add_argument("--whole", action="store_true", help="человек просит разобрать весь проект подробно")
    stage_parser.add_argument("--said", help="слова человека для --pace и --whole")
    stage_parser.add_argument("--which", metavar="ЭТАПЫ", help="какие этапы пропустить, через запятую; без него — текущий")
    stage_parser.add_argument("--skip-all", metavar="СЛОВА", help="слова человека, который хочет сразу к задаче: пропускает всё, что осталось")
    stage_parser.add_argument("--back", metavar="ЭТАП", help="вернуться к этапу, пропущенному или пройденному")
    stage_parser.add_argument("--who", help="кто отказался")
    stage_parser.add_argument("--until", help="когда вернуться, ГГГГ-ММ-ДД")
    size_parser = sub.add_parser("size", help="размер проекта и его части, без чтения содержимого")
    size_parser.add_argument("paths", type=Path, nargs="+")
    map_parser = sub.add_parser("map")
    map_parser.add_argument("workspace", type=Path)
    part = map_parser.add_mutually_exclusive_group()
    part.add_argument("--section", metavar="РАЗДЕЛ", help="один раздел подробно: «Тесты», «Выкатка» или номер")
    for name, about in (("questions", "все открытые вопросы"), ("quality", "все требования к качеству"), ("security", "все десять проверок"), ("stages", "что вышло на шагах подключения")):
        part.add_argument(f"--{name}", dest="view", action="store_const", const=name, help=about)
    trace_parser = sub.add_parser("trace", help="что из чего взято: от цели до теста")
    trace_parser.add_argument("workspace", type=Path)
    trace_parser.add_argument("--of", metavar="ЧТО", help="зачем это нужно и что заденет правка: номер, тест, файл или коммит")
    trace_parser.add_argument("--add", metavar="НОМЕР", help="добавить или поправить строку: ФТ-1, С-1, ADR-0001…")
    for name, about in (("--what", "коротко, что это"), ("--from", "номера выше или «нет: почему»"), ("--where", "файл или ссылка, где записано")):
        trace_parser.add_argument(name, help=about)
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
    check.add_argument("--stage", choices=("init", "ask", "after-a", "after-e", "package"), default="package")
    common(check)
    args = parser.parse_args()
    try:
        if args.command == "size":
            print(report(args.paths))
            return 0
        if args.command == "start":
            if args.new_product and not is_init(args.workspace):
                raise ValueError("--new-product — только для projects/<проект>/tasks/init/")
            workspace = start_task(args.workspace, args.title, args.request, args.epic)
            if args.new_product:
                print(f"Базовые решения: {begin_base(workspace)}. На каждый выбор — свой ADR, до первого кода")
            print(f"Рабочая папка создана: {workspace}" if is_init(workspace) else f"Карточка задачи создана: {workspace / 'task.md'}")
            if not is_init(workspace):
                print(rules(workspace))
                if canceled_base(workspace):
                    print(canceled_base(workspace))
            print(next_action(workspace, "start"))
            return 0
        if args.command in {"rules", "map", "tasks"}:
            if not args.workspace.is_dir():
                raise ValueError(f"нет папки проекта: {args.workspace}")
            if args.command == "map":
                print(project_map(args.workspace, args.view, args.section))
            else:
                print({"rules": rules, "tasks": task_list}[args.command](args.workspace))
            if args.command == "rules" and args.workspace.parent.name != "tasks":
                print(in_work(args.workspace))
            return 0
        if args.command == "trace":
            if not args.workspace.is_dir():
                raise ValueError(f"нет папки проекта или задачи: {args.workspace}")
            source = getattr(args, "from")
            if not args.add and any(value is not None for value in (args.what, source, args.where)):
                raise ValueError("--what, --from и --where нужны вместе с --add '<номер>'")
            if args.add:
                row = add_link(args.workspace, args.add, args.what, source, args.where)
                print(f"Записано: {row['Что']} — {row['Коротко']}; откуда: {row['Откуда']}; где: {row['Где']}")
            else:
                print(show_of(args.workspace, args.of) if args.of else show_trace(args.workspace))
            return 0
        if args.command in {"mark", "judge", "levels", "epic"}:
            if args.command == "mark":
                print(mark(args.workspace, args.name, args.result, args.where, args.skip, args.need))
            elif args.command == "judge":
                facts = [getattr(args, name.strip("-")) for name in JUDGE_FACTS]
                print(judge(args.workspace, args.solution, args.where, facts, args.proof, args.none))
            elif args.command == "levels":
                print(levels(args.workspace))
            elif args.agreed is not None:
                if args.part or args.done or args.together:
                    raise ValueError("--agreed запускается отдельно: сначала покажи части человеку")
                print(agree(args.workspace, args.agreed))
            else:
                print(epic(args.workspace, args.done, args.together, args.part))
            action = next_action(args.workspace, "mark")
            if action:
                print(action)
            return 0
        if args.command == "stage":
            if not is_init(args.workspace) or not args.workspace.is_dir():
                raise ValueError("этапы есть только у подключения: сначала checks/run.py start projects/<проект>/tasks/init/")
            if args.whole:
                print(set_whole(args.workspace, args.said))
            elif args.pace:
                print(set_pace(args.workspace, args.pace, args.said))
            elif args.back:
                print(back(args.workspace, args.back))
            elif args.skip is not None:
                print(skip(args.workspace, args.skip, args.who, args.until, stage_names(args.which)))
            elif args.skip_all is not None:
                print(skip_all(args.workspace, args.skip_all, args.who, args.until))
            else:
                print(show(args.workspace) if args.done is None else finish(args.workspace, args.done))
            return 0
        if args.command == "status":
            change_status(args.workspace, args.status, args.who, args.next)
            print(f"Статус: {args.status}")
            return 0
        if args.command == "next":
            result = next_stage(args.workspace, args.stage, args.repo, args.base, args.skip_check, args.attempt, args.approved_by, args.approved_at, args.skip_reason, history=args.history, who=args.who)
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
        if args.command == "record-step":
            print(stop_action(args.workspace, "J", args.repo, args.base))
        return 2
    for check_result in result["checks"]:
        for error in check_result["errors"]:
            print(f"{check_result['name']}: {error}")
    for warning in result.get("warnings", []):
        print(f"warning: {warning}")
    print("Проверки пройдены" if result["passed"] else "Есть непройденные проверки")
    for note in result.get("notes", []):
        print(note)
    if args.command in {"next", "merge-gate"} and not is_init(args.workspace):
        print(rules(args.workspace))
    if args.command == "next":
        action = next_action if result["passed"] else stop_action
        print(action(args.workspace, args.stage, args.repo, args.base))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
