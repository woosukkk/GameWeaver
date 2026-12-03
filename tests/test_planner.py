import copy
import unittest
from unittest.mock import patch

from gameweaver import create_plan, refine_plan
from gameweaver.planner import _validate


SAMPLE = {
    "project": {"name": "Dungeon Loop", "genre": "Roguelike", "engine": "Unity", "dimension": "2D", "duration_weeks": 4, "goal": "MVP", "mandatory_features": ["Boss Battle"], "description": "짧은 전투 중심 로그라이크"},
    "members": [
        {"id": "member_01", "name": "민수", "skills": {"Unity": 4, "Programming": 4, "AI": 2}, "preferred_roles": ["Gameplay Programmer"], "avoid_roles": ["UI"], "available_hours_per_week": 12, "learning_interests": ["Enemy AI"]},
        {"id": "member_02", "name": "지수", "skills": {"Unity": 3, "UI": 5, "Game Design": 4}, "preferred_roles": ["UI Designer"], "avoid_roles": [], "available_hours_per_week": 10, "learning_interests": ["Progression"]},
    ],
}


class ContractAgent:
    model = "contract-test"

    def __init__(self):
        self.starts = 0
        self.calls = []
        self.tasks = [
            {"name": "Core Combat", "category": "Gameplay", "required_skills": {"Programming": 3}, "estimated_hours": 8, "dependencies": [], "mandatory": True,
             "deliverables": ["피해 계산 모듈"], "acceptance_criteria": ["명중 전후 체력을 비교합니다."], "evidence_source_ids": ["core-source"]},
            {"name": "Boss Battle", "category": "UI", "required_skills": {"UI": 3}, "estimated_hours": 8, "dependencies": ["Core Combat"], "mandatory": True,
             "deliverables": ["보스 종료 화면"], "acceptance_criteria": ["보스 승리 후 화면 전환을 확인합니다."], "evidence_source_ids": []},
        ]

    def start_run(self):
        self.starts += 1
        self.last_trace = {"model_calls": 0, "tool_calls": 0, "events": [], "termination_reason": "running"}

    def plan(self, project, members, harness, revision_request="", validation_errors=None, similar_cases=None, knowledge_documents=None):
        self.calls.append(list(validation_errors or []))
        return {"summary": "계약을 포함한 계획", "core_loop": ["전투"], "tasks": copy.deepcopy(self.tasks)}


