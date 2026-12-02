import json
import unittest

from gameweaver.ai import AIError
from gameweaver.assist import as_documents, draft, knowledge_gaps, research, unfamiliar


class FakeAgent:
    model = "test-model"

    def __init__(self, result, status="completed"):
        self.result, self.status, self.bodies = result, status, []

    def start_run(self):
        self.last_trace = {}

    def _request(self, body):
        self.bodies.append(body)
        return {"status": self.status, "output_text": json.dumps(self.result, ensure_ascii=False), "usage": {"input_tokens": 10, "output_tokens": 5}}


PLAN = {
    "input": {"project": {"name": "보스 러시", "genre": "Roguelike", "engine": "Unity", "duration_weeks": 4, "mandatory_features": ["Boss Battle"]},
              "members": [{"id": "member_01", "name": "우석"}]},
    "result": {"tasks": [{"id": "task_01", "name": "Boss Battle", "estimated_hours": 6}],
               "assignments": [{"task_id": "task_01", "member_id": "member_01"}],
               "schedule": [{"task_id": "task_01", "start_week": 0, "end_week": 0.5}],
               "project_analysis": {"core_loop": ["전투", "보스"]}},
}


class AssistTests(unittest.TestCase):
    def test_research_uses_web_search_and_keeps_only_real_https_sources(self):
        agent = FakeAgent({"items": [
            {"title": "보스 패턴 설계", "url": "https://example.com/boss", "summary": "패턴을 3단계로 나눠요."},
            {"title": "가짜", "url": "javascript:alert(1)", "summary": "x"},
            {"title": "공백 URL", "url": "https://a b", "summary": "x"},
            {"title": "", "url": "https://example.com/empty", "summary": "제목 없음"},
        ]})
        items = research(PLAN["input"]["project"], agent)
        self.assertEqual([{"title": "보스 패턴 설계", "url": "https://example.com/boss", "summary": "패턴을 3단계로 나눠요."}], items)
        body = agent.bodies[0]
        self.assertEqual([{"type": "web_search"}], body["tools"])
        self.assertFalse(body["store"])
        self.assertEqual(15, agent.last_trace["input_tokens"] + agent.last_trace["output_tokens"])

    def test_retrospective_draft_reads_progress_and_returns_only_known_fields(self):
        agent = FakeAgent({"summary": " 1개 중 1개 완료 ", "went_well": "보스전", "problems": "", "recommendations": "다음엔 6주", "extra": "무시"})
        feedback = {"outcomes": [{"task_id": "task_01", "status": "done", "actual_hours": 8.0, "rework_hours": 1.0, "blockers": [], "playtest_issues": 2}]}
        result = draft("retrospective", PLAN, feedback, agent)
        self.assertEqual({"summary": "1개 중 1개 완료", "went_well": "보스전", "problems": "", "recommendations": "다음엔 6주"}, result)
        sent = json.loads(agent.bodies[0]["input"])
        self.assertEqual([{"task": "Boss Battle", "status": "done", "actual_hours": 8.0, "rework_hours": 1.0, "blockers": [], "playtest_issues": 2}], sent["progress"])
        self.assertEqual("우석", sent["tasks"][0]["owner"])

    def test_web_research_runs_only_when_stored_knowledge_is_thin(self):
        enough = {"genre": "Roguelike", "engine": "Unity", "mandatory_features": ["Boss Battle"]}
        hits = [{"source_id": "a"}, {"source_id": "b"}]
        self.assertEqual([], knowledge_gaps(enough, hits, []))
        thin = {"genre": "기타", "engine": "Unity", "mandatory_features": ["Boss Battle", "자동 공격"]}
        reasons = knowledge_gaps(thin, hits[:1], [])
        self.assertEqual(["장르 전용 지식이 없어요", "업무 템플릿에 없는 필수 기능: 자동 공격", "관련 공개 자료가 2건 미만이에요"], reasons)
        own = {**thin, "id": "p1"}
        self.assertEqual([], knowledge_gaps(own, [], [{"document_type": "research", "project_key": "p1"}]), "already researched projects are not searched again")
        self.assertTrue(knowledge_gaps(own, [], [{"document_type": "research", "project_key": "other"}]), "another project's research does not count")
        document = as_documents([{"title": "풀링", "url": "https://example.com/p", "summary": "적을 재사용"}])[0]
        self.assertEqual(("web-1", "https://example.com/p", "적을 재사용"), (document["source_id"], document["citation"], document["excerpt"]))

    def test_unknown_member_skills_trigger_research_and_are_named_in_the_search(self):
        project = {"genre": "Roguelike", "engine": "Unity", "mandatory_features": ["Boss Battle", "콤보 전투"]}
        members = [{"skills": {"Programming": 3, "unity": 3, "Shader": 1}}, {"skills": {"Art": 3, "Blender": 3, "Shader": 2, "C#": 0}}]
        hits = [{"source_id": "a"}, {"source_id": "b"}]
        self.assertEqual(["업무 템플릿에 없는 필수 기능: 콤보 전투", "지식에 없는 팀원 기술: Shader, Blender"], knowledge_gaps(project, hits, [], members))
        self.assertEqual([], knowledge_gaps({**project, "mandatory_features": ["Boss Battle"]}, hits, [], [{"skills": {"Art": 3, "Godot": 1}}]))
        terms = unfamiliar(project, members)
        self.assertEqual(["콤보 전투", "Shader", "Blender"], terms, "level-0 skills are not real skills")
        agent = FakeAgent({"items": []})
        research(project, agent, terms)
        self.assertEqual(terms, json.loads(agent.bodies[0]["input"])["unfamiliar_terms"])
        research(project, agent)
        self.assertNotIn("unfamiliar_terms", json.loads(agent.bodies[1]["input"]))

    def test_gdd_draft_and_bad_input(self):
        self.assertEqual({"title": "GDD", "content": "개요"}, draft("gdd", PLAN, None, FakeAgent({"title": "GDD", "content": "개요"})))
        with self.assertRaises(ValueError):
            draft("poem", PLAN, None, FakeAgent({}))
        with self.assertRaises(AIError):
            draft("gdd", PLAN, None, FakeAgent({}, status="incomplete"))


if __name__ == "__main__":
    unittest.main()
