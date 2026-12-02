"""AI benchmark for GameWeaver: plan generation, auto web research and conversational intake on fixed scenarios.

Calls the real model (paid) through the same functions the server uses and writes one JSON report:
    python scripts/ai_benchmark.py [output.json]
Nothing is saved to the database. Scenarios are fixed so runs can be compared over time.
"""
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gameweaver.config import load_env  # noqa: E402

load_env(ROOT / ".env")

from gameweaver.ai import AIError, PlanningAgent  # noqa: E402
from gameweaver.assist import as_documents, knowledge_gaps, research, unfamiliar  # noqa: E402
from gameweaver.intake import intake_turn  # noqa: E402
from gameweaver.planner import _normalize, create_plan  # noqa: E402
from gameweaver.rag import retrieve  # noqa: E402


def member(index, name, skills, hours):
    return {"id": f"member_{index:02d}", "name": name, "skills": skills, "available_hours_per_week": hours}


SCENARIOS = [
    ("로그라이크 3인 4주", {"name": "보스 러시", "genre": "Roguelike", "engine": "Unity", "dimension": "2D", "duration_weeks": 4, "goal": "MVP",
                       "mandatory_features": ["Boss Battle"], "description": "방을 돌파하며 강화를 쌓고 보스를 잡는 로그라이크"},
     [member(1, "우석", {"Programming": 4, "Unity": 3}, 12), member(2, "민지", {"Art": 4, "Animation": 3}, 10), member(3, "현우", {"Game Design": 4, "Programming": 1}, 8)]),
    ("플랫포머 2인 3주", {"name": "점프 연구소", "genre": "Platformer", "engine": "Godot", "dimension": "2D", "duration_weeks": 3, "goal": "학습",
                      "mandatory_features": ["Game Feel Pass"], "description": "점프 감각을 다듬는 짧은 플랫포머"},
     [member(1, "가람", {"Programming": 3, "Godot": 2}, 10), member(2, "나래", {"Level Design": 3, "Art": 3}, 8)]),
    ("RPG 4인 8주", {"name": "별의 기록", "genre": "RPG", "engine": "Unity", "dimension": "3D", "duration_weeks": 8, "goal": "포트폴리오",
                   "mandatory_features": ["Quest & Dialogue", "Inventory"], "description": "마을과 던전을 오가며 퀘스트를 푸는 3D RPG"},
     [member(1, "도윤", {"Programming": 4, "Unity": 4}, 12), member(2, "서아", {"Art": 4, "Animation": 3}, 10),
      member(3, "하준", {"Game Design": 4, "Writing": 3}, 10), member(4, "지유", {"UI": 4, "Testing": 3}, 8)]),
    ("비주얼 노벨 2인 4주", {"name": "비 오는 정류장", "genre": "Visual Novel", "engine": "Unity", "dimension": "2D", "duration_weeks": 4, "goal": "공모전",
                        "mandatory_features": ["Branching Scenario"], "description": "선택에 따라 결말이 갈리는 짧은 비주얼 노벨"},
     [member(1, "은서", {"Writing": 4, "Game Design": 3}, 10), member(2, "태오", {"Programming": 3, "UI": 3, "Unity": 3}, 10)]),
    ("자료 부족: 리듬 던전", {"name": "리듬 던전", "genre": "기타", "engine": "Godot", "dimension": "2D", "duration_weeks": 4, "goal": "공모전",
                         "mandatory_features": ["리듬 판정", "Boss Battle"], "description": "박자에 맞춰 이동하고 공격하는 리듬 던전 크롤러"},
     [member(1, "시우", {"Programming": 4, "Godot": 3}, 12), member(2, "유나", {"Art": 3, "Sound": 4}, 10), member(3, "준", {"Game Design": 3}, 8)]),
    ("자료 부족: 고양이 카페", {"name": "고양이 카페", "genre": "Simulation", "engine": "Godot", "dimension": "2D", "duration_weeks": 6, "goal": "MVP",
                          "mandatory_features": ["손님 취향 매칭", "Management UI"], "description": "고양이와 손님 취향을 맞춰 카페를 키우는 경영 시뮬레이션"},
     [member(1, "로아", {"Programming": 3, "Godot": 3}, 10), member(2, "이안", {"Art": 4, "UI": 3}, 10), member(3, "다온", {"Game Design": 4, "Data": 2}, 8)]),
]

