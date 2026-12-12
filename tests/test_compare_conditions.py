import unittest

from scripts import compare_conditions as cc

MEMBERS = [{"id": "member_01", "name": "우석", "skills": {}, "available_hours_per_week": 10},
           {"id": "member_02", "name": "민지", "skills": {}, "available_hours_per_week": 10}]
PROJECT = {"duration_weeks": 2, "mandatory_features": ["Boss Battle", "Inventory"], "completed_features": [], "excluded_features": []}


def chatbot_task(name, assignee, hours, dependencies=(), evidence=()):
    return {"name": name, "category": "x", "assignee": assignee, "estimated_hours": hours, "dependencies": list(dependencies),
            "start_week": 1, "end_week": 2, "mandatory": True, "evidence_source_ids": list(evidence)}


class CompareConditionsTests(unittest.TestCase):
    def test_chatbot_plan_is_measured_with_the_validator(self):
        raw = {"tasks": [chatbot_task("Boss Battle", "우석", 25, evidence=["doc-1"]),
                         chatbot_task("보스 연출", " 우석 ", 2, ["Boss Battle", "없는 업무"], ["made-up"]),
                         chatbot_task("사운드", "외부인", 3)]}
        tasks, assignments, workload, schedule = cc.to_validator_input(raw, MEMBERS, PROJECT["duration_weeks"])
        self.assertEqual(tasks[1]["dependencies"], ["task_01", "unresolved:없는 업무"])
        self.assertEqual([a["member_id"] for a in assignments], ["member_01", "member_01", "unknown:외부인"])
        self.assertEqual(workload[0]["assigned_hours"], 27)
        metrics = cc.measure(tasks, assignments, workload, schedule, MEMBERS, PROJECT, {"doc-1"})
        # 27h > 20h, one missing dependency, schedule ends at week 2.7 > 2, 100% on one member, Inventory missing, unknown member.
        for key, count in (("capacity_overrun", 1), ("dependency_missing", 1), ("duration_overrun", 1), ("concentration_70", 1),
                           ("mandatory_missing", 1), ("other", 1), ("dependency_cycle", 0)):
            self.assertEqual(metrics[key], count, key)
        self.assertEqual(metrics["violations"], 6)
        self.assertEqual(metrics["evidence_invalid"], 1)
        self.assertEqual(metrics["contract_fields"], 6)  # not part of the violation count
        self.assertEqual((metrics["requirement_exact"], metrics["cited_task_rate"], metrics["valid_cited_task_rate"]), (0.5, 0.67, 0.33))

    def test_self_check_reads_the_chatbots_own_weeks(self):
        first = chatbot_task("A", "우석", 30)  # 15h per week over weeks 1~2 > 10h
        second = {**chatbot_task("B", "민지", 5, ["A"]), "start_week": 1, "end_week": 1}  # starts before A ends
        self.assertEqual(cc.self_check({"tasks": [first, second]}, MEMBERS), {"overloaded_member_weeks": 2, "order_breaks": 1})

    def test_failed_runs_stay_in_the_summary(self):
        ok = {"scenario": "s", "condition": "llm", "run": 1, "status": "ok", "seconds": 10, "input_tokens": 5, "output_tokens": 5,
              "metrics": {**cc.categorize([]), "requirement_exact": 1.0, "requirement_loose": 1.0, "cited_task_rate": 0, "valid_cited_task_rate": 0, "tasks": 3}}
        failed = {"scenario": "s", "condition": "llm", "run": 2, "status": "api_error", "seconds": 120}
        summary = cc.summarize([ok, failed])["by_condition"]["llm"]
        self.assertEqual((summary["runs"], summary["failures"], summary["violation_free_runs"]), (2, 1, 1))
        self.assertEqual(summary["requirement_exact"], 0.5)
        self.assertEqual(summary["seconds"]["max"], 120)


if __name__ == "__main__":
    unittest.main()
