"""Deterministic planning tools controlled by a project-specific harness."""

from __future__ import annotations

import copy
import os
from collections import defaultdict

from .ai import AIError, PlanningAgent
from .catalog import common, engine, genre
from .rag import link_evidence, retrieve
from .task_contract import CONTRACT_FIELDS, contract_errors, rule_details


def _require(data, key, kind):
    value = data.get(key)
    if not isinstance(value, kind) or (kind in (str, list) and not value):
        raise ValueError(f"'{key}' 값이 필요합니다.")
    return value


def _normalize(payload):
    normalized = copy.deepcopy(payload)
    project = _require(normalized, "project", dict)
    members = _require(normalized, "members", list)
    for key in ("name", "genre", "engine", "dimension", "goal"):
        _require(project, key, str)
    project.setdefault("platform", "PC")
    project.setdefault("reference_games", [])
    project.setdefault("content_scale", "소규모")
    project.setdefault("excluded_features", [])
    project.setdefault("completed_features", [])
    project.setdefault("available_assets", [])
    project.setdefault("constraints", [])
    project.setdefault("use_ai", False)
    if project.get("ai_coding") is None:  # not asked yet (e.g. an unfinished chat draft) means no adjustment
        project["ai_coding"] = False
    if not isinstance(project["ai_coding"], bool):
        raise ValueError("'ai_coding'은 true 또는 false여야 합니다.")
    weeks = project.get("duration_weeks")
    if not isinstance(weeks, int) or not 1 <= weeks <= 52:
        raise ValueError("'duration_weeks'는 1~52 사이의 정수여야 합니다.")
    if not 2 <= len(members) <= 6:
        raise ValueError("팀원은 2~6명이어야 합니다.")
    for index, member in enumerate(members, 1):
        member.setdefault("id", f"member_{index:02d}")
        _require(member, "name", str)
        member.setdefault("skills", {})
        member.setdefault("preferred_roles", [])
        member.setdefault("avoid_roles", [])
        member.setdefault("learning_interests", [])
        member.setdefault("experience", "")
        member.setdefault("related_projects", [])
        hours = member.get("available_hours_per_week")
        if not isinstance(hours, (int, float)) or hours <= 0:
            raise ValueError(f"{member['name']}의 주당 가용 시간을 확인해 주세요.")
        if any(not isinstance(level, (int, float)) or not 0 <= level <= 5 for level in member["skills"].values()):
            raise ValueError(f"{member['name']}의 숙련도는 0~5여야 합니다.")
    return normalized


def build_harness(project):
    genre_data = genre(project["genre"])
    common_data = common()
    engine_data = engine(project["engine"])
    weeks = project["duration_weeks"]
    contexts = [engine_data["context"], f"{project['dimension']} Game", f"{project['platform']} Platform", f"{project['genre']} Context"]
    contexts += ["Small Team", f"{weeks}-Week Development", f"{project['goal']} Context", f"{project['content_scale']} Content"] + genre_data["context"]
    rules = list(common_data["rules"])
    if weeks <= 6:
        rules.append("짧은 일정에서는 구현·완료 가능성을 우선하고 낮은 우선순위 기능을 축소한다.")
    if project["goal"] == "학습":
        rules.append("학습 관심사를 일부 반영하되 핵심 기능을 한 사람에게 집중하지 않는다.")
    rules.extend(project["constraints"])
    tools = list(common_data["tools"])
    if project["use_ai"]:
        tools += ["search_knowledge", "validate_plan", "preview_assignment"]
    if weeks > 6:
        tools.append("check_role_balance")
    return {"contexts": list(dict.fromkeys(contexts)), "rules": rules, "tools": tools, "workflow": genre_data["workflow"], "role_candidates": genre_data["roles"], "validation_conditions": common_data["validation_conditions"], "permissions": ["read_project_input", "use_registered_tools", "propose_assignments"], "retrieved_knowledge": retrieve(project) if project["use_ai"] else []}


