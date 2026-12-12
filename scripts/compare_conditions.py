"""Three-condition comparison promised in the October plan: 5 scenarios x 3 conditions x 3 runs = 45 plans.

  llm         same model and project/team input, one plain request, no retrieval, harness, code assignment or retry
  llm_docs    llm plus the evidence documents GameWeaver used for that scenario in the same round
  gameweaver  the server's planning path (retrieval, web research on knowledge gaps, harness, validation, retries, rule fallback)

Every output is measured with GameWeaver's own validator (planner._validate). Calls the real model (paid); nothing is saved
to the database. Results are written after each run, and a rerun skips the runs already in the output file.
    python scripts/compare_conditions.py [--env PATH] [--runs 3] [--out docs/benchmarks/compare-YYYY-MM-DD.json]
    python scripts/compare_conditions.py --review OUT.json   # only (re)build the blind review files from saved results
"""
import argparse
import json
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from ai_benchmark import SCENARIOS  # noqa: E402
from gameweaver.ai import AIError, PlanningAgent, _output_text  # noqa: E402
from gameweaver.assist import as_documents, knowledge_gaps, research, unfamiliar  # noqa: E402
from gameweaver.planner import _normalize, _schedule, _validate, create_plan  # noqa: E402
from gameweaver.rag import retrieve  # noqa: E402

# Visual novel is left out: it is the third Unity case and repeats the platformer's 2-person team and the roguelike's 4-week 2D setup.
CHOSEN = ["로그라이크 3인 4주", "플랫포머 2인 3주", "RPG 4인 8주", "자료 부족: 리듬 던전", "자료 부족: 고양이 카페"]
CONDITIONS = ("llm", "llm_docs", "gameweaver")
REVIEW_SCENARIOS = ["로그라이크 3인 4주", "RPG 4인 8주", "자료 부족: 리듬 던전"]
CATEGORIES = ("capacity_overrun", "dependency_missing", "dependency_cycle", "duration_overrun", "concentration_70", "mandatory_missing", "other")

BASELINE_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "tasks": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "name": {"type": "string"}, "category": {"type": "string"}, "assignee": {"type": "string"},
                "estimated_hours": {"type": "integer"}, "dependencies": {"type": "array", "items": {"type": "string"}},
                "start_week": {"type": "integer"}, "end_week": {"type": "integer"}, "mandatory": {"type": "boolean"},
                "evidence_source_ids": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["name", "category", "assignee", "estimated_hours", "dependencies", "start_week", "end_week", "mandatory", "evidence_source_ids"],
            "additionalProperties": False,
        }},
    },
    "required": ["summary", "tasks"], "additionalProperties": False,
}
PROJECT_KEYS = ("name", "genre", "engine", "dimension", "platform", "duration_weeks", "goal", "content_scale", "mandatory_features", "description")


def baseline_prompt(project, members, documents):
    """What a team would paste into a general chatbot: the same project and team facts, in plain words."""
    lines = [
        "우리 팀이 게임을 만들려고 해. 아래 프로젝트와 팀 정보로 개발 계획을 짜줘.",
        "업무 목록과 각 업무의 담당자(팀원 이름 그대로), 예상 시간(시간 단위 정수), 선행 업무(다른 업무의 이름), 시작·끝 주차(1주차부터)를 정해줘.",
        "필수 기능은 꼭 업무에 넣고, 팀원마다 주당 가용 시간과 개발 기간 안에 끝나게, 한 사람에게 일이 몰리지 않게 나눠줘. 한국어로 써줘.",
        "프로젝트: " + json.dumps({key: project[key] for key in PROJECT_KEYS if key in project}, ensure_ascii=False),
        "팀원(skills는 0~5 숙련도): " + json.dumps([{"name": m["name"], "skills": m["skills"], "available_hours_per_week": m["available_hours_per_week"]} for m in members], ensure_ascii=False),
    ]
    if documents:
        lines.append("참고 자료(업무에 근거로 쓴 자료가 있으면 그 source_id를 evidence_source_ids에 적어줘): " + json.dumps(documents, ensure_ascii=False))
    else:
        lines.append("참고 자료는 없어. evidence_source_ids는 비워 둬.")
    return "\n".join(lines)


