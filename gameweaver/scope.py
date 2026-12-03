"""Propose whole-task deferrals without changing retained effort estimates."""

import copy
import math

from .planner import _assign, _constraints, _normalize, _schedule, _validate


def _metrics(tasks, workload, schedule, validation):
    return {"total_hours": round(sum(task["estimated_hours"] for task in tasks), 2),
            "available_hours": round(sum(item["available_hours"] for item in workload), 2),
            "overload_hours": round(sum(max(0, item["assigned_hours"] - item["available_hours"]) for item in workload), 2),
            "end_week": max((item["end_week"] for item in schedule), default=0),
            "validation": validation}


def _pressure(metrics, weeks):
    return metrics["overload_hours"], round(max(0, metrics["end_week"] - weeks), 2)


def _evaluate(tasks, project, members, revision, evidence_ids):
    assignments, workload = _assign(tasks, members, project["duration_weeks"], _constraints(revision, members, tasks))
    schedule = _schedule(tasks, assignments, members)
    validation = _validate(tasks, assignments, workload, members, project, schedule, evidence_ids)
    return {"tasks": tasks, "assignments": assignments, "member_workload": workload,
            "schedule": schedule, "validation": validation}, _metrics(tasks, workload, schedule, validation)


def _propose(input_data, result):
    data = _normalize(input_data)
    project, members = data["project"], data["members"]
    if (type(project["duration_weeks"]) is not int
            or any(type(member["available_hours_per_week"]) not in (int, float) or not math.isfinite(member["available_hours_per_week"])
            or not isinstance(member["id"], str) or not member["id"].strip() for member in members)
            or len({member["id"] for member in members}) != len(members)):
        raise ValueError("팀원의 식별자와 가용 시간을 확인해 주세요.")
    tasks = copy.deepcopy(result.get("tasks"))
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= 30:
        raise ValueError("업무가 있는 계획을 먼저 생성해 주세요.")
    for task in tasks:
        if (not isinstance(task, dict) or not all(isinstance(task.get(key), str) and task[key].strip() for key in ("id", "name", "category"))
                or type(task.get("mandatory")) is not bool or not isinstance(task.get("dependencies"), list)
                or any(not isinstance(value, str) for value in task["dependencies"])
                or type(task.get("estimated_hours")) not in (int, float) or not math.isfinite(task["estimated_hours"]) or task["estimated_hours"] <= 0
                or not isinstance(task.get("required_skills"), dict) or not task["required_skills"]
                or any(not isinstance(name, str) or not name.strip() or type(level) not in (int, float)
                       or not math.isfinite(level) or not 1 <= level <= 5 for name, level in task["required_skills"].items())):
            raise ValueError("업무 형식을 확인할 수 없습니다. 계획을 다시 생성해 주세요.")
    evidence_ids = {item["source_id"] for item in result.get("knowledge_references", [])}
    # Check structure before scheduling; do not repair broken dependencies by dropping work.
    structural = _validate(tasks, [{"task_id": task["id"], "member_id": members[0]["id"]} for task in tasks],
                           [], members, project, [], evidence_ids)
    if not structural["valid"]:
        raise ValueError("업무 명세·필수 기능·의존성 오류를 해결한 뒤 범위 축소안을 확인해 주세요.")
    revision = result.get("revision_request", "")
    draft, before = _evaluate(tasks, project, members, revision, evidence_ids)
    by_id = {task["id"]: task for task in tasks}
    required_names = {name.strip().casefold() for name in project.get("mandatory_features", [])}
    protected = {task["id"] for task in tasks if task["mandatory"] or task["name"].strip().casefold() in required_names}
    pending = list(protected)
    while pending:
        for dependency in by_id[pending.pop()]["dependencies"]:
            if dependency not in protected:
                protected.add(dependency)
                pending.append(dependency)
    needed = _pressure(before, project["duration_weeks"]) != (0, 0)
    after, deferred = before, set()
    if needed and protected:
        remaining = tasks
        # Greedy proposals minimize remaining time violations, then the hours deferred.
        while _pressure(after, project["duration_weeks"]) != (0, 0):
            candidates, seen = [], set()
            for task in remaining:
                if task["id"] in protected:
                    continue
                group = {task["id"]}
                changed = True
                while changed:
                    additions = {item["id"] for item in remaining if set(item["dependencies"]) & group} - group
                    group.update(additions)
                    changed = bool(additions)
                key = frozenset(group)
                if group & protected or key in seen:
                    continue
                seen.add(key)
                retained = [item for item in remaining if item["id"] not in group]
                candidate, metrics = _evaluate(retained, project, members, revision, evidence_ids)
                savings = sum(item["estimated_hours"] for item in remaining if item["id"] in group)
                candidates.append((_pressure(metrics, project["duration_weeks"]), savings, len(candidates), group, candidate, metrics))
            if not candidates:
                break
            pressure, _, _, group, candidate, metrics = min(candidates, key=lambda item: item[:3])
            if pressure >= _pressure(after, project["duration_weeks"]):
                break
            deferred.update(group)
            draft, after, remaining = candidate, metrics, candidate["tasks"]

    def item(task, reason):
        return {"task_id": task["id"], "name": task["name"], "estimated_hours": task["estimated_hours"], "reason": reason}

    keep = [item(task, "사용자 필수 기능 또는 핵심 업무입니다." if task["mandatory"] or task["name"].strip().casefold() in required_names
                 else "필수 작업이 필요로 하는 선행 작업입니다.") for task in tasks if task["id"] in protected]
    reducible = [item(task, "필수 기능의 선행 작업이 아닌 선택 업무입니다.") for task in tasks if task["id"] not in protected | deferred]
    delayed = [item(task, "시간 초과를 줄이기 위해 선택 업무와 연결된 후속 작업을 함께 연기합니다.") for task in tasks if task["id"] in deferred]
    if not needed:
        message = "현재 계산에서 공수와 의존성 일정의 초과가 없어 범위를 유지합니다."
    elif not protected:
        message = "핵심 업무의 필수 여부가 지정되지 않았습니다. 먼저 유지할 기능을 필수로 지정해 주세요."
    elif not deferred:
        message = "필수 기능과 선행 작업을 보호하면서 시간 초과를 줄일 선택 업무가 없습니다. 기간·인원·가용 시간을 조정해 주세요."
    elif _pressure(after, project["duration_weeks"]) != (0, 0):
        message = "선택 업무를 연기해도 시간 초과가 남습니다. 추가 기간이나 인력 조정이 필요한 초안입니다."
    elif not after["validation"]["valid"]:
        message = "시간 초과는 줄였지만 검증 오류가 남습니다. 새 초안에서 오류를 확인해 주세요."
    else:
        message = "필수 기능과 선행 작업을 유지한 범위 축소안입니다. 적용하면 새 초안 버전을 만듭니다."
    report = {"needed": needed, "can_apply": bool(deferred), "message": message,
              "saved_hours": round(before["total_hours"] - after["total_hours"], 2),
              "keep": keep, "reducible": reducible, "deferred": delayed, "before": before, "after": after}
    return data, draft, report


def preview_scope(input_data, result):
    return _propose(input_data, result)[2]


def apply_scope(input_data, result):
    data, changes, report = _propose(input_data, result)
    if not report["can_apply"]:
        raise ValueError(report["message"])
    names = [item["name"] for item in report["deferred"]]
    project = data["project"]
    project["excluded_features"] = list(dict.fromkeys([*project["excluded_features"], *names]))
    draft = copy.deepcopy(result)
    for key in ("id", "plan_id", "version", "status", "project_key", "input"):
        draft.pop(key, None)
    draft.update(changes)
    draft["revision_request"] = (result.get("revision_request", "") + "\nMVP 범위 축소: " + ", ".join(names) + " 다음 버전 연기").strip()
    draft["ai"] = {"requested": False, "used": False, "model": None, "fallback_reason": None}
    draft["scope_change"] = report
    draft["harness"]["rules"].append("사용자가 적용한 다음 버전 연기 업무: " + ", ".join(names))
    return data, draft