def _tasks(project):
    catalog = genre(project["genre"])["tasks"]
    names, result = {}, []
    excluded = {name.casefold() for name in project["excluded_features"]}
    completed = {name.casefold() for name in project["completed_features"]}
    catalog = [item for item in catalog if item["name"].casefold() not in excluded | completed]
    for index, item in enumerate(catalog, 1):
        name, category = item["name"], item["category"]
        task_id = f"task_{index:02d}"
        names[name] = task_id
        resolved = {project["engine"] if skill == "ENGINE" else skill: level for skill, level in item["required_skills"].items()}
        mandatory = item.get("mandatory", True) or name.casefold() in {value.casefold() for value in project.get("mandatory_features", [])}
        result.append({"id": task_id, "name": name, "category": category, "required_skills": resolved, "estimated_hours": item["estimated_hours"], "dependencies": item["dependencies"], "mandatory": mandatory})
    for task in result:
        task["dependencies"] = [names.get(name, f"unresolved:{name}") for name in task["dependencies"] if name.casefold() not in excluded | completed]
    existing = {task["name"].casefold() for task in result}
    for feature in project.get("mandatory_features", []):
        if feature.strip() and feature.casefold() not in existing | excluded | completed:
            result.append({"id": f"task_{len(result)+1:02d}", "name": feature.strip(), "category": "Required", "required_skills": {project["engine"]: 2}, "estimated_hours": 6, "dependencies": [], "mandatory": True})
    for task in result:
        task.update(rule_details(task, project))
    return result


def _agent_tasks(items, project):
    if not isinstance(items, list) or not 1 <= len(items) <= 30:
        raise ValueError("AI 태스크는 1~30개의 목록이어야 합니다.")
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("AI 태스크 구조가 올바르지 않습니다.")
        for key, maximum in (("name", 200), ("category", 100)):
            if not isinstance(item.get(key), str) or not item[key].strip() or len(item[key]) > maximum:
                raise ValueError(f"AI 태스크의 {key} 값을 확인해 주세요.")
        hours = item.get("estimated_hours")
        if isinstance(hours, bool) or not isinstance(hours, int) or not 1 <= hours <= 500:
            raise ValueError("AI 태스크 예상 시간은 1~500의 정수여야 합니다.")
        dependencies = item.get("dependencies")
        if not isinstance(dependencies, list) or len(dependencies) > 30 or any(not isinstance(value, str) or not value.strip() or len(value) > 200 for value in dependencies):
            raise ValueError("AI 태스크의 선행 작업 목록이 올바르지 않습니다.")
        if not isinstance(item.get("mandatory"), bool):
            raise ValueError("AI 태스크의 필수 여부가 올바르지 않습니다.")
    names = {item["name"].strip(): f"task_{index:02d}" for index, item in enumerate(items, 1)}
    tasks = []
    for item in items:
        name = item["name"].strip()
        raw_skills = item.get("required_skills")
        if not isinstance(raw_skills, (list, dict)) or not 1 <= len(raw_skills) <= 30:
            raise ValueError("AI 태스크의 요구 기술 목록이 올바르지 않습니다.")
        if isinstance(raw_skills, list) and any(not isinstance(skill, dict) or "name" not in skill or "level" not in skill for skill in raw_skills):
            raise ValueError("AI 태스크의 요구 기술 구조가 올바르지 않습니다.")
        skills = {skill["name"]: skill["level"] for skill in raw_skills} if isinstance(raw_skills, list) else raw_skills
        if len(skills) != len(raw_skills) or any(not isinstance(skill, str) or not skill.strip() or len(skill) > 100 or isinstance(level, bool) or not isinstance(level, int) or not 1 <= level <= 5 for skill, level in skills.items()):
            raise ValueError("AI 태스크의 기술 이름과 1~5 숙련도를 확인해 주세요.")
        # Older saved/FakeAgent responses have none of the new contract fields.
        details = rule_details(item, project) if not any(field in item for field in CONTRACT_FIELDS) else {field: copy.deepcopy(item.get(field)) for field in CONTRACT_FIELDS}
        tasks.append({
            "id": names[name],
            "name": name,
            "category": item["category"].strip(),
            "required_skills": skills,
            "estimated_hours": item["estimated_hours"],
            "dependencies": [names.get(value.strip(), f"unresolved:{value.strip()}") for value in item["dependencies"]],
            "mandatory": item["mandatory"],
            **details,
        })
    return tasks


def _link_task_evidence(tasks, generated, harness, knowledge_documents):
    references = [*harness["retrieved_knowledge"], *(knowledge_documents or [])]
    for index, task in enumerate(tasks):
        if not generated or not any(field in generated["tasks"][index] for field in CONTRACT_FIELDS):
            task.pop("evidence_source_ids", None)
    link_evidence(tasks, references)
    return references


