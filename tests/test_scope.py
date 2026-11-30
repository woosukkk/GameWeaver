import copy
import unittest
from unittest.mock import patch

from gameweaver.planner import _normalize, _tasks, refine_plan
from gameweaver.scope import apply_scope, preview_scope


def task(task_id, hours=10, mandatory=True, dependencies=None):
    return {"id": task_id, "name": task_id, "category": "Gameplay", "required_skills": {"Programming": 2},
            "estimated_hours": hours, "dependencies": dependencies or [], "mandatory": mandatory,
            "deliverables": [task_id + " 시험 장면"], "acceptance_criteria": ["입력과 출력 기록을 비교합니다."], "evidence_source_ids": []}


def sample(tasks=None, hours=10):
    data = {"project": {"id": "scope-project", "name": "Scope test", "genre": "Puzzle", "engine": "Unity",
                        "dimension": "2D", "duration_weeks": 1, "goal": "MVP", "mandatory_features": []},
            "members": [{"id": name, "name": name, "skills": {"Programming": 3}, "available_hours_per_week": hours}
                        for name in ("A", "B")]}
    result = {"tasks": tasks or [task("Core A"), task("Core B"), task("Hint", 6, False, ["Core A"])],
              "harness": {"rules": []}, "project_analysis": {"name": "Scope test"}, "knowledge_references": [],
              "revision_request": "", "ai": {"used": True, "tool_trace": {"model_calls": 2}},
              "assignments": [], "member_workload": [], "schedule": [], "validation": {"valid": False, "errors": []}}
    return data, result


