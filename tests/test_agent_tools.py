import copy
import io
import json
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

from gameweaver.ai import AIError, PlanningAgent, TASK_SCHEMA, _check_tasks, _tool_definitions
from gameweaver.planner import _normalize, build_harness, create_plan
from tests.test_planner import SAMPLE


def task(name="Boss Battle", dependencies=None):
    return {"name": name, "category": "Gameplay", "required_skills": [{"name": "Unity", "level": 3}],
            "estimated_hours": 8, "dependencies": dependencies or [], "mandatory": True,
            "deliverables": [name + " 시험 장면"],
            "acceptance_criteria": ["정상 입력과 실패 입력을 실행해 상태 전환 및 재시작 결과를 확인합니다."],
            "evidence_source_ids": []}


def final_response(tasks=None):
    return {"status": "completed", "output_text": json.dumps({"summary": "검토할 초안", "core_loop": ["전투"],
            "tasks": tasks or [task()]}, ensure_ascii=False), "usage": {"input_tokens": 20, "output_tokens": 30}}


def tool_call(name="search_knowledge", arguments=None, call_id="call1"):
    return {"status": "completed", "output": [{"type": "function_call", "name": name, "call_id": call_id,
            "arguments": json.dumps(arguments if arguments is not None else {"query": "저장 불러오기"})}]}


class AgentToolTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict("os.environ", {"GAMEWEAVER_RAG_MODE": "lexical"})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.payload = copy.deepcopy(SAMPLE)
        self.payload["project"]["use_ai"] = True
        self.data = _normalize(self.payload)
        self.harness = build_harness(self.data["project"])

    def agent(self, responses, **kwargs):
        agent = PlanningAgent("fake-private-key", **kwargs)
        agent._request = Mock(side_effect=responses)
        return agent

    def plan(self, agent, harness=None):
        return agent.plan(self.data["project"], self.data["members"], harness or self.harness)

    def test_strict_schema_contains_contract_fields_and_registered_tools_only(self):
        fields = TASK_SCHEMA["properties"]["tasks"]["items"]
        self.assertEqual(set(fields["properties"]), set(fields["required"]))
        tools = _tool_definitions(["search_knowledge", "run_shell", "confirm_plan"])
        self.assertEqual(["search_knowledge"], [value["name"] for value in tools])
        self.assertTrue(tools[0]["strict"])
        self.assertFalse(tools[0]["parameters"]["additionalProperties"])

    def test_search_output_and_reasoning_are_carried_into_next_request(self):
        evidence = {"source_id": "new-public", "title": "저장 설계", "excerpt": "저장할 상태를 구분합니다."}
        first = tool_call()
        first["output"].insert(0, {"type": "reasoning", "id": "rs1", "summary": [], "encrypted_content": "opaque"})
        final_task = task()
        final_task["evidence_source_ids"] = ["new-public"]
        agent = self.agent([first, final_response([final_task])])
        with patch("gameweaver.rag.retrieve", return_value=[evidence]):
            result = self.plan(agent)
        self.assertEqual(["new-public"], result["tasks"][0]["evidence_source_ids"])
        body = agent._request.call_args.args[0]
        self.assertIn(first["output"][0], body["input"])
        context = json.loads(body["input"][0]["content"])
        hours = sum(member["available_hours_per_week"] for member in self.data["members"])
        self.assertEqual(hours * self.data["project"]["duration_weeks"], context["team_capacity"]["total_hours"])
        tool_output = next(value for value in body["input"] if value.get("type") == "function_call_output")
        self.assertEqual("call1", tool_output["call_id"])
        self.assertEqual("new-public", json.loads(tool_output["output"])["evidence"][0]["source_id"])
        self.assertFalse(body["store"])
        self.assertFalse(body["parallel_tool_calls"])
        self.assertEqual(2, agent.last_trace["model_calls"])
        self.assertEqual(1, agent.last_trace["tool_calls"])
        self.assertNotIn("저장 불러오기", json.dumps(agent.last_trace))
        self.assertNotIn(agent.api_key, json.dumps(agent.last_trace))

    def test_validate_and_preview_use_real_read_only_planner_functions(self):
        for name in ("validate_plan", "preview_assignment"):
            with self.subTest(name=name):
                before = copy.deepcopy(self.data)
                agent = self.agent([tool_call(name, {"tasks": [task()]}), final_response()])
                self.plan(agent)
                output = agent._request.call_args.args[0]["input"][-1]
                result = json.loads(output["output"])
                self.assertIn("valid" if name == "validate_plan" else "validation", result)
                if name == "preview_assignment":
                    self.assertTrue(result["assignments"])
                self.assertEqual(before, self.data)

    def test_unregistered_tool_never_executes(self):
        agent = self.agent([tool_call("delete_project", {})])
        with patch.object(agent, "_execute_tool") as execute, self.assertRaises(AIError):
            self.plan(agent)
        execute.assert_not_called()
        self.assertEqual("unregistered_tool", agent.last_trace["termination_reason"])

    def test_malformed_arguments_are_returned_without_raw_input(self):
        call = tool_call(arguments={"query": ["private-invalid-query"]})
        agent = self.agent([call, final_response()])
        self.plan(agent)
        output = agent._request.call_args.args[0]["input"][-1]["output"]
        self.assertIn("error", json.loads(output))
        self.assertNotIn("private-invalid-query", output)
        self.assertEqual("rejected", agent.last_trace["events"][0]["status"])

    def test_repeated_tool_request_is_stopped(self):
        agent = self.agent([tool_call(), tool_call(call_id="call2")])
        with patch("gameweaver.rag.retrieve", return_value=[]), self.assertRaises(AIError):
            self.plan(agent)
        self.assertEqual("repeated_tool_call", agent.last_trace["termination_reason"])

    def test_tool_and_model_call_budgets_are_enforced(self):
        agent = self.agent([tool_call()], max_tool_calls=0)
        with self.assertRaises(AIError):
            self.plan(agent)
        self.assertEqual("tool_call_limit", agent.last_trace["termination_reason"])
        agent = self.agent([tool_call()], max_model_calls=1)
        with self.assertRaises(AIError):
            self.plan(agent)
        self.assertEqual("none", agent._request.call_args.args[0]["tool_choice"])
        self.assertEqual("model_call_limit", agent.last_trace["termination_reason"])

    def test_budget_is_shared_with_planner_validation_retries(self):
        agent = self.agent([final_response([task("Missing mandatory feature")])], max_model_calls=1)
        result = create_plan(self.payload, agent=agent)
        self.assertEqual(1, agent._request.call_count)
        self.assertFalse(result["ai"]["used"])
        self.assertEqual("model_call_limit", result["ai"]["tool_trace"]["termination_reason"])
        self.assertTrue(all(value["deliverables"] for value in result["tasks"]))

    def test_deadline_and_tool_failure_fail_closed(self):
        agent = self.agent([tool_call()])
        agent.start_run()
        agent._deadline = 0
        with self.assertRaises(AIError):
            self.plan(agent)
        agent._request.assert_not_called()
        self.assertEqual("timeout", agent.last_trace["termination_reason"])
        agent = self.agent([tool_call(), final_response()])
        def finish_after_deadline(*args):
            agent._deadline = 0
            return {}
        with patch.object(agent, "_execute_tool", side_effect=finish_after_deadline), self.assertRaises(AIError):
            self.plan(agent)
        self.assertEqual(1, agent._request.call_count)
        self.assertEqual("timeout", agent.last_trace["termination_reason"])
        agent = self.agent([tool_call()])
        with patch.object(agent, "_execute_tool", side_effect=RuntimeError("private-provider-data")), self.assertRaises(AIError) as error:
            self.plan(agent)
        self.assertNotIn("private-provider-data", str(error.exception))
        self.assertEqual("tool_failed", agent.last_trace["termination_reason"])

    def test_incomplete_or_malformed_provider_response_is_rejected(self):
        for response in ([1], {"output": {}}, {"usage": [1]}, {"status": "incomplete", "output_text": "{}"}):
            with self.subTest(response=response), self.assertRaises(AIError):
                self.plan(self.agent([response]))

    def test_duplicate_call_id_and_malformed_name_are_rejected(self):
        for first, second, reason in ((tool_call(), tool_call(arguments={"query": "다른 검색"}), "invalid_tool_call"),
                                      (tool_call(name=[]), None, "unregistered_tool")):
            agent = self.agent([first, second] if second else [first])
            with patch("gameweaver.rag.retrieve", return_value=[]), self.assertRaises(AIError):
                self.plan(agent)
            self.assertEqual(reason, agent.last_trace["termination_reason"])

    def test_http_error_details_and_network_errors_are_not_exposed(self):
        for error in (HTTPError("https://example.invalid", 400, "bad", {}, io.BytesIO(b"private-response")), URLError("private-host")):
            agent = PlanningAgent("fake-private-key")
            agent.start_run()
            with patch("gameweaver.ai.urlopen", side_effect=error), self.assertRaises(AIError) as caught:
                agent._request({})
            self.assertNotIn("private", str(caught.exception))
            self.assertEqual("provider_error", agent.last_trace["termination_reason"])

    def test_env_budget_and_reasoning_effort_reach_every_request(self):
        with patch.dict("os.environ", {"OPENAI_API_KEY": "k", "GAMEWEAVER_AI_TIMEOUT": "abc", "OPENAI_REASONING_EFFORT": "low"}):
            agent = PlanningAgent.from_env()
        self.assertEqual((120, "low"), (agent.timeout, agent.reasoning_effort))
        with patch.dict("os.environ", {"OPENAI_API_KEY": "k", "GAMEWEAVER_AI_TIMEOUT": "500", "OPENAI_REASONING_EFFORT": ""}):
            agent = PlanningAgent.from_env()
        self.assertEqual((180, None), (agent.timeout, agent.reasoning_effort))
        agent = PlanningAgent("k", reasoning_effort="low")
        agent.start_run()
        sent = []
        response = Mock(read=Mock(return_value=b"{}"))
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        with patch("gameweaver.ai.urlopen", side_effect=lambda request, timeout: sent.append(json.loads(request.data)) or response):
            agent._request({"model": "m"})
        self.assertEqual({"effort": "low"}, sent[0]["reasoning"])

    def test_progress_is_reported_while_planning_and_a_broken_listener_is_ignored(self):
        events = []
        agent = self.agent([tool_call("validate_plan", {"tasks": [task()]}), final_response()])
        agent.on_event = events.append
        self.plan(agent)
        self.assertEqual("AI가 계획을 쓰고 있어요 (1/3)", events[0])
        self.assertTrue(events[1].startswith(("검증 통과", "검증에서 고칠 점을 찾았어요")), events[1])
        self.assertEqual("AI가 계획을 다시 고쳐 쓰고 있어요 (2/3)", events[2])
        broken = self.agent([final_response()])
        broken.on_event = Mock(side_effect=OSError("browser closed"))
        self.assertEqual("Boss Battle", self.plan(broken)["tasks"][0]["name"])

    def test_invalid_contract_never_becomes_valid_model_output(self):
        for field, value in (("deliverables", []), ("acceptance_criteria", [""]), ("estimated_hours", True), ("evidence_source_ids", [1])):
            invalid = task()
            invalid[field] = value
            with self.subTest(field=field), self.assertRaises(AIError):
                self.plan(self.agent([final_response([invalid])]))
        with self.assertRaises(ValueError):
            _check_tasks([])


if __name__ == "__main__":
    unittest.main()