class PlannerTests(unittest.TestCase):
    def test_plan_builds_dynamic_harness_and_assigns_every_task(self):
        plan = create_plan(SAMPLE)
        self.assertIn("Roguelike Context", plan["harness"]["contexts"])
        self.assertEqual(len(plan["tasks"]), len(plan["assignments"]))
        self.assertTrue(plan["validation"]["valid"])
        self.assertIn("Boss Battle", {task["name"] for task in plan["tasks"]})

    def test_assignment_keeps_feasible_dependency_schedule_within_deadline(self):
        payload = {**SAMPLE, "project": {**SAMPLE["project"], "mandatory_features": ["Boss Battle", "Meta Progression"]}}

        plan = create_plan(payload)

        self.assertTrue(plan["validation"]["valid"], plan["validation"]["errors"])
        self.assertLessEqual(max(item["end_week"] for item in plan["schedule"]), 4)

    def test_schedule_overrun_says_whose_queue_ends_when(self):
        plan = create_plan({**SAMPLE, "project": {**SAMPLE["project"], "duration_weeks": 1}})
        overrun = next(error for error in plan["validation"]["errors"] if "개발 기간을 초과" in error)
        self.assertRegex(overrun, r"가장 늦게 끝나는 (민수|지수): [0-9.]+주 / 기간 1주")

    def test_refinement_can_avoid_named_assignment(self):
        result = refine_plan({"input": SAMPLE, "request": "민수는 Enemy AI를 맡지 않게 해줘"})
        task = next(task for task in result["tasks"] if task["name"] == "Enemy AI")
        assignment = next(item for item in result["assignments"] if item["task_id"] == task["id"])
        self.assertNotEqual("member_01", assignment["member_id"])

    def test_rejects_team_outside_mvp_size(self):
        payload = {**SAMPLE, "members": [SAMPLE["members"][0]]}
        with self.assertRaisesRegex(ValueError, "2~6"):
            create_plan(payload)

    def test_extended_context_and_completed_feature_are_applied(self):
        payload = {**SAMPLE, "project": {**SAMPLE["project"], "platform": "Mobile", "content_scale": "소규모", "completed_features": ["Player Controller"], "constraints": ["무료 에셋만 사용"]}}
        plan = create_plan(payload)
        self.assertIn("Mobile Platform", plan["harness"]["contexts"])
        self.assertIn("무료 에셋만 사용", plan["harness"]["rules"])
        self.assertNotIn("Player Controller", {task["name"] for task in plan["tasks"]})

    def test_completed_mandatory_feature_is_not_recreated(self):
        project = {**SAMPLE["project"], "completed_features": ["Boss Battle"]}
        plan = create_plan({**SAMPLE, "project": project})
        self.assertNotIn("Boss Battle", {task["name"] for task in plan["tasks"]})
        self.assertTrue(plan["validation"]["valid"], plan["validation"]["errors"])

    def test_planning_does_not_mutate_input(self):
        payload = {"project": {**SAMPLE["project"]}, "members": [{**member} for member in SAMPLE["members"]]}
        create_plan(payload)
        self.assertNotIn("platform", payload["project"])

    def test_measured_effort_factor_updates_future_estimate(self):
        normal = create_plan(SAMPLE)
        adjusted = create_plan(SAMPLE, effort_factors={"Enemy AI": 1.5})
        normal_hours = next(task["estimated_hours"] for task in normal["tasks"] if task["name"] == "Enemy AI")
        adjusted_hours = next(task["estimated_hours"] for task in adjusted["tasks"] if task["name"] == "Enemy AI")
        self.assertEqual(normal_hours * 1.5, adjusted_hours)

    def test_ai_coding_assumption_depends_on_programming_level_and_yields_to_measurements(self):
        def plan(level, ai_coding=True, factors=None):
            payload = copy.deepcopy(SAMPLE)
            payload["project"]["ai_coding"] = ai_coding
            payload["members"][0]["skills"]["Programming"] = level
            payload["members"][1]["skills"]["Programming"] = level
            return {task["name"]: task for task in create_plan(payload, effort_factors=factors)["tasks"]}
        base = plan(4, ai_coding=False)
        coding = [name for name, task in base.items() if "Programming" in task["required_skills"]]
        self.assertTrue(coding)
        name = coding[0]
        self.assertNotIn("ai_coding", base[name])
        beginner, expert = plan(1)[name], plan(5)[name]
        self.assertEqual((0.7, round(base[name]["estimated_hours"] * 0.7, 1)), (beginner["ai_coding"]["factor"], beginner["estimated_hours"]))
        self.assertEqual(1.1, expert["ai_coding"]["factor"], "experts can be slower with AI coding")
        other = next(n for n, task in base.items() if "Programming" not in task["required_skills"])
        self.assertNotIn("ai_coding", plan(1)[other], "non-programming work is not touched")
        self.assertNotIn("ai_coding", plan(1, factors={name: 1.2})[name], "measured calibration replaces the assumption")
        with self.assertRaises(ValueError):
            create_plan({**SAMPLE, "project": {**SAMPLE["project"], "ai_coding": "yes"}})

    def test_dependency_cycle_is_rejected(self):
        tasks = [
            {"id": "a", "name": "A", "mandatory": True, "dependencies": ["b"]},
            {"id": "b", "name": "B", "mandatory": True, "dependencies": ["a"]},
        ]
        assignments = [{"task_id": "a", "member_id": "member_01"}, {"task_id": "b", "member_id": "member_02"}]
        workload = [{"member_id": "member_01", "assigned_hours": 5, "available_hours": 10}, {"member_id": "member_02", "assigned_hours": 5, "available_hours": 10}]
        result = _validate(tasks, assignments, workload, SAMPLE["members"])
        self.assertFalse(result["valid"])
        self.assertIn("태스크 의존성이 순환합니다.", result["errors"])

    def test_modern_contract_and_explicit_empty_evidence_survive_linking(self):
        agent = ContractAgent()
        evidence = [{"source_id": "core-source", "title": "경험 기록"}, {"source_id": "other-source", "title": "Core Combat Boss Battle Programming UI"}]
        payload = {**SAMPLE, "project": {**SAMPLE["project"], "use_ai": True}}
        with patch("gameweaver.planner.retrieve", return_value=evidence):
            plan = create_plan(payload, agent=agent)
        self.assertTrue(plan["validation"]["valid"], plan["validation"]["errors"])
        self.assertEqual(["core-source"], plan["tasks"][0]["evidence_source_ids"])
        self.assertEqual([], plan["tasks"][1]["evidence_source_ids"])
        self.assertEqual(agent.tasks[0]["deliverables"], plan["tasks"][0]["deliverables"])
        self.assertEqual(1, agent.starts)

    def test_partial_invalid_and_unknown_evidence_contracts_reach_validator(self):
        payload = {**SAMPLE, "project": {**SAMPLE["project"], "use_ai": True}}
        cases = [{"deliverables": []}, {"acceptance_criteria": "잘못된 타입"}, {"evidence_source_ids": None}, {"evidence_source_ids": ["unknown-source"]}, "partial"]
        for fields in cases:
            with self.subTest(fields=fields):
                agent = ContractAgent()
                if fields == "partial":
                    del agent.tasks[0]["acceptance_criteria"]
                else:
                    agent.tasks[0].update(fields)
                with patch("gameweaver.planner.retrieve", return_value=[{"source_id": "core-source", "title": "Core Combat"}]), patch.dict("os.environ", {"GAMEWEAVER_AI_RETRIES": "0"}):
                    plan = create_plan(payload, agent=agent)
                self.assertTrue(plan["ai"]["used"])
                self.assertFalse(plan["validation"]["valid"])
                self.assertTrue(any("산출물" in error or "완료 기준" in error or "근거 ID" in error for error in plan["validation"]["errors"]))
                if fields == {"evidence_source_ids": ["unknown-source"]}:
                    self.assertEqual(["unknown-source"], plan["tasks"][0]["evidence_source_ids"])

    def test_sources_added_during_agent_search_are_known_to_final_validator(self):
        class SearchingAgent(ContractAgent):
            def plan(self, project, members, harness, *args):
                harness["retrieved_knowledge"].append({"source_id": "searched-source", "title": "추가 근거"})
                self.tasks[0]["evidence_source_ids"] = ["searched-source"]
                return super().plan(project, members, harness, *args)

        with patch("gameweaver.planner.retrieve", return_value=[]):
            plan = create_plan({**SAMPLE, "project": {**SAMPLE["project"], "use_ai": True}}, agent=SearchingAgent())
        self.assertTrue(plan["validation"]["valid"], plan["validation"]["errors"])
        self.assertEqual(["searched-source"], plan["tasks"][0]["evidence_source_ids"])
        self.assertIn("searched-source", {item["source_id"] for item in plan["knowledge_references"]})

    def test_retry_failure_clears_generated_plan_preserves_trace_and_hides_exception(self):
        class FailingAgent(ContractAgent):
            def plan(self, *args):
                self.last_trace["model_calls"] += 1
                if self.calls:
                    self.last_trace["termination_reason"] = "provider_error"
                    self.last_trace["events"].append({"name": "validate_plan", "status": "invalid"})
                    raise ValueError("SECRET-provider-payload")
                result = super().plan(*args)
                result["tasks"] = result["tasks"][:1]
                result["summary"] = "stale-summary"
                result["core_loop"] = ["stale-loop"]
                return result

        agent = FailingAgent()
        with patch("gameweaver.planner.retrieve", return_value=[]), patch.dict("os.environ", {"GAMEWEAVER_AI_RETRIES": "2"}):
            plan = create_plan({**SAMPLE, "project": {**SAMPLE["project"], "use_ai": True}}, agent=agent)
        self.assertFalse(plan["ai"]["used"])
        self.assertEqual(SAMPLE["project"]["description"], plan["project_analysis"]["summary"])
        self.assertEqual([], plan["project_analysis"]["core_loop"])
        self.assertNotIn("SECRET", plan["ai"]["fallback_reason"])
        self.assertEqual(1, agent.starts)
        self.assertEqual(2, plan["ai"]["tool_trace"]["model_calls"])
        self.assertEqual("provider_error", plan["ai"]["tool_trace"]["termination_reason"])
        trace = copy.deepcopy(plan["ai"]["tool_trace"])
        agent.last_trace["events"][0]["status"] = "changed"
        self.assertEqual(trace, plan["ai"]["tool_trace"])
        self.assertTrue(plan["validation"]["valid"], plan["validation"]["errors"])


if __name__ == "__main__":
    unittest.main()
