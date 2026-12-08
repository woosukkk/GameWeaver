import copy
import json
import unittest
from unittest.mock import patch

from gameweaver.catalog import KNOWLEDGE
from gameweaver.planner import _agent_tasks, _tasks, _validate
from gameweaver.task_contract import CONTRACT_FIELDS, contract_errors, rule_details
from tests.test_planner import SAMPLE


PROJECT = {**SAMPLE["project"], "platform": "PC", "excluded_features": [], "completed_features": []}
AI_TASK = {
    "name": "Core Combat", "category": "Gameplay", "required_skills": {"Programming": 3},
    "estimated_hours": 8, "dependencies": [], "mandatory": True,
}


class TaskContractTests(unittest.TestCase):
    def test_every_catalog_task_uses_an_explicit_contract_template(self):
        templates = json.loads((KNOWLEDGE / "common" / "task-contracts.json").read_text(encoding="utf-8"))
        for path in sorted((KNOWLEDGE / "genres").glob("*.json")):
            catalog = json.loads(path.read_text(encoding="utf-8"))["tasks"]
            project = {**PROJECT, "genre": path.stem, "mandatory_features": []}
            tasks = _tasks(project)
            self.assertEqual([item["name"] for item in catalog], [item["name"] for item in tasks])
            for task in tasks:
                with self.subTest(genre=path.stem, task=task["name"]):
                    self.assertIn(task["name"], templates)
                    values = templates[task["name"]]
                    self.assertEqual(2, len(values))
                    context = {**project, "name": task["name"]}
                    self.assertEqual([value.format(**context) for value in values[0]], task["deliverables"])
                    self.assertEqual([value.format(**context) for value in values[1]], task["acceptance_criteria"])
                    self.assertEqual([], contract_errors(task, set()))
                    self.assertFalse(any("초안:" in value for value in task["deliverables"]))

    def test_unknown_required_feature_is_an_explicit_draft(self):
        project = {**PROJECT, "mandatory_features": ["Custom Crafting"]}
        task = next(task for task in _tasks(project) if task["name"] == "Custom Crafting")
        for field in ("deliverables", "acceptance_criteria"):
            self.assertTrue(all("초안:" in value and "Custom Crafting" in value for value in task[field]))
        self.assertIn("Unity", task["deliverables"][0])
        self.assertEqual([], contract_errors(task, set()))

    def test_legacy_tasks_get_contracts_only_when_all_three_fields_are_absent(self):
        task = _agent_tasks([copy.deepcopy(AI_TASK)], PROJECT)[0]
        self.assertEqual([], contract_errors(task, set()))
        for supplied_field in CONTRACT_FIELDS:
            with self.subTest(supplied_field=supplied_field):
                item = {**AI_TASK, supplied_field: ["provided"]}
                converted = _agent_tasks([item], PROJECT)[0]
                self.assertEqual(["provided"], converted[supplied_field])
                self.assertTrue(all(converted[field] is None for field in CONTRACT_FIELDS if field != supplied_field))
                self.assertTrue(contract_errors(converted, set()))

    def test_modern_contract_is_copied_without_rewriting(self):
        item = {**AI_TASK, "deliverables": ["피해 계산 모듈"], "acceptance_criteria": ["명중 전후 체력을 비교합니다."], "evidence_source_ids": ["source-1"]}
        converted = _agent_tasks([item], PROJECT)[0]
        for field in CONTRACT_FIELDS:
            self.assertEqual(item[field], converted[field])
            self.assertIsNot(item[field], converted[field])
        self.assertEqual([], contract_errors(converted, {"source-1"}))

    def test_invalid_contract_values_and_unknown_sources_are_rejected(self):
        valid = rule_details(AI_TASK, PROJECT)
        invalid = {
            "deliverables": [None, "text", [], [""], ["  "], [1], ["x" * 501], ["x"] * 11],
            "acceptance_criteria": [None, "text", [], [""], [False], ["x" * 501]],
            "evidence_source_ids": [None, "source", [""], [1], ["x" * 201], ["s"] * 11, ["known", "known"], ["unknown"]],
        }
        for field, cases in invalid.items():
            for value in cases:
                with self.subTest(field=field, value=value):
                    self.assertTrue(contract_errors({"name": "Task", **valid, field: value}, {"known"}))
        sources = [f"s{index}" for index in range(10)]
        self.assertEqual([], contract_errors({**valid, "evidence_source_ids": sources}, set(sources)))
        self.assertEqual([], contract_errors({**valid, "deliverables": ["x" * 500]}, set()))

    def test_agent_unknown_and_self_dependencies_reach_validator(self):
        tasks = _agent_tasks([{**AI_TASK, "dependencies": ["Unknown", "Core Combat"]}], PROJECT)
        self.assertEqual(["unresolved:Unknown", "task_01"], tasks[0]["dependencies"])
        errors = _validate(tasks, [], [], SAMPLE["members"])["errors"]
        self.assertTrue(any("존재하지 않습니다" in error for error in errors))
        self.assertTrue(any("자기 자신" in error for error in errors))

    def test_rule_unknown_dependencies_are_preserved_and_completed_ones_are_removed(self):
        catalog = [{**AI_TASK, "dependencies": ["Unknown", "Done", "Excluded", "Core Combat"]}]
        project = {**PROJECT, "mandatory_features": [], "completed_features": ["Done"], "excluded_features": ["Excluded"]}
        with patch("gameweaver.planner.genre", return_value={"tasks": catalog}):
            tasks = _tasks(project)
        self.assertEqual(["unresolved:Unknown", "task_01"], tasks[0]["dependencies"])
        errors = _validate(tasks, [], [], SAMPLE["members"])["errors"]
        self.assertTrue(any("존재하지 않습니다" in error for error in errors))
        self.assertTrue(any("자기 자신" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
