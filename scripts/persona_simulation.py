"""Persona simulation: 10 fictional team leads (one per genre mix) use GameWeaver end to end with the real model.

Synthetic test, not a user study: the same model family plays the user and the reviewer, so scores show fit to the profile, not real demand.
Each persona is played by the model from a fixed profile: it chats through the conversational intake, the service
builds a plan from the resulting draft, and the persona then reviews that plan.
    python scripts/persona_simulation.py [output.json] [persona_id ...]
Nothing is saved to the database. Results are written after every persona so a stopped run keeps what it finished.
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
from gameweaver.assist import _ask, as_documents, knowledge_gaps, research, unfamiliar  # noqa: E402
from gameweaver.intake import intake_turn, missing  # noqa: E402
from gameweaver.planner import _normalize, create_plan  # noqa: E402
from gameweaver.rag import retrieve  # noqa: E402

MAX_TURNS = 14


def team(*members):
    return [{"name": name, "skills": skills, "hours": hours} for name, skills, hours in members]


# Fictional people. `truth` is what the persona knows; the intake has to get it out of them in conversation.
PERSONAS = [
    {"id": "P01", "label": "로그라이크·말수 적은 팀장", "style": "짧게 끊어 말하고 물어본 것만 답함",
     "pain": "지난 프로젝트에서 아트 담당 한 명에게 일이 몰려 마감을 넘김",
     "opening": "로그라이크 만들려고",
     "truth": {"genre": "Roguelike", "engine": "Unity", "dimension": "2D", "platform": "PC", "duration_weeks": 6, "goal": "공모전",
               "mandatory": ["보스전"], "idea": "던전을 내려가며 카드로 스킬을 조합하는 로그라이크",
               "team": team(("서진", {"Programming": 4, "Unity": 3}, 12), ("하은", {"Art": 4, "Animation": 2}, 10), ("민규", {"Game Design": 3, "Sound": 2}, 6))}},
    {"id": "P02", "label": "RPG·의욕 넘치는 5인 팀", "style": "말이 길고 하고 싶은 기능을 많이 늘어놓음",
     "pain": "범위가 커서 매번 절반도 못 만들고 끝남",
     "opening": "언리얼로 오픈월드 느낌 나는 3D RPG 만들 거야! 퀘스트랑 인벤토리, 전투, 대화 다 넣고 싶어",
     "truth": {"genre": "RPG", "engine": "Unreal Engine", "dimension": "3D", "platform": "PC", "duration_weeks": 10, "goal": "포트폴리오",
               "mandatory": ["퀘스트와 대화", "인벤토리"], "idea": "작은 섬 마을과 던전 두 개를 오가는 3D 액션 RPG",
               "team": team(("도현", {"Programming": 4, "Unreal Engine": 3}, 15), ("수빈", {"Programming": 3, "UI": 3}, 10), ("예린", {"Art": 4, "3D Modeling": 4}, 12),
                            ("지호", {"Animation": 3, "Art": 2}, 8), ("채원", {"Game Design": 4, "Writing": 4}, 10))}},
    {"id": "P03", "label": "퍼즐·처음 해 보는 2인", "style": "용어를 잘 몰라서 되묻고, 실력을 낮게 말함",
     "pain": "무엇부터 해야 할지 몰라 첫 주를 날림",
     "opening": "게임 처음 만들어 보는데 간단한 퍼즐 게임 하고 싶어요",
     "truth": {"genre": "Puzzle", "engine": "Godot", "dimension": "2D", "platform": "Web", "duration_weeks": 3, "goal": "학습",
               "mandatory": ["스테이지 10개"], "idea": "빛을 반사시켜 목표에 닿게 하는 거울 퍼즐",
               "team": team(("나연", {"Programming": 2, "Godot": 1}, 8), ("태민", {"Art": 2, "Level Design": 2}, 6))}},
    {"id": "P04", "label": "플랫포머·모바일 출시 목표 4인", "style": "목표가 분명하고 숫자로 말함",
     "pain": "모바일 빌드와 터치 조작을 마지막에 붙이다 다 망가짐",
     "opening": "4명이서 8주 동안 유니티로 2D 플랫포머 만들어서 구글 플레이에 올리는 게 목표야",
     "truth": {"genre": "Platformer", "engine": "Unity", "dimension": "2D", "platform": "Mobile", "duration_weeks": 8, "goal": "완성작",
               "mandatory": ["터치 조작", "스테이지 선택"], "idea": "벽 점프로 탑을 오르는 원버튼에 가까운 플랫포머",
               "team": team(("준혁", {"Programming": 4, "Unity": 4}, 14), ("소희", {"Programming": 2, "UI": 3}, 8), ("현서", {"Art": 4, "Animation": 3}, 10),
                            ("우진", {"Level Design": 3, "Testing": 3}, 8))}},
    {"id": "P05", "label": "비주얼 노벨·작가 중심 2인", "style": "스토리 설명은 길게, 기술 이야기는 잘 모름",
     "pain": "프로그래머가 시간이 적어 분기 시스템이 늦게 나옴",
     "opening": "공모전에 낼 비주얼 노벨 쓰고 있어요. 분기가 세 갈래로 나뉘는 이야기예요",
     "truth": {"genre": "Visual Novel", "engine": "Unity", "dimension": "2D", "platform": "PC", "duration_weeks": 4, "goal": "공모전",
               "mandatory": ["분기 시나리오", "세이브·로드"], "idea": "폐교에 남은 세 학생의 기억을 따라가는 미스터리 비주얼 노벨",
               "team": team(("가윤", {"Writing": 5, "Game Design": 3}, 15), ("시후", {"Programming": 3, "Unity": 3, "UI": 2}, 5))}},
    {"id": "P06", "label": "시뮬레이션·꼼꼼한 기획자", "style": "질문에 정확히 답하고 확인을 자주 요청함",
     "pain": "밸런스 데이터 작업이 일정에 안 잡혀서 막판에 숫자를 대충 넣음",
     "opening": "가게 경영 시뮬레이션을 만들려고 합니다. 기간은 6주, 목표는 MVP입니다",
     "truth": {"genre": "Simulation", "engine": "Godot", "dimension": "2D", "platform": "PC", "duration_weeks": 6, "goal": "MVP",
               "mandatory": ["경영 UI", "손님 수요 변화"], "idea": "골목 빵집을 운영하며 재료와 메뉴를 관리하는 경영 시뮬레이션",
               "team": team(("민서", {"Game Design": 4, "Data": 3}, 10), ("재윤", {"Programming": 3, "Godot": 3}, 12), ("다은", {"Art": 3, "UI": 3}, 8))}},
    {"id": "P07", "label": "액션·짧은 기간 큰 욕심", "style": "자신감이 넘치고 기간이 짧다는 걸 인정하지 않음",
     "pain": "포트폴리오 마감이 정해져 있는데 매번 전투만 만들다 끝남",
     "opening": "6주 안에 3D 액션 게임 포트폴리오 뽑아야 해. 콤보 전투랑 보스 두 마리 넣을 거야",
     "truth": {"genre": "Action", "engine": "Unity", "dimension": "3D", "platform": "PC", "duration_weeks": 6, "goal": "포트폴리오",
               "mandatory": ["콤보 전투", "보스전"], "idea": "검과 회피 중심의 짧은 3D 보스 러시 액션",
               "team": team(("건우", {"Programming": 4, "Unity": 3}, 12), ("유진", {"3D Modeling": 3, "Animation": 3}, 10), ("동하", {"Game Design": 3, "VFX": 2}, 8),
                            ("세아", {"Sound": 3, "UI": 2}, 5))}},
    {"id": "P08", "label": "리듬 게임·자료 부족 장르", "style": "평범하게 대화하지만 장르 설명을 자세히 함",
     "pain": "리듬 판정 같은 낯선 기능은 참고 자료가 없어 시간 추정이 다 틀림",
     "opening": "박자에 맞춰 공격하는 리듬 액션 게임 만들고 싶어. 고도 엔진으로",
     "truth": {"genre": "기타", "engine": "Godot", "dimension": "2D", "platform": "PC", "duration_weeks": 5, "goal": "공모전",
               "mandatory": ["리듬 판정", "곡 3개"], "idea": "음악 박자에 맞춰 이동·공격하는 횡스크롤 리듬 액션",
               "team": team(("하람", {"Programming": 4, "Godot": 3}, 12), ("윤슬", {"Sound": 4, "Game Design": 2}, 10), ("이준", {"Art": 3, "Animation": 3}, 8))}},
    {"id": "P09", "label": "호러·모호하게 시작하는 2인", "style": "처음엔 막연하고 '잘 모르겠어, 정해줘'를 자주 말함",
     "pain": "아이디어만 이야기하다 개발을 시작하지 못함",
     "opening": "무서운 게임 하나 만들어 보고 싶은데 뭘 정해야 할지 모르겠어",
     "truth": {"genre": "기타", "engine": "Unreal Engine", "dimension": "3D", "platform": "PC", "duration_weeks": 4, "goal": "학습",
               "mandatory": ["추격 AI"], "idea": "정전된 기숙사에서 손전등으로 탈출하는 1인칭 호러",
               "team": team(("지안", {"Programming": 3, "Unreal Engine": 2}, 10), ("서율", {"Art": 3, "Sound": 3}, 8))}},
    {"id": "P10", "label": "RPG·6인 동아리 장기 프로젝트", "style": "팀원 정보를 한 번에 길게 붙여 넣음",
     "pain": "사람이 많아도 프로그래머 한 명이 병목이 됨",
     "opening": "동아리 6명이서 12주 동안 모바일 2D 수집형 RPG 만들어요. 팀원은 나중에 알려 줄게요",
     "truth": {"genre": "RPG", "engine": "Unity", "dimension": "2D", "platform": "Mobile", "duration_weeks": 12, "goal": "완성작",
               "mandatory": ["캐릭터 수집", "턴제 전투"], "idea": "요정을 모아 편성하는 턴제 수집형 RPG",
               "team": team(("태윤", {"Programming": 4, "Unity": 4}, 12), ("미르", {"Programming": 2, "Data": 3}, 8), ("하린", {"Art": 4}, 10),
                            ("도윤", {"Art": 3, "Animation": 3}, 8), ("은호", {"Game Design": 4, "Writing": 3}, 10), ("예준", {"UI": 3, "Testing": 3}, 6))}},
]

USER_INSTRUCTIONS = """너는 게임 개발 팀장 역할을 맡은 시뮬레이션 사용자다. PROFILE이 너가 아는 사실의 전부다.
- 한국어 채팅 말투로 1~3문장만 쓴다. STYLE의 말투를 따른다.
- SERVICE_JUST_ASKED가 방금 서비스가 너에게 한 말이다. 거기서 물은 것에 먼저 답하고, 이미 한 말을 되풀이하지 않는다.
- 질문받은 것 위주로 답하고, PROFILE에 없는 것을 물으면 그럴듯하게 짧게 답하거나 "잘 모르겠어, 정해줘"라고 한다.
- 팀원 정보를 물으면 이름, 잘하는 것(1~5 수준을 말로), 주당 가능 시간을 PROFILE 그대로 알려 준다.
- 상대가 요약을 보여 주고 확인을 구하면 PROFILE과 비교해서, 맞으면 "좋아"류로 동의하고 틀린 부분이 있으면 그것만 고쳐 달라고 한다.
- PROFILE과 다른 사실을 지어내지 않는다."""

REVIEW_INSTRUCTIONS = """너는 PROFILE의 게임 개발 팀장이다. 방금 서비스가 만든 팀 업무 계획(PLAN)을 받았다.
PAIN(이 팀이 과거에 겪은 문제)을 기준으로 비판적으로 평가한다. 후하게 주지 않는다. 3점이 '쓸 만하지만 손봐야 함'이다.
점수는 1~5 정수: ready_to_use(수정 없이 바로 쓸 수 있나), fits_capacity(팀원 시간과 실력에 맞나), task_clarity(업무·산출물·완료 기준이 분명한가),
trust_evidence(근거와 검증 결과를 믿을 만한가), pain_addressed(PAIN을 줄여 주나). good·bad·revision_request는 한국어 한두 문장."""

SCORE_KEYS = ("ready_to_use", "fits_capacity", "task_clarity", "trust_evidence", "pain_addressed")
REVIEW_SCHEMA = {"type": "object", "additionalProperties": False, "required": [*SCORE_KEYS, "good", "bad", "revision_request"],
                 "properties": {**{key: {"type": "integer", "minimum": 1, "maximum": 5} for key in SCORE_KEYS},
                                "good": {"type": "string", "maxLength": 300}, "bad": {"type": "string", "maxLength": 300},
                                "revision_request": {"type": "string", "maxLength": 300}}}
USER_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["message"], "properties": {"message": {"type": "string", "maxLength": 400}}}


def profile(persona):
    return {"PROFILE": persona["truth"], "STYLE": persona["style"], "PAIN": persona["pain"]}


def tokens(agent):
    return agent.last_trace.get("input_tokens", 0) + agent.last_trace.get("output_tokens", 0)


def converse(persona):
    """The persona chats with the real intake until the code says it is done (or MAX_TURNS)."""
    service, user = PlanningAgent.from_env(), PlanningAgent.from_env()
    messages, draft, assumed, review = [], None, [], False
    row = {"turns": 0, "done": False, "errors": 0, "tokens": 0, "user_tokens": 0, "seconds": 0.0, "transcript": []}
    text = persona["opening"]
    while row["turns"] < MAX_TURNS and not row["done"]:
        messages.append({"role": "user", "content": text})
        started = time.perf_counter()
        try:
            result = intake_turn({"messages": messages, "draft": draft, "assumed": assumed, "review_asked": review}, service)
        except AIError:
            row["errors"] += 1
            messages.pop()
            if row["errors"] > 2:
                break
            continue
        finally:
            row["seconds"] += time.perf_counter() - started
        row["turns"] += 1
        row["tokens"] += tokens(service)
        messages.append({"role": "assistant", "content": result["reply"]})
        row["transcript"].append({"user": text, "service": result["reply"], "missing": result["missing"]})
        draft, assumed, review, row["done"] = result["draft"], result["assumed"], result["review_asked"], result["done"]
        if row["done"]:
            break
        # Speaker labels from the persona's side; raw user/assistant roles made it answer as if it were the service.
        history = [{"나(팀장)" if item["role"] == "user" else "서비스": item["content"]} for item in messages[-8:]]
        answer = _ask(user, USER_INSTRUCTIONS, {**profile(persona), "CONVERSATION": history, "SERVICE_JUST_ASKED": result["reply"]},
                      USER_SCHEMA, "persona_reply")
        row["user_tokens"] += tokens(user)
        text = answer["message"].strip() or "잘 모르겠어, 정해줘"
    row["seconds"] = round(row["seconds"], 1)
    return row, draft


def fidelity(truth, draft):
    """Did the intake capture what the persona actually knows? Free-text features are listed side by side, not scored."""
    project, members = draft["project"], draft["members"]
    hours = {member["name"]: member["available_hours_per_week"] for member in members}
    checks = {
        "genre": project["genre"] == truth["genre"], "engine": project["engine"] == truth["engine"],
        "dimension": project["dimension"] == truth["dimension"], "duration_weeks": project["duration_weeks"] == truth["duration_weeks"],
        "team_size": len(members) == len(truth["team"]),
        "member_hours": all(hours.get(member["name"]) == member["hours"] for member in truth["team"]),
    }
    return {"checks": checks, "score": f"{sum(checks.values())}/{len(checks)}",
            "mandatory_truth": truth["mandatory"], "mandatory_captured": project["mandatory_features"]}


def build_plan(draft):
    """Same path as the server: auto web research when knowledge is thin, then the AI plan with code validation."""
    payload = {"project": {**draft["project"], "use_ai": True}, "members": draft["members"]}
    normalized = _normalize(payload)["project"]
    row, documents = {"research": None}, []
    if gaps := knowledge_gaps(normalized, retrieve(normalized), [], draft["members"]):
        agent = PlanningAgent.from_env()
        try:
            found = research(normalized, agent, unfamiliar(normalized, draft["members"]))
        except AIError as exc:
            found, row["research_error"] = [], str(exc)
        row["research"] = {"reasons": gaps, "items": len(found), "tokens": tokens(agent)}
        documents = as_documents(found)
    agent, started = PlanningAgent.from_env(), time.perf_counter()
    plan = create_plan(payload, agent=agent, knowledge_documents=documents)
    trace, tasks = plan["ai"].get("tool_trace") or {}, plan["tasks"]
    names = {task["name"].casefold() for task in tasks}
    features = draft["project"]["mandatory_features"]
    row.update({
        "ai_used": plan["ai"]["used"], "valid": plan["validation"]["valid"], "errors": plan["validation"]["errors"][:3],
        "fallback": plan["ai"].get("fallback_reason"), "plan_seconds": round(time.perf_counter() - started, 1),
        "tokens": trace.get("input_tokens", 0) + trace.get("output_tokens", 0), "tasks": len(tasks),
        "hours": sum(task["estimated_hours"] for task in tasks),
        "over_capacity": [item["member_id"] for item in plan["member_workload"] if item["assigned_hours"] > item["available_hours"]],
        "mandatory_covered": f"{sum(feature.casefold() in names for feature in features)}/{len(features)}",
        "cited_tasks": sum(bool(task.get("evidence_source_ids")) for task in tasks),
    })
    return row, plan


def plan_view(plan, draft):
    """What the persona sees: who does what, when, and what the checks said."""
    names = {member["id"]: member["name"] for member in draft["members"]}
    owner = {item["task_id"]: names.get(item["member_id"], item["member_id"]) for item in plan["assignments"]}
    weeks = {item["task_id"]: f'{item["start_week"]}~{item["end_week"]}주' for item in plan["schedule"]}
    return {
        "summary": plan["project_analysis"]["summary"],
        "workload": [{"member": names.get(item["member_id"]), "assigned_hours": item["assigned_hours"], "available_hours": item["available_hours"]}
                     for item in plan["member_workload"]],
        "tasks": [{"name": task["name"], "owner": owner.get(task["id"]), "hours": task["estimated_hours"], "weeks": weeks.get(task["id"]),
                   "mandatory": task["mandatory"], "deliverables": task["deliverables"], "acceptance_criteria": task["acceptance_criteria"],
                   "evidence": len(task.get("evidence_source_ids") or [])} for task in plan["tasks"]],
        "validation": plan["validation"],
    }


def run(persona):
    print(f"[{persona['id']}] {persona['label']} …", flush=True)
    row = {"id": persona["id"], "label": persona["label"], "genre": persona["truth"]["genre"], "team": len(persona["truth"]["team"]),
           "weeks": persona["truth"]["duration_weeks"]}
    started = time.perf_counter()
    row["intake"], draft = converse(persona)
    if not draft or missing(draft):
        row["skipped"] = "대화가 끝나지 않아 계획을 만들 수 없음"
    else:
        row["fidelity"] = fidelity(persona["truth"], draft)
        row["plan"], plan = build_plan(draft)
        reviewer = PlanningAgent.from_env()
        row["review"] = _ask(reviewer, REVIEW_INSTRUCTIONS, {**profile(persona), "PLAN": plan_view(plan, draft)}, REVIEW_SCHEMA, "persona_review")
        row["review_tokens"] = tokens(reviewer)
    row["total_seconds"] = round(time.perf_counter() - started, 1)
    brief = {"turns": row["intake"]["turns"], "done": row["intake"]["done"], "fidelity": row.get("fidelity", {}).get("score"),
             "valid": row.get("plan", {}).get("valid"), "scores": [row["review"][key] for key in SCORE_KEYS] if "review" in row else None}
    print("   ", json.dumps(brief, ensure_ascii=False), flush=True)
    return row


def summarize(rows, model):
    planned = [row for row in rows if "plan" in row]
    checks = [value for row in planned for value in row["fidelity"]["checks"].values()]
    return {
        "model": model, "personas": len(rows),
        "intake_done": f"{sum(row['intake']['done'] for row in rows)}/{len(rows)}",
        "intake_turns_median": statistics.median(row["intake"]["turns"] for row in rows) if rows else None,
        "intake_fidelity": f"{sum(checks)}/{len(checks)}",
        "plan_valid": f"{sum(row['plan']['valid'] and row['plan']['ai_used'] for row in planned)}/{len(rows)}",
        "over_capacity_plans": sum(bool(row["plan"]["over_capacity"]) for row in planned),
        "citation_rate": round(sum(row["plan"]["cited_tasks"] for row in planned) / max(sum(row["plan"]["tasks"] for row in planned), 1), 2),
        "review_mean": {key: round(statistics.mean(row["review"][key] for row in planned), 2) for key in SCORE_KEYS} if planned else {},
        "tokens_total": sum(row["intake"]["tokens"] + row["intake"]["user_tokens"] + row.get("plan", {}).get("tokens", 0)
                            + (row.get("plan", {}).get("research") or {}).get("tokens", 0) + row.get("review_tokens", 0) for row in rows),
    }


def main():
    args = sys.argv[1:]
    output = Path(args.pop(0)) if args and args[0].endswith(".json") else ROOT / "docs" / "benchmarks" / f"persona-{time.strftime('%Y-%m-%d')}.json"
    agent = PlanningAgent.from_env()
    if not agent:
        sys.exit("OPENAI_API_KEY가 필요합니다.")
    chosen = [persona for persona in PERSONAS if not args or persona["id"] in args]
    warm = {"name": "warm", "genre": "RPG", "engine": "Unity", "dimension": "2D", "duration_weeks": 4, "goal": "MVP", "mandatory_features": [], "use_ai": True}
    warm_members = [{"id": f"member_0{index}", "name": f"warm{index}", "skills": {"Programming": 3}, "available_hours_per_week": 10} for index in (1, 2)]
    retrieve(_normalize({"project": warm, "members": warm_members})["project"])  # load the search model so plan timings stay comparable
    rows = []
    output.parent.mkdir(parents=True, exist_ok=True)
    for persona in chosen:
        try:
            rows.append(run(persona))
        except AIError as exc:
            rows.append({"id": persona["id"], "label": persona["label"], "error": str(exc)})
        done = [row for row in rows if "error" not in row]
        output.write_text(json.dumps({"run_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "note": __doc__.strip().splitlines()[2],
                                      "summary": summarize(done, agent.model), "personas": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summarize([row for row in rows if "error" not in row], agent.model), ensure_ascii=False, indent=2))
    print(f"저장: {output}")


if __name__ == "__main__":
    main()