def ask_baseline(project, members, documents):
    """One request, same model/effort/time budget/output cap as GameWeaver's planning call; no tools, no retry."""
    agent, row = PlanningAgent.from_env(), {"status": "ok", "model_calls": 1, "input_tokens": 0, "output_tokens": 0}
    agent.start_run()
    started = time.perf_counter()
    try:
        payload = agent._request({"model": agent.model, "input": [{"role": "user", "content": baseline_prompt(project, members, documents)}], "store": False,
                                  "max_output_tokens": 5000, "text": {"format": {"type": "json_schema", "name": "game_plan", "strict": True, "schema": BASELINE_SCHEMA}}})
        usage = payload.get("usage") or {}
        row.update(input_tokens=usage.get("input_tokens", 0), output_tokens=usage.get("output_tokens", 0))
        if payload.get("status", "completed") != "completed":
            raise ValueError(f"incomplete: {(payload.get('incomplete_details') or {}).get('reason')}")
        raw = json.loads(payload.get("output_text") or _output_text(payload.get("output", [])))
        if not isinstance(raw.get("tasks"), list) or not raw["tasks"]:
            raise ValueError("no tasks")
        row["raw"] = raw
    except AIError as exc:
        row.update(status="api_error", error=f"{agent.last_trace.get('termination_reason')}: {exc}")
    except (ValueError, TypeError, AttributeError, json.JSONDecodeError) as exc:
        row.update(status="format_error", error=str(exc)[:200])
    row["seconds"] = round(time.perf_counter() - started, 1)
    return row


def to_validator_input(raw, members, weeks):
    """Minimal mapping of a chatbot plan onto the validator's inputs. Rules (also in the summary md):
    ids follow list order; a dependency is the id of the first task with that exact (trimmed) name, else 'unresolved:<name>';
    the assignee is matched to a member by trimmed, case-insensitive name, else kept as an unknown member id;
    the schedule is recomputed by GameWeaver's _schedule from hours, dependencies and each member's task order (the same rule
    used for condition 3), and the chatbot's own week numbers are kept only for display and a separate self-reported check."""
    by_name = {}
    for index, item in enumerate(raw["tasks"], 1):
        by_name.setdefault(str(item.get("name", "")).strip(), f"task_{index:02d}")
    member_by_name = {m["name"].strip().casefold(): m["id"] for m in members}
    tasks, assignments = [], []
    for index, item in enumerate(raw["tasks"], 1):
        task_id = f"task_{index:02d}"
        tasks.append({"id": task_id, "name": str(item.get("name", "")).strip(), "category": item.get("category", ""), "required_skills": {},
                      "estimated_hours": item.get("estimated_hours", 0), "mandatory": bool(item.get("mandatory")),
                      "dependencies": [by_name.get(str(value).strip(), f"unresolved:{str(value).strip()}") for value in item.get("dependencies", [])],
                      "evidence_source_ids": item.get("evidence_source_ids", [])})
        assignee = str(item.get("assignee", "")).strip()
        assignments.append({"task_id": task_id, "member_id": member_by_name.get(assignee.casefold(), f"unknown:{assignee}")})
    known = {m["id"] for m in members}
    hours = {task["id"]: task["estimated_hours"] for task in tasks}
    workload = [{"member_id": m["id"], "assigned_hours": sum(hours[a["task_id"]] for a in assignments if a["member_id"] == m["id"]),
                 "available_hours": m["available_hours_per_week"] * weeks} for m in members]
    schedule = _schedule(tasks, [a for a in assignments if a["member_id"] in known], members)
    return tasks, assignments, workload, schedule