def _score(task, member, remaining, constraints):
    required = task["required_skills"]
    skill = sum(min(member["skills"].get(name, 0), level) / level for name, level in required.items()) / max(len(required), 1)
    text = f"{task['name']} {task['category']}".casefold()
    preference = 1 if any(role.casefold() in text or task["category"].casefold() in role.casefold() for role in member["preferred_roles"]) else 0
    learning = 1 if any(topic.casefold() in text for topic in member["learning_interests"]) else 0
    avoided = any(role.casefold() in text or task["category"].casefold() in role.casefold() for role in member["avoid_roles"])
    blocked = member["id"] in constraints.get("avoid", {}).get(task["name"], set())
    enough_time = min(remaining / max(task["estimated_hours"], 1), 1)
    score = 55 * skill + 15 * preference + 10 * learning + 20 * enough_time - (50 if avoided or blocked else 0)
    return max(0, min(100, round(score)))


def _constraints(request, members, tasks):
    result = {"avoid": defaultdict(set), "prefer": defaultdict(set), "balance": False}
    lowered = request.casefold()
    result["balance"] = any(word in lowered for word in ("균등", "고르게", "balance"))
    for member in members:
        if member["name"].casefold() not in lowered:
            continue
        for task in tasks:
            if task["name"].casefold() not in lowered:
                continue
            if any(word in lowered for word in ("않", "빼", "제외", "avoid", "not")):
                result["avoid"][task["name"]].add(member["id"])
            elif any(word in lowered for word in ("맡", "배정", "학습", "give", "assign")):
                result["prefer"][task["name"]].add(member["id"])
    return result


# shortcut: assumed speed-ups by Programming level (AI coding helps beginners most and can slow experts); a task's measured
# effort factor from progress records replaces this, so upgrade only if records show a different pattern.
AI_CODING_FACTORS = ((1, 0.7), (3, 0.85), (5, 1.1))


def _ai_coding_speed(project, calibrated):
    def speed(task, member):
        if not project.get("ai_coding") or "Programming" not in task["required_skills"] or task["name"] in calibrated:
            return 1
        level = member["skills"].get("Programming", 0)
        return next(factor for top, factor in AI_CODING_FACTORS if level <= top)
    return speed


def _assign(tasks, members, weeks, constraints, speed=lambda task, member: 1):
    capacity = {member["id"]: member["available_hours_per_week"] * weeks for member in members}
    assigned = defaultdict(float)
    member_end = defaultdict(float)
    task_end = {}
    assignments = []
    for task in tasks:
        ranked = []
        dependency_end = max((task_end.get(task_id, 0) for task_id in task["dependencies"]), default=0)
        for member in members:
            remaining = capacity[member["id"]] - assigned[member["id"]]
            score = _score(task, member, remaining, constraints)
            allowed = member["id"] not in constraints["avoid"].get(task["name"], set())
            if member["id"] in constraints["prefer"].get(task["name"], set()):
                score = min(100, score + 30)
            load_ratio = assigned[member["id"]] / capacity[member["id"]]
            rank = score - load_ratio * (30 if constraints["balance"] else 12)
            factor = speed(task, member)
            hours = round(task["estimated_hours"] * factor, 1)
            end = max(member_end[member["id"]], dependency_end) + hours / member["available_hours_per_week"]
            ranked.append((allowed, remaining >= hours, end <= weeks, rank, -end, score, factor, member))
        _, fits, _, _, neg_end, score, factor, chosen = max(ranked, key=lambda item: item[:5])
        if factor != 1:
            task["ai_coding"] = {"base_hours": task["estimated_hours"], "factor": factor}
            task["estimated_hours"] = round(task["estimated_hours"] * factor, 1)
        assigned[chosen["id"]] += task["estimated_hours"]
        member_end[chosen["id"]] = -neg_end
        task_end[task["id"]] = -neg_end
        strongest = max(task["required_skills"], key=lambda skill: chosen["skills"].get(skill, 0))
        reason = f"{strongest} 숙련도 {chosen['skills'].get(strongest, 0)}/5, 일정 {'적합' if fits else '초과(대체 인력 부족)'}"
        assignments.append({"task_id": task["id"], "member_id": chosen["id"], "match_score": score, "reason": reason})
    workload = [{"member_id": member["id"], "assigned_hours": assigned[member["id"]], "available_hours": capacity[member["id"]]} for member in members]
    return assignments, workload


def _schedule(tasks, assignments, members):
    task_by_id = {task["id"]: task for task in tasks}
    member_by_id = {member["id"]: member for member in members}
    assignee = {item["task_id"]: item["member_id"] for item in assignments}
    result, member_end = {}, defaultdict(float)

    def place(task_id, trail=None):
        if task_id in result:
            return result[task_id]
        trail = (trail or set()) | {task_id}
        task = task_by_id[task_id]
        dependency_ends = [place(value, trail)["end_week"] for value in task["dependencies"] if value in task_by_id and value not in trail]
        member_id = assignee.get(task_id)
        if not member_id:
            return {"start_week": 0, "end_week": 0}
        start = max([member_end[member_id], *dependency_ends])
        duration = task["estimated_hours"] / member_by_id[member_id]["available_hours_per_week"]
        result[task_id] = {"task_id": task_id, "member_id": member_id, "start_week": round(start, 2), "end_week": round(start + duration, 2)}
        member_end[member_id] = start + duration
        return result[task_id]

    for task in tasks:
        place(task["id"])
    return list(result.values())