class ScopeTests(unittest.TestCase):
    def test_deferral_recomputes_assignments_and_keeps_estimates_and_source(self):
        data, source = sample()
        original = copy.deepcopy((data, source))
        with patch("gameweaver.ai.PlanningAgent.plan", side_effect=AssertionError("No model calls")):
            report = preview_scope(data, source)
            new_input, draft = apply_scope(data, source)
        self.assertEqual(original, (data, source))
        self.assertEqual(["Hint"], [item["name"] for item in report["deferred"]])
        self.assertEqual(26, report["before"]["total_hours"])
        self.assertEqual(20, report["after"]["total_hours"])
        self.assertEqual(6, report["saved_hours"])
        self.assertFalse(report["before"]["validation"]["valid"])
        self.assertTrue(report["after"]["validation"]["valid"])
        self.assertEqual([10, 10], [item["estimated_hours"] for item in draft["tasks"]])
        self.assertEqual(["Hint"], new_input["project"]["excluded_features"])
        self.assertEqual(2, len(draft["assignments"]))
        self.assertFalse(draft["ai"]["used"])
        self.assertNotIn("tool_trace", draft["ai"])
        self.assertEqual(report, draft["scope_change"])

    def test_optional_dependents_are_deferred_as_one_group(self):
        data, source = sample([task("Core A"), task("Core B"), task("Extra", 6, False, ["Core A"]),
                               task("Extra UI", 4, False, ["Extra"])])
        report = preview_scope(data, source)
        self.assertEqual({"Extra", "Extra UI"}, {item["name"] for item in report["deferred"]})
        self.assertEqual(10, report["saved_hours"])
        _, draft = apply_scope(data, source)
        ids = {item["id"] for item in draft["tasks"]}
        self.assertTrue(all(set(item["dependencies"]) <= ids for item in draft["tasks"]))

    def test_transitive_prerequisites_of_mandatory_tasks_are_protected(self):
        data, source = sample([task("Base", 3), task("Data", 2, False, ["Base"]), task("Runtime", 2, False, ["Data"]),
                               task("Required", 3, True, ["Runtime"]), task("Core B"), task("Hint", 6, False)])
        report = preview_scope(data, source)
        self.assertTrue({"Base", "Data", "Runtime", "Required"} <= {item["name"] for item in report["keep"]})
        self.assertEqual(["Hint"], [item["name"] for item in report["deferred"]])

    def test_user_required_feature_is_protected_even_if_model_marks_it_optional(self):
        data, source = sample()
        data["project"]["mandatory_features"] = ["Hint"]
        report = preview_scope(data, source)
        self.assertFalse(report["can_apply"])
        self.assertEqual(3, len(report["keep"]))
        with self.assertRaises(ValueError):
            apply_scope(data, source)

    def test_schedule_bottleneck_triggers_reduction_without_total_capacity_excess(self):
        data, source = sample([task("Core A"), task("Core B"), task("Extra", 17, False, ["Core A"])], hours=20)
        report = preview_scope(data, source)
        self.assertLess(report["before"]["total_hours"], report["before"]["available_hours"])
        self.assertGreater(report["before"]["end_week"], 1)
        self.assertTrue(report["needed"])
        self.assertTrue(report["after"]["validation"]["valid"])

    def test_unresolved_overload_is_explicit_and_never_reported_as_valid(self):
        data, source = sample([task("Core A", 12), task("Core B", 12), task("Hint", 6, False)])
        report = preview_scope(data, source)
        self.assertTrue(report["can_apply"])
        self.assertGreater(report["after"]["overload_hours"], 0)
        self.assertFalse(report["after"]["validation"]["valid"])
        self.assertIn("시간 초과가 남", report["message"])
        _, draft = apply_scope(data, source)
        self.assertFalse(draft["validation"]["valid"])

    def test_within_budget_or_only_mandatory_tasks_have_no_automatic_change(self):
        for data, source in (sample(hours=20), sample([task("Core A", 16), task("Core B", 16)])):
            with self.subTest(hours=data["members"][0]["available_hours_per_week"]):
                report = preview_scope(data, source)
                self.assertFalse(report["can_apply"])
                self.assertEqual([], report["deferred"])
                self.assertEqual(0, report["saved_hours"])

    def test_all_optional_plan_requires_a_core_before_any_deferral(self):
        data, source = sample([task("Optional A", 20, False), task("Optional B", 20, False)])
        report = preview_scope(data, source)
        self.assertFalse(report["can_apply"])
        self.assertIn("필수 여부", report["message"])

    def test_broken_contracts_and_dependency_graphs_cannot_be_hidden_by_deferral(self):
        for field, value in (("dependencies", ["missing"]), ("dependencies", ["Hint"]),
                             ("deliverables", []), ("evidence_source_ids", ["invented"]), ("estimated_hours", float("nan")),
                             ("estimated_hours", True), ("required_skills", {})):
            data, source = sample()
            source["tasks"][-1][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                preview_scope(data, source)

    def test_existing_exclusions_and_revision_constraints_are_preserved(self):
        data, source = sample()
        data["project"]["excluded_features"] = ["Online Play"]
        source["revision_request"] = "균등하게 배정"
        new_input, draft = apply_scope(data, source)
        self.assertEqual(["Online Play", "Hint"], new_input["project"]["excluded_features"])
        self.assertTrue(draft["revision_request"].startswith("균등하게 배정"))

    def test_invalid_capacity_or_duplicate_member_ids_cannot_produce_a_proposal(self):
        for kind in ("nan_hours", "bool_hours", "duplicate_id", "bool_weeks"):
            data, source = sample()
            if kind == "duplicate_id":
                data["members"][1]["id"] = data["members"][0]["id"]
            elif kind == "bool_weeks":
                data["project"]["duration_weeks"] = True
            else:
                data["members"][0]["available_hours_per_week"] = float("nan") if kind == "nan_hours" else True
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                preview_scope(data, source)

    def test_rule_catalog_optional_task_is_overridden_by_user_requirement(self):
        data, _ = sample()
        project = _normalize(data)["project"]
        self.assertFalse(next(item for item in _tasks(project) if item["name"] == "Hint System")["mandatory"])
        project["mandatory_features"] = ["Hint System"]
        self.assertTrue(next(item for item in _tasks(project) if item["name"] == "Hint System")["mandatory"])

    def test_every_genre_has_a_deferrable_rule_task(self):
        for genre in ("Action", "Platformer", "Puzzle", "Roguelike", "RPG", "Simulation", "Visual Novel"):
            data, _ = sample()
            data["project"]["genre"] = genre
            tasks = _tasks(_normalize(data)["project"])
            needed = {dep for item in tasks if item["mandatory"] for dep in item["dependencies"]}
            with self.subTest(genre=genre):
                self.assertTrue([item for item in tasks if not item["mandatory"] and item["id"] not in needed])

    def test_refinement_cannot_validate_a_model_reintroducing_deferred_work(self):
        data, source = sample()
        new_input, _ = apply_scope(data, source)
        new_input["project"]["use_ai"] = True
        class ReintroducingAgent:
            model = "fake"
            def plan(self, *args):
                return {"summary": "test", "core_loop": [], "tasks": [task("Core A", 6), task("Core B", 6), task(" hInT ", 2, False)]}
        with patch("gameweaver.planner.retrieve", return_value=[]):
            result = refine_plan({"input": new_input, "request": "고르게 배정"}, agent=ReintroducingAgent())
        self.assertFalse(result["validation"]["valid"])
        self.assertTrue(any("제외한 기능" in error for error in result["validation"]["errors"]))


if __name__ == "__main__":
    unittest.main()