def categorize(errors):
    """Count validator messages by kind. Contract (deliverable/acceptance) and evidence-ID errors are kept apart:
    the chatbot format was never asked for deliverables, and citations are measured separately."""
    counts = dict.fromkeys(CATEGORIES, 0) | {"contract_fields": 0, "evidence_invalid": 0}
    for error in errors:
        if "산출물" in error or "완료 기준" in error:
            counts["contract_fields"] += 1
        elif "근거 ID" in error:
            counts["evidence_invalid"] += 1
        elif "가용" in error and "초과" in error:
            counts["capacity_overrun"] += 1
        elif "의존성" in error and "존재하지 않" in error:
            counts["dependency_missing"] += 1
        elif "순환" in error or "자기 자신" in error:
            counts["dependency_cycle"] += 1
        elif "개발 기간을 초과" in error:
            counts["duration_overrun"] += 1
        elif "70%" in error:
            counts["concentration_70"] += 1
        elif "필수 기능이 누락" in error:
            counts["mandatory_missing"] += len(error.split(":", 1)[1].split(","))
        else:
            counts["other"] += 1
    counts["violations"] = sum(counts[key] for key in CATEGORIES)
    return counts


def coverage(features, task_names):
    """exact = the validator's rule (a task named exactly like the feature); loose also accepts a task name containing it."""
    names = [name.strip().casefold() for name in task_names]
    exact = sum(feature.casefold() in names for feature in features)
    loose = sum(any(feature.casefold() in name for name in names) for feature in features)
    return exact / len(features), loose / len(features)


def measure(tasks, assignments, workload, schedule, members, project, supplied_ids):
    validation = _validate(tasks, assignments, workload, members, project, schedule, supplied_ids)
    exact, loose = coverage(project["mandatory_features"], [task["name"] for task in tasks])
    cited = [task for task in tasks if task.get("evidence_source_ids")]
    return {**categorize(validation["errors"]), "errors": validation["errors"], "tasks": len(tasks),
            "hours": sum(task["estimated_hours"] for task in tasks), "requirement_exact": exact, "requirement_loose": loose,
            "cited_task_rate": round(len(cited) / max(len(tasks), 1), 2),
            "valid_cited_task_rate": round(sum(set(task["evidence_source_ids"]) <= supplied_ids for task in cited) / max(len(tasks), 1), 2),
            "end_week": max((item["end_week"] for item in schedule), default=0)}