def _validate(tasks, assignments, workload, members, project=None, schedule=None, known_evidence_ids=None):
    if not isinstance(tasks, list) or any(not isinstance(task, dict) or not isinstance(task.get("id"), str) or not isinstance(task.get("name"), str) or not isinstance(task.get("dependencies"), list) or any(not isinstance(value, str) for value in task["dependencies"]) for task in tasks):
        return {"valid": False, "errors": ["태스크 결과 구조가 올바르지 않습니다."]}
    errors, task_ids = [], {task["id"] for task in tasks}
    member_ids = {member["id"] for member in members}
    assigned_ids = {item["task_id"] for item in assignments}
    names = [task["name"].strip().casefold() for task in tasks]
    required_keys = {"id", "name", "category", "required_skills", "estimated_hours", "dependencies", "mandatory"}
    if any(not isinstance(task, dict) or not required_keys <= task.keys() for task in tasks):
        errors.append("태스크 결과 구조가 올바르지 않습니다.")
    if len(names) != len(set(names)):
        errors.append("중복된 태스크가 있습니다.")
    if len(tasks) != len(task_ids):
        errors.append("중복된 태스크 ID가 있습니다.")
    if project:
        completed = {name.casefold() for name in project["completed_features"]}
        # shortcut: names identify excluded features; use stable feature IDs before supporting renamed or split features.
        excluded = {name.strip().casefold() for name in project.get("excluded_features", [])}
        reintroduced = [task["name"] for task in tasks if task["name"].strip().casefold() in excluded]
        if reintroduced:
            errors.append(f"제외한 기능이 다시 포함되었습니다: {', '.join(reintroduced)}")
        missing_features = [name for name in project.get("mandatory_features", []) if name.casefold() not in set(names) | completed]
        if missing_features:
            errors.append(f"필수 기능이 누락되었습니다: {', '.join(missing_features)}")
    for task in tasks:
        errors.extend(contract_errors(task, known_evidence_ids))
        if task.get("mandatory") and task["id"] not in assigned_ids:
            errors.append(f"필수 태스크 '{task['name']}'에 담당자가 없습니다.")
        missing = set(task["dependencies"]) - task_ids
        if missing:
            errors.append(f"'{task['name']}'의 의존성 {sorted(missing)}이 존재하지 않습니다.")
        if task["id"] in task["dependencies"]:
            errors.append(f"'{task['name']}'이 자기 자신을 의존합니다.")
    graph = {task["id"]: task["dependencies"] for task in tasks}
    visiting, visited = set(), set()

    def cyclic(task_id):
        if task_id in visiting:
            return True
        if task_id in visited:
            return False
        visiting.add(task_id)
        found = any(cyclic(dependency) for dependency in graph.get(task_id, []))
        visiting.remove(task_id)
        visited.add(task_id)
        return found

    if any(cyclic(task_id) for task_id in graph):
        errors.append("태스크 의존성이 순환합니다.")
    for item in assignments:
        if item["member_id"] not in member_ids:
            errors.append(f"존재하지 않는 팀원 '{item['member_id']}'이 배정되었습니다.")
    for item in workload:
        if item["assigned_hours"] > item["available_hours"]:
            errors.append(f"{item['member_id']} 작업량이 {item['assigned_hours']}h로 가용 {item['available_hours']}h를 초과합니다.")
    total_hours = sum(item["assigned_hours"] for item in workload)
    if total_hours and any(item["assigned_hours"] / total_hours > 0.7 for item in workload) and len(workload) > 1:
        errors.append("전체 작업의 70%를 초과하여 한 팀원에게 집중되었습니다.")
    if project and schedule and any(item["end_week"] > project["duration_weeks"] for item in schedule):
        # Numbers tell the planning agent (and the team) how far over it is and whose queue causes it.
        latest = max(schedule, key=lambda item: item["end_week"])
        name = next((member["name"] for member in members if member["id"] == latest.get("member_id")), latest.get("member_id"))
        errors.append(f"의존성과 담당자 작업 순서를 고려한 일정이 개발 기간을 초과합니다(가장 늦게 끝나는 {name}: {latest['end_week']}주 / 기간 {project['duration_weeks']}주).")
    return {"valid": not errors, "errors": errors}


