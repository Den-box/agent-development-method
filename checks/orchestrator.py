import json
import re
import subprocess
from pathlib import Path

from checks_core import run_checks, conflict_texts, conflict_cards

STAGES = ("init", "after-a", "after-e", "package")
STEP_FOR_STAGE = {"init": "0", "after-a": "A", "after-e": "E", "package": "Z"}


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def scaffold(workspace):
    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    defaults = {
        "request.txt": "",
        "requirements.json": [],
        "evidence.json": {"change_type": "new", "red": []},
        "impact.json": {"answers": [], "files": []},
        "steps.json": [{"step": step, "status": "pending"} for step in ("0", "A", "B", "V", "G", "D", "E", "J", "Z")],
        "mode.json": {"mode": "closed", "work_mode": ""},
        "environment.json": {"commands": []},
        "storage.json": {"remote": ""},
        "orchestration.json": {"stage": "init", "commits": []},
        "conflicts.md": "# Дыры\n",
    }
    for name, value in defaults.items():
        path = workspace / name
        if not path.exists():
            if isinstance(value, str):
                path.write_text(value, encoding="utf-8")
            else:
                write_json(path, value)
    (workspace / "tests").mkdir(exist_ok=True)
    (workspace / "runs").mkdir(exist_ok=True)
    return workspace


def next_stage(workspace, stage, repo=None, base=None, skip=None, attempt=1, approved_by=None, approved_at=None, skip_reason=None, history=False):
    workspace = Path(workspace)
    result = run_checks(workspace, stage, repo, base, history=history, skip=skip, attempt=attempt, approved_by=approved_by, approved_at=approved_at, skip_reason=skip_reason)
    if not result["passed"]:
        return result
    evidence = workspace / "runs" / f"{result['stage']}.json"
    write_json(evidence, result)
    steps_path = workspace / "steps.json"
    steps = json.loads(steps_path.read_text(encoding="utf-8"))
    current_step = STEP_FOR_STAGE[stage]
    for step in steps:
        if step.get("step") == current_step:
            step["status"] = "done"
            step["evidence"] = str(evidence.relative_to(workspace))
            step["exit_code"] = 0
            step["command"] = f"checks/run.py next --stage {stage}"
            if repo and base:
                step["sha"] = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], encoding="utf-8", errors="replace").strip()
    write_json(steps_path, steps)
    orchestration_path = workspace / "orchestration.json"
    orchestration = json.loads(orchestration_path.read_text(encoding="utf-8"))
    if repo and base:
        commits = subprocess.check_output(["git", "-C", str(repo), "rev-list", "--ancestry-path", f"{base}..HEAD"], encoding="utf-8", errors="replace").splitlines()
        for sha in commits:
            if sha not in orchestration["commits"]:
                orchestration["commits"].append(sha)
    current = STAGES.index(stage)
    orchestration["stage"] = STAGES[min(current + 1, len(STAGES) - 1)]
    write_json(orchestration_path, orchestration)
    return result


def record_step(workspace, step_id, evidence, repo=None, base=None):
    workspace = Path(workspace).resolve()
    evidence_path = Path(evidence).resolve()
    if not evidence_path.is_file() or evidence_path.stat().st_size == 0:
        raise ValueError(f"Файл доказательства не найден или пуст: {evidence_path}")
    try:
        relative = evidence_path.relative_to(workspace)
    except ValueError as error:
        raise ValueError("Доказательство должно находиться внутри рабочей папки") from error
    head = None
    if step_id == "J":
        if not repo:
            raise ValueError("Для ревью нужен repo и сверка с HEAD")
        head = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], encoding="utf-8", errors="replace").strip()
        first_line = evidence_path.read_text(encoding="utf-8").splitlines()[0]
        match = re.search(r"\b[0-9a-f]{7,40}\b", first_line)
        if not match or not head.startswith(match.group(0)):
            raise ValueError("Первая строка ревью должна содержать коммит HEAD")
    steps_path = workspace / "steps.json"
    steps = json.loads(steps_path.read_text(encoding="utf-8"))
    for step in steps:
        if step.get("step") == step_id:
            step["status"] = "done"
            step["evidence"] = str(relative)
            step["command"] = "independent-review"
            if repo and base:
                step["sha"] = head or subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], encoding="utf-8", errors="replace").strip()
            break
    else:
        raise ValueError(f"Неизвестный шаг: {step_id}")
    write_json(steps_path, steps)


def record_holes(workspace):
    workspace = Path(workspace)
    text = summary(workspace)
    runs = workspace / "runs"
    runs.mkdir(exist_ok=True)
    (runs / "holes.txt").write_text(text + "\n", encoding="utf-8")
    steps_path = workspace / "steps.json"
    steps = json.loads(steps_path.read_text(encoding="utf-8"))
    for step in steps:
        if step.get("step") == "0":
            step["status"] = "done"
            step["evidence"] = "runs/holes.txt"
            step["exit_code"] = 0
    write_json(steps_path, steps)
    return text


def summary(workspace):
    groups = {}
    for text in conflict_texts(workspace):
        for heading, body in conflict_cards(text):
            match = re.match(r"(К-\d+)\. (.+)", heading)
            fields = {field: (re.search(rf"(?m)^{field}:\s*(.+)$", body).group(1) if re.search(rf"(?m)^{field}:\s*(.+)$", body) else "") for field in ("Тип", "Критичность", "Дата открытия", "Владелец", "Следующий шаг", "Срок", "Статус", "Решение")}
            if fields["Статус"] in {"разрешён", "принят как факт"}:
                continue
            owner = fields["Владелец"] or "не назначен"
            groups.setdefault(owner, []).append((match.group(1), match.group(2), fields))
    lines = []
    for owner, items in sorted(groups.items()):
        lines.append(f"{owner}:")
        for identifier, title, fields in items:
            lines.append(f"- {identifier} {title} — {fields['Следующий шаг']}")
    return "\n".join(lines) if lines else "Открытых дыр нет"