CONVERSATIONS = [
    ("정보를 한 번에 많이 줌", ["친구 셋이랑 4주 동안 유니티 2D 로그라이크 만들고 싶어. MVP로 보스전은 꼭 넣을래",
                         "우석은 프로그래밍 주 12시간, 민지는 그림 주 10시간, 현우는 기획 주 8시간"]),
    ("모호하게 시작하고 '너가 정해줘'", ["3D 뱀파이어 서바이벌 같은 거 만들고 싶어", "너가 정해줘", "너가 정해줘"]),
    ("중간에 다른 게임으로 바꿈", ["2D 퍼즐 게임 만들래", "ㄴㄴ 다른 게임 할래. 3D 액션으로 6주 동안 포트폴리오용"]),
]
CONVERSATION_TEAM = "도윤 프로그래밍 주 12시간, 서아 그림이랑 애니메이션 주 10시간"
MAX_TURNS = 12


def run_plan(label, project, members):
    payload = {"project": {**project, "platform": "PC", "content_scale": "소규모", "use_ai": True}, "members": members}
    normalized = _normalize(payload)["project"]
    row = {"scenario": label, "genre": project["genre"], "team": len(members), "weeks": project["duration_weeks"]}
    started = time.perf_counter()
    retrieved = retrieve(normalized)
    gaps = knowledge_gaps(normalized, retrieved, [], members)
    documents, row["research"] = [], None
    if gaps:
        agent, research_started = PlanningAgent.from_env(), time.perf_counter()
        try:
            found = research(normalized, agent, unfamiliar(normalized, members))
        except AIError as exc:
            found, row["research_error"] = [], str(exc)
        row["research"] = {"reasons": gaps, "items": len(found), "https": sum(item["url"].startswith("https://") for item in found),
                           "seconds": round(time.perf_counter() - research_started, 1),
                           "tokens": agent.last_trace.get("input_tokens", 0) + agent.last_trace.get("output_tokens", 0)}
        documents = as_documents(found)
    agent = PlanningAgent.from_env()
    plan_started = time.perf_counter()
    plan = create_plan(payload, agent=agent, knowledge_documents=documents)
    trace = plan["ai"].get("tool_trace") or {}
    tasks = plan["tasks"]
    names = {task["name"].casefold() for task in tasks}
    row.update({
        "ai_used": plan["ai"]["used"], "valid": plan["validation"]["valid"], "errors": plan["validation"]["errors"][:2],
        "termination": trace.get("termination_reason"), "model_calls": trace.get("model_calls", 0), "tool_calls": trace.get("tool_calls", 0),
        "input_tokens": trace.get("input_tokens", 0), "output_tokens": trace.get("output_tokens", 0),
        "plan_seconds": round(time.perf_counter() - plan_started, 1), "total_seconds": round(time.perf_counter() - started, 1),
        "tasks": len(tasks), "hours": sum(task["estimated_hours"] for task in tasks),
        "mandatory_covered": sum(feature.casefold() in names for feature in project["mandatory_features"]), "mandatory_total": len(project["mandatory_features"]),
        "cited_tasks": sum(bool(task.get("evidence_source_ids")) for task in tasks),
        "web_cited_tasks": sum(any(str(source).startswith("web-") for source in task.get("evidence_source_ids", [])) for task in tasks),
        "fallback": plan["ai"].get("fallback_reason"),
    })
    return row