def _validate_result(result):
    required = {"project_analysis", "harness", "tasks", "assignments", "member_workload", "schedule", "validation", "ai"}
    if required <= result.keys() and isinstance(result["tasks"], list) and isinstance(result["validation"].get("valid"), bool):
        return
    result["validation"]["valid"] = False
    result["validation"]["errors"].append("최종 결과 구조가 올바르지 않습니다.")


def create_plan(payload, revision_request="", agent=None, effort_factors=None, similar_cases=None, knowledge_documents=None):
    data = _normalize(payload)
    project, members = data["project"], data["members"]
    harness = build_harness(project)
    agent = agent or (PlanningAgent.from_env() if project["use_ai"] else None)
    configured_agent = agent
    if callable(getattr(agent, "start_run", None)):
        agent.start_run()
    configured_model = getattr(agent, "model", None)
    generated = None
    ai_error = "OPENAI_API_KEY가 없어 규칙 기반 계획을 사용했습니다." if project["use_ai"] and not agent else None
    speed = _ai_coding_speed(project, set(effort_factors or {}))
    retries = max(0, min(2, int(os.getenv("GAMEWEAVER_AI_RETRIES", "2"))))
    for attempt in range(retries + 1 if agent else 1):
        try:
            if agent:
                generated = agent.plan(project, members, harness, revision_request, [] if attempt == 0 else validation["errors"], similar_cases, knowledge_documents)
                tasks = _agent_tasks(generated["tasks"], project)
            else:
                tasks = _tasks(project)
            knowledge_references = _link_task_evidence(tasks, generated, harness, knowledge_documents)
            for task in tasks:
                factor = (effort_factors or {}).get(task["name"], 1)
                task["estimated_hours"] = round(task["estimated_hours"] * factor, 1)
            assignments, workload = _assign(tasks, members, project["duration_weeks"], _constraints(revision_request, members, tasks), speed)
            schedule = _schedule(tasks, assignments, members)
            validation = _validate(tasks, assignments, workload, members, project, schedule, {item["source_id"] for item in knowledge_references})
            if validation["valid"] or not agent:
                break
        except (AIError, KeyError, TypeError, ValueError):
            ai_error = "AI 계획을 완료하지 못해 규칙 기반 계획을 사용했습니다."
            agent = None
            generated = None
            tasks = _tasks(project)
            knowledge_references = _link_task_evidence(tasks, generated, harness, knowledge_documents)
            for task in tasks:
                factor = (effort_factors or {}).get(task["name"], 1)
                task["estimated_hours"] = round(task["estimated_hours"] * factor, 1)
            assignments, workload = _assign(tasks, members, project["duration_weeks"], _constraints(revision_request, members, tasks), speed)
            schedule = _schedule(tasks, assignments, members)
            validation = _validate(tasks, assignments, workload, members, project, schedule, {item["source_id"] for item in knowledge_references})
            break
    analysis_summary = generated.get("summary") if generated else project.get("description", "")
    knowledge_references = [*harness["retrieved_knowledge"], *(knowledge_documents or [])]
    result = {"project_analysis": {"name": project["name"], "genre": project["genre"], "engine": project["engine"], "dimension": project["dimension"], "platform": project["platform"], "content_scale": project["content_scale"], "development_priority": project["goal"], "team_size": len(members), "summary": analysis_summary, "core_loop": generated.get("core_loop", []) if generated else []}, "harness": harness, "tasks": tasks, "assignments": assignments, "member_workload": workload, "schedule": schedule, "validation": validation, "revision_request": revision_request, "case_references": [{"plan_id": case["plan_id"], "project_name": case["project_name"], "summary": case["summary"]} for case in (similar_cases or [])], "knowledge_references": knowledge_references, "ai": {"requested": project["use_ai"], "used": bool(generated), "model": configured_model, "fallback_reason": ai_error}}
    if isinstance(getattr(configured_agent, "last_trace", None), dict):
        result["ai"]["tool_trace"] = copy.deepcopy(configured_agent.last_trace)
    _validate_result(result)
    return result


def refine_plan(payload, agent=None, effort_factors=None, similar_cases=None, knowledge_documents=None):
    original = _require(payload, "input", dict)
    request = _require(payload, "request", str)
    if len(request) > 500:
        raise ValueError("수정 요청은 500자 이하여야 합니다.")
    return create_plan(original, request, agent, effort_factors, similar_cases, knowledge_documents)