def run_gameweaver(project, members):
    """Same path as the server (app.py): retrieve, research when knowledge is missing, then create_plan."""
    payload = {"project": {**project, "platform": "PC", "content_scale": "소규모", "use_ai": True}, "members": members}
    normalized = _normalize(payload)["project"]
    row, started = {"status": "ok"}, time.perf_counter()
    documents, research_tokens = [], 0
    gaps = knowledge_gaps(normalized, retrieve(normalized), [], members)
    if gaps:
        agent = PlanningAgent.from_env()
        try:
            documents = as_documents(research(normalized, agent, unfamiliar(normalized, members)))
        except AIError as exc:
            row["research_error"] = str(exc)
        research_tokens = agent.last_trace.get("input_tokens", 0) + agent.last_trace.get("output_tokens", 0)
    agent = PlanningAgent.from_env()
    plan = create_plan(payload, agent=agent, knowledge_documents=documents)
    trace = plan["ai"].get("tool_trace") or {}
    names = {m["id"]: m["name"] for m in members}
    week = {item["task_id"]: item for item in plan["schedule"]}
    assignee = {item["task_id"]: names.get(item["member_id"], item["member_id"]) for item in plan["assignments"]}
    row.update({
        "seconds": round(time.perf_counter() - started, 1), "ai_used": plan["ai"]["used"], "fallback": plan["ai"].get("fallback_reason"),
        "termination": trace.get("termination_reason"), "model_calls": trace.get("model_calls", 0), "tool_calls": trace.get("tool_calls", 0),
        "input_tokens": trace.get("input_tokens", 0), "output_tokens": trace.get("output_tokens", 0), "research_tokens": research_tokens,
        "research_items": len(documents),
        "documents": [{key: value for key, value in item.items() if key not in ("retrieval_method", "retrieval_warning")} for item in plan["knowledge_references"]],
        # Display form shared with the chatbot conditions (blind review); weeks are 1-based like the chatbot's.
        "display": [{"name": t["name"], "assignee": assignee.get(t["id"], ""), "estimated_hours": t["estimated_hours"],
                     "dependencies": [next((x["name"] for x in plan["tasks"] if x["id"] == d), d) for d in t["dependencies"]],
                     "start_week": int(week[t["id"]]["start_week"]) + 1 if t["id"] in week else None,
                     "end_week": max(int(-(-week[t["id"]]["end_week"] // 1)), 1) if t["id"] in week else None} for t in plan["tasks"]],
    })
    supplied = {item["source_id"] for item in plan["knowledge_references"]}
    row["metrics"] = measure(plan["tasks"], plan["assignments"], plan["member_workload"], plan["schedule"], members, normalized, supplied)
    return row


def run_baseline(project, members, documents):
    normalized = _normalize({"project": {**project, "platform": "PC", "content_scale": "소규모"}, "members": members})["project"]
    row = ask_baseline(normalized, members, documents)
    if row["status"] == "ok":
        tasks, assignments, workload, schedule = to_validator_input(row["raw"], members, normalized["duration_weeks"])
        row["metrics"] = measure(tasks, assignments, workload, schedule, members, normalized, {item["source_id"] for item in documents})
        row["self_reported_overrun"] = any(item.get("end_week", 0) > normalized["duration_weeks"] for item in row["raw"]["tasks"])
        row["self_check"] = self_check(row["raw"], members)
        row["display"] = [{key: item.get(key) for key in ("name", "assignee", "estimated_hours", "dependencies", "start_week", "end_week")} for item in row["raw"]["tasks"]]
    return row


def self_check(raw, members):
    """Checks the chatbot's own week numbers instead of GameWeaver's recomputed schedule:
    a task's hours are spread evenly over its start..end weeks, and a member-week above the member's weekly hours is an overload;
    a task starting before a prerequisite's end week (same week allowed) is an order break."""
    hours = {m["name"].strip().casefold(): m["available_hours_per_week"] for m in members}
    end = {str(t["name"]).strip(): t["end_week"] for t in raw["tasks"]}
    load, breaks = {}, 0
    for task in raw["tasks"]:
        start, finish = task["start_week"], max(task["end_week"], task["start_week"])
        for week in range(start, finish + 1):
            key = (str(task["assignee"]).strip().casefold(), week)
            load[key] = load.get(key, 0) + task["estimated_hours"] / (finish - start + 1)
        breaks += sum(start < end.get(str(name).strip(), 0) for name in task["dependencies"])
    return {"overloaded_member_weeks": sum(value > hours.get(member, 0) + 1e-9 for (member, _), value in load.items()), "order_breaks": breaks}


def _stats(values):
    values = [value for value in values if value is not None]
    if not values:
        return None
    return {"mean": round(statistics.mean(values), 2), "min": min(values), "max": max(values)}


def summarize(runs):
    """Per condition over all runs. A failed run (no plan) counts as 0% requirement coverage and as not usable;
    violation counts can only be averaged over the plans that exist, so the failure count is always shown next to them."""
    result = {}
    for condition in CONDITIONS:
        rows = [row for row in runs if row["condition"] == condition]
        planned = [row for row in rows if row.get("metrics")]
        result[condition] = {
            "runs": len(rows), "failures": len(rows) - len(planned),
            "failure_kinds": sorted({row["status"] for row in rows if not row.get("metrics")}),
            "ai_fallbacks": sum(row.get("ai_used") is False for row in rows),
            "violation_free_runs": sum(row["metrics"]["violations"] == 0 for row in planned),
            "violations": _stats([row["metrics"]["violations"] for row in planned]),
            "violations_by_kind": {key: sum(row["metrics"][key] for row in planned) for key in CATEGORIES},
            "contract_field_errors": sum(row["metrics"]["contract_fields"] for row in planned),
            "evidence_invalid": sum(row["metrics"]["evidence_invalid"] for row in planned),
            "requirement_exact": round(sum(row["metrics"]["requirement_exact"] for row in planned) / max(len(rows), 1), 2),
            "requirement_loose": round(sum(row["metrics"]["requirement_loose"] for row in planned) / max(len(rows), 1), 2),
            "cited_task_rate": _stats([row["metrics"]["cited_task_rate"] for row in planned]),
            "valid_cited_task_rate": _stats([row["metrics"]["valid_cited_task_rate"] for row in planned]),
            "seconds": _stats([row.get("seconds") for row in rows]),
            "tokens": _stats([row.get("input_tokens", 0) + row.get("output_tokens", 0) + row.get("research_tokens", 0) for row in rows]),
            "tasks": _stats([row["metrics"]["tasks"] for row in planned]),
            "self_reported_overrun_runs": sum(bool(row.get("self_reported_overrun")) for row in planned),
            "self_check_runs_with_overload": sum(row.get("self_check", {}).get("overloaded_member_weeks", 0) > 0 for row in planned),
            "self_check_runs_with_order_break": sum(row.get("self_check", {}).get("order_breaks", 0) > 0 for row in planned),
        }
    by_scenario = {}
    for row in runs:
        cell = by_scenario.setdefault(row["scenario"], {}).setdefault(row["condition"], [])
        cell.append(row)
    table = {scenario: {condition: {
        "failures": sum(not row.get("metrics") for row in rows),
        "violations": [row["metrics"]["violations"] if row.get("metrics") else None for row in rows],
        "requirement_exact": round(sum(row["metrics"]["requirement_exact"] for row in rows if row.get("metrics")) / len(rows), 2),
        "seconds_mean": round(statistics.mean(row.get("seconds", 0) for row in rows), 1)}
        for condition, rows in cells.items()} for scenario, cells in by_scenario.items()}
    return {"by_condition": result, "by_scenario": table}


def build_review(runs, directory, seed=20261212):
    """Blind review: run 1 of each condition for the review scenarios (fixed in advance, never picked by result), shuffled to A/B/C.
    Only the columns every condition has are shown, so citations or deliverables cannot reveal the condition."""
    rng, key, parts = random.Random(seed), {}, ["# 개발 계획 블라인드 검토 자료", "",
        "세 계획(A·B·C)은 같은 프로젝트·팀 입력으로 서로 다른 방법이 만든 결과입니다. 어떤 방법인지는 알리지 않습니다.",
        "각 계획을 읽고 아래 평가 양식을 채워 주세요. 표의 주차는 계획이 적어 낸 값이며 검증하지 않은 그대로입니다.", ""]
    for scenario in REVIEW_SCENARIOS:
        label, project, members = next(item for item in SCENARIOS if item[0] == scenario)
        letters = list(CONDITIONS)
        rng.shuffle(letters)
        key[scenario] = dict(zip("ABC", letters))
        parts += [f"## {scenario}", "", f"- 프로젝트: {project['name']} — {project['description']}",
                  f"- {project['genre']} / {project['engine']} / {project['dimension']} / {project['duration_weeks']}주 / 목표 {project['goal']}",
                  f"- 필수 기능: {', '.join(project['mandatory_features'])}",
                  "- 팀: " + ", ".join(f"{m['name']}({', '.join(f'{k} {v}' for k, v in m['skills'].items())}; 주 {m['available_hours_per_week']}시간)" for m in members), ""]
        for letter, condition in key[scenario].items():
            row = next((r for r in runs if r["scenario"] == scenario and r["condition"] == condition and r["run"] == 1), None)
            parts += [f"### 계획 {letter}", ""]
            if not row or not row.get("display"):
                parts += ["이 계획은 생성에 실패해 결과가 없습니다.", ""]
                continue
            parts += ["| # | 업무 | 담당자 | 예상 시간 | 선행 업무 | 주차 |", "|---|---|---|---|---|---|"]
            for index, task in enumerate(row["display"], 1):
                weeks = f"{task['start_week']}~{task['end_week']}주차" if task.get("start_week") is not None else "-"
                parts.append(f"| {index} | {task['name']} | {task['assignee']} | {task['estimated_hours']} | {', '.join(task['dependencies']) or '-'} | {weeks} |")
            parts.append("")
    parts += ["---", "", "# 평가 양식", "", "검토자: ________  (계획마다 한 줄씩, 읽기 시작한 시각과 끝난 시각으로 걸린 분을 적어 주세요)", "",
              "| 시나리오 | 계획 | 유용성(1~5) | 바로 쓸 수 있는가(예 / 조금 고치면 / 아니오) | 고칠 곳 | 검토에 걸린 시간(분) |", "|---|---|---|---|---|---|"]
    parts += [f"| {scenario} | {letter} |  |  |  |  |" for scenario in REVIEW_SCENARIOS for letter in "ABC"]
    parts += ["", "유용성: 1 = 쓸 수 없음, 3 = 고치면 쓸 만함, 5 = 그대로 팀에 공유할 수 있음."]
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "review.md").write_text("\n".join(parts) + "\n", encoding="utf-8")
    names = {"llm": "① 검색 없는 LLM", "llm_docs": "② 같은 자료를 준 LLM", "gameweaver": "③ GameWeaver 전체"}
    (directory / "answer-key.json").write_text(json.dumps({"seed": seed, "run": 1, "key": {s: {k: names[v] for k, v in m.items()} for s, m in key.items()}},
                                                          ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", default=str(ROOT / ".env"))
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--out", default=str(ROOT / "docs" / "benchmarks" / f"compare-{time.strftime('%Y-%m-%d')}.json"))
    parser.add_argument("--review", help="only rebuild blind review files from this saved result")
    args = parser.parse_args()
    if args.review:  # no API calls: re-score the chatbot plans from their saved raw output, then rebuild the review files
        path = Path(args.review)
        saved = json.loads(path.read_text(encoding="utf-8"))
        members = {label: team for label, _, team in SCENARIOS}
        for row in saved["runs"]:
            if row.get("raw"):
                row["self_check"] = self_check(row["raw"], members[row["scenario"]])
        saved["summary"] = summarize(saved["runs"])
        path.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
        build_review(saved["runs"], path.parent / "blind-review")
        return
    from gameweaver.config import load_env
    load_env(args.env)
    agent = PlanningAgent.from_env()
    if not agent:
        sys.exit("OPENAI_API_KEY가 필요합니다.")
    output = Path(args.out)
    saved = json.loads(output.read_text(encoding="utf-8")) if output.exists() else {}
    runs = saved.get("runs", [])
    done = {(row["scenario"], row["condition"], row["run"]) for row in runs}
    scenarios = [item for item in SCENARIOS if item[0] in CHOSEN]
    for run in range(1, args.runs + 1):
        for label, project, members in scenarios:
            documents = next((row["documents"] for row in runs if row["scenario"] == label and row["condition"] == "gameweaver" and row["run"] == run), None)
            # gameweaver first in each round so llm_docs gets exactly the evidence it used (retrieval, tool searches, web research).
            for condition in ("gameweaver", "llm_docs", "llm"):
                if (label, condition, run) in done:
                    continue
                print(f"[{run}] {label} / {condition} …", flush=True)
                try:
                    if condition == "gameweaver":
                        row = run_gameweaver(project, members)
                        documents = row["documents"]
                    else:
                        row = run_baseline(project, members, (documents or []) if condition == "llm_docs" else [])
                except Exception as exc:  # recorded as a failure, never dropped
                    row = {"status": "crash", "error": f"{type(exc).__name__}: {exc}"[:300]}
                row = {"scenario": label, "condition": condition, "run": run, **row}
                runs.append(row)
                metrics = row.get("metrics") or {}
                print("   ", json.dumps({"status": row["status"], "violations": metrics.get("violations"), "req": metrics.get("requirement_exact"),
                                         "seconds": row.get("seconds")}, ensure_ascii=False), flush=True)
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps({"run_at": saved.get("run_at", time.strftime("%Y-%m-%dT%H:%M:%S%z")), "model": agent.model,
                                              "reasoning_effort": agent.reasoning_effort, "time_budget_seconds": agent.timeout, "scenarios": CHOSEN,
                                              "summary": summarize(runs), "runs": runs}, ensure_ascii=False, indent=2), encoding="utf-8")
    build_review(runs, output.parent / "blind-review")
    print(json.dumps(summarize(runs)["by_condition"], ensure_ascii=False, indent=2))
    print(f"저장: {output}")


if __name__ == "__main__":
    main()