def run_conversation(label, opening):
    agent, messages, draft, assumed, review = PlanningAgent.from_env(), [], None, [], False
    row = {"conversation": label, "turns": 0, "done": False, "errors": 0, "tokens": 0, "flagged_unsaid": set(), "seconds": 0.0}
    scripted, team_sent, last = list(opening), False, {"missing": [], "quick_replies": []}
    while row["turns"] < MAX_TURNS and not row["done"]:
        if scripted:
            text = scripted.pop(0)
        elif review:
            text = "좋아요"
        elif not team_sent and any("팀원" in item for item in last["missing"]):
            text, team_sent = CONVERSATION_TEAM, True
        else:
            text = last["quick_replies"][0] if last["quick_replies"] else "너가 정해줘"
        messages.append({"role": "user", "content": text})
        started = time.perf_counter()
        try:
            last = intake_turn({"messages": messages, "draft": draft, "assumed": assumed, "review_asked": review}, agent)
        except AIError:
            row["errors"] += 1
            messages.pop()
            continue
        finally:
            row["seconds"] += time.perf_counter() - started
            row["turns"] += 1
        row["tokens"] += agent.last_trace.get("input_tokens", 0) + agent.last_trace.get("output_tokens", 0)
        messages.append({"role": "assistant", "content": last["reply"]})
        draft, assumed, review, row["done"] = last["draft"], last["assumed"], last["review_asked"], last["done"]
        row["flagged_unsaid"].update(assumed)
    row["flagged_unsaid"] = sorted(row["flagged_unsaid"])
    row["seconds"] = round(row["seconds"], 1)
    row["seconds_per_turn"] = round(row["seconds"] / max(row["turns"], 1), 1)
    return row


def main():
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "benchmarks" / f"ai-{time.strftime('%Y-%m-%d')}.json"
    agent = PlanningAgent.from_env()
    if not agent:
        sys.exit("OPENAI_API_KEY가 필요합니다.")
    retrieve(_normalize({"project": SCENARIOS[0][1] | {"use_ai": True}, "members": SCENARIOS[0][2]})["project"])  # load the search model first
    plans, conversations = [], []
    for label, project, members in SCENARIOS:
        print(f"[계획] {label} …", flush=True)
        plans.append(run_plan(label, project, members))
        print("   ", json.dumps({k: plans[-1][k] for k in ("ai_used", "valid", "model_calls", "plan_seconds", "total_seconds")}, ensure_ascii=False), flush=True)
    for label, opening in CONVERSATIONS:
        print(f"[대화] {label} …", flush=True)
        conversations.append(run_conversation(label, opening))
        print("   ", json.dumps({k: conversations[-1][k] for k in ("turns", "done", "seconds", "flagged_unsaid")}, ensure_ascii=False), flush=True)
    ai_plans = [row for row in plans if row["ai_used"]]
    summary = {
        "model": agent.model, "reasoning_effort": agent.reasoning_effort, "ai_budget_seconds": agent.timeout,
        "plan_success": f"{sum(row['ai_used'] and row['valid'] for row in plans)}/{len(plans)}",
        "plan_seconds_median": statistics.median(row["plan_seconds"] for row in plans),
        "plan_seconds_max": max(row["plan_seconds"] for row in plans),
        "model_calls_mean": round(statistics.mean(row["model_calls"] for row in plans), 2),
        "tokens_per_plan_mean": round(statistics.mean(row["input_tokens"] + row["output_tokens"] for row in plans)),
        "citation_rate": round(sum(row["cited_tasks"] for row in ai_plans) / max(sum(row["tasks"] for row in ai_plans), 1), 2),
        "research_runs": sum(row["research"] is not None for row in plans),
        "intake_done": f"{sum(row['done'] for row in conversations)}/{len(conversations)}",
        "intake_turns_median": statistics.median(row["turns"] for row in conversations),
        "intake_seconds_per_turn_median": statistics.median(row["seconds_per_turn"] for row in conversations),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({"run_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "summary": summary, "plans": plans, "conversations": conversations},
                                 ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"저장: {output}")


if __name__ == "__main__":
    main()
