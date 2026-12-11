import copy
import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]


class ScopeAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("gameweaver_scope_test_app", ROOT / "app.py")
        cls.app = importlib.util.module_from_spec(spec)
        with patch("gameweaver.config.load_env"), patch("gameweaver.repository.ProjectRepository"):
            spec.loader.exec_module(cls.app)

    def setUp(self):
        self.saved = {"id": 7, "project_key": "project-1", "version": 3, "status": "draft",
                      "input": {"project": {"id": "project-1", "name": "Puzzle", "excluded_features": []}},
                      "result": {"tasks": [{"id": "core"}, {"id": "hint"}], "revision_request": ""}}
        self.repository = Mock()
        self.repository.get.return_value = self.saved
        self.repository.can_edit.return_value = True
        self.repository.save.return_value = {"plan_id": 8, "project_key": "project-1", "version": 4, "status": "draft"}
        self.repo_patch = patch.object(self.app, "REPOSITORY", self.repository)
        self.repo_patch.start()
        self.addCleanup(self.repo_patch.stop)
        self.report = {"needed": True, "can_apply": True, "message": "다음 버전으로 연기합니다.", "saved_hours": 6,
                       "keep": [], "reducible": [], "deferred": [{"task_id": "hint", "name": "Hint System"}],
                       "before": {"total_hours": 46}, "after": {"total_hours": 40}}

    def test_static_types_do_not_depend_on_the_os_registry(self):
        handler = self.app.Handler.__new__(self.app.Handler)
        for path, expected in (("/app.js", "text/javascript"), ("/ui.css", "text/css"), ("/knowledge-map.json", "application/json"), ("/", "text/html")):
            with self.subTest(path=path):
                self.assertEqual(expected, handler.guess_type(path + ("index.html" if path == "/" else "")))

    def test_pages_are_revalidated_so_a_deploy_never_serves_old_asset_versions(self):
        for path, cached in (("/", False), ("/knowledge-map.html", False), ("/app.js", True)):
            handler = self.app.Handler.__new__(self.app.Handler)
            handler.request_version, handler.wfile, handler._headers_buffer, handler.path = "HTTP/1.1", io.BytesIO(), [], path
            handler._trace_id = Mock(return_value="trace")
            handler.end_headers()
            with self.subTest(path=path):
                self.assertEqual(not cached, "Cache-Control: no-cache" in handler.wfile.getvalue().decode())

    def test_every_response_carries_security_headers(self):
        handler = self.app.Handler.__new__(self.app.Handler)
        handler.request_version, handler.wfile, handler._headers_buffer, handler.path = "HTTP/1.1", io.BytesIO(), [], "/api/health"
        handler._trace_id, handler.log_request = Mock(return_value="trace"), Mock()
        handler._json(200, {"status": "ok"})
        sent = handler.wfile.getvalue().decode()
        for header in ("X-Content-Type-Options: nosniff", "X-Frame-Options: DENY", "Referrer-Policy: strict-origin-when-cross-origin"):
            self.assertIn(header, sent)

    def test_warm_retrieval_reports_vector_or_fallback_status_for_health(self):
        cases = (([{"retrieval_method": "hybrid"}], "hybrid"),
                 ([{"retrieval_method": "lexical-fallback", "retrieval_warning": "index-missing"}], "lexical-fallback:index-missing"))
        for rows, expected in cases:
            with self.subTest(expected=expected), patch("gameweaver.rag.retrieve", return_value=rows):
                self.app.warm_retrieval()
                self.assertEqual(expected, self.app.RETRIEVAL_STATUS)
        with patch("gameweaver.rag.retrieve", side_effect=RuntimeError("private")):
            self.app.warm_retrieval()
        self.assertEqual("warmup-failed", self.app.RETRIEVAL_STATUS)

    def handler(self, payload=None, path="/api/plans/7/scope-reduction"):
        handler = self.app.Handler.__new__(self.app.Handler)
        handler.path = path
        handler._require_user = Mock(return_value={"id": 21})
        handler._csrf_valid = Mock(return_value=True)
        handler._json = Mock()
        raw = json.dumps({} if payload is None else payload).encode()
        handler.headers = {"Content-Length": str(len(raw))}
        handler.rfile = io.BytesIO(raw)
        handler.trace_id = "scope-test"
        handler.command = "POST"
        return handler

    def response(self, handler):
        return handler._json.call_args.args

    def test_preview_reads_authorized_saved_plan_without_writing(self):
        handler = self.handler()
        before = copy.deepcopy(self.saved)
        with patch.object(self.app, "preview_scope", return_value=self.report) as preview:
            handler.do_GET()
        status, report = self.response(handler)
        self.assertEqual(200, status)
        self.repository.get.assert_called_once_with(7, 21)
        self.repository.can_edit.assert_called_once_with("project-1", 21)
        preview.assert_called_once_with(self.saved["input"], self.saved["result"])
        self.assertEqual((7, 3, True), (report["source_plan_id"], report["source_version"], report["can_edit"]))
        self.assertEqual(before, self.saved)
        self.repository.save.assert_not_called()

    def test_viewer_and_completed_preview_disable_application(self):
        for viewer, completed in ((True, False), (False, True)):
            with self.subTest(viewer=viewer, completed=completed):
                self.repository.can_edit.return_value = not viewer
                self.saved["status"] = "completed" if completed else "draft"
                handler = self.handler()
                with patch.object(self.app, "preview_scope", return_value=copy.deepcopy(self.report)):
                    handler.do_GET()
                status, report = self.response(handler)
                self.assertEqual(200, status)
                self.assertFalse(report["can_apply"])
                self.assertEqual(not viewer, report["can_edit"])
        self.repository.save.assert_not_called()

    def test_application_saves_new_draft_from_server_copy_with_parent(self):
        handler = self.handler()
        before = copy.deepcopy(self.saved)
        new_input = copy.deepcopy(self.saved["input"])
        new_input["project"]["excluded_features"] = ["Hint System"]
        result = {"tasks": [{"id": "core"}], "scope_change": copy.deepcopy(self.report), "revision_request": "범위 축소"}
        with patch.object(self.app, "apply_scope", return_value=(new_input, result)) as apply:
            handler.do_POST()
        status, response = self.response(handler)
        self.assertEqual(200, status)
        apply.assert_called_once_with(self.saved["input"], self.saved["result"])
        self.repository.save.assert_called_once_with(new_input, result, parent_plan_id=7, user_id=21, require_existing=True)
        self.assertEqual((8, 4, "draft"), (response["plan_id"], response["version"], response["status"]))
        self.assertEqual(["Hint System"], response["input"]["project"]["excluded_features"])
        self.assertNotIn("input", result)
        self.assertEqual((7, 3), (response["scope_change"]["source_plan_id"], response["scope_change"]["source_version"]))
        self.assertEqual(before, self.saved)

    def test_private_or_missing_plan_returns_404_before_calculation_or_save(self):
        self.repository.get.return_value = None
        for method in ("do_GET", "do_POST"):
            with self.subTest(method=method), patch.object(self.app, "preview_scope") as preview, patch.object(self.app, "apply_scope") as apply:
                handler = self.handler()
                getattr(handler, method)()
                self.assertEqual(404, self.response(handler)[0])
                preview.assert_not_called()
                apply.assert_not_called()
        self.repository.can_edit.assert_not_called()
        self.repository.save.assert_not_called()

    def test_viewer_application_is_forbidden_before_calculation(self):
        self.repository.can_edit.return_value = False
        handler = self.handler()
        with patch.object(self.app, "apply_scope") as apply:
            handler.do_POST()
        self.assertEqual(403, self.response(handler)[0])
        apply.assert_not_called()
        self.repository.save.assert_not_called()

    def test_membership_revoked_between_preview_and_save_returns_403(self):
        self.repository.save.side_effect = PermissionError("계획을 변경할 편집 권한이 없습니다.")
        new_input = copy.deepcopy(self.saved["input"])
        result = {"tasks": [], "scope_change": copy.deepcopy(self.report)}
        handler = self.handler()
        with patch.object(self.app, "apply_scope", return_value=(new_input, result)):
            handler.do_POST()
        self.assertEqual(403, self.response(handler)[0])
        self.repository.save.assert_called_once_with(new_input, result, parent_plan_id=7, user_id=21, require_existing=True)

    def test_completed_plan_and_client_supplied_replacements_are_rejected(self):
        invalid = (("completed", {}), ("draft", {"input": {"project": {"id": "foreign"}}}),
                   ("draft", {"tasks": []}), ("draft", {"parent_plan_id": 99}), ("draft", []))
        for state, payload in invalid:
            with self.subTest(state=state, payload=payload), patch.object(self.app, "apply_scope") as apply:
                self.saved["status"] = state
                handler = self.handler(payload)
                handler.do_POST()
                self.assertEqual(400, self.response(handler)[0])
                apply.assert_not_called()
        self.repository.save.assert_not_called()

    def test_invalid_ids_and_extra_path_segments_are_rejected(self):
        for value in ("abc", "0", "-1", "7/extra", str(2 ** 64), "9" * 4400):
            for method in ("do_GET", "do_POST"):
                with self.subTest(value=value, method=method):
                    handler = self.handler(path=f"/api/plans/{value}/scope-reduction")
                    getattr(handler, method)()
                    self.assertEqual(400, self.response(handler)[0])
        self.repository.get.assert_not_called()
        self.repository.save.assert_not_called()

    def test_calculation_errors_do_not_save_or_mutate_source(self):
        before = copy.deepcopy(self.saved)
        for method, function in (("do_GET", "preview_scope"), ("do_POST", "apply_scope")):
            with self.subTest(method=method), patch.object(self.app, function, side_effect=ValueError("필수 기능을 유지해야 합니다.")):
                handler = self.handler()
                getattr(handler, method)()
                self.assertEqual(400, self.response(handler)[0])
        self.assertEqual(before, self.saved)
        self.repository.save.assert_not_called()

    def test_authentication_and_csrf_are_required_before_repository_access(self):
        for method in ("do_GET", "do_POST"):
            with self.subTest(method=method):
                handler = self.handler()
                handler._require_user.return_value = None
                getattr(handler, method)()
        handler = self.handler()
        handler._csrf_valid.return_value = False
        handler.do_POST()
        self.assertEqual(403, self.response(handler)[0])
        self.repository.get.assert_not_called()
        self.repository.save.assert_not_called()

    def test_real_scope_functions_preview_and_apply_saved_tasks(self):
        self.saved["input"] = {
            "project": {"id": "project-1", "name": "Scope integration", "genre": "Puzzle", "engine": "Unity",
                        "dimension": "2D", "goal": "MVP", "duration_weeks": 1, "mandatory_features": []},
            "members": [{"id": value, "name": value, "skills": {"Programming": 3}, "available_hours_per_week": 4}
                        for value in ("member-a", "member-b")],
        }
        self.saved["result"] = {
            "tasks": [{"id": value, "name": value, "category": "Gameplay", "required_skills": {"Programming": 2},
                       "estimated_hours": hours, "mandatory": required, "dependencies": dependencies,
                       "deliverables": ["시험 모듈"], "acceptance_criteria": ["입력과 예상 결과를 비교합니다."], "evidence_source_ids": []}
                      for value, hours, required, dependencies in (("core-a", 4, True, []), ("core-b", 4, True, []), ("optional", 6, False, ["core-a"]))],
            "harness": {"rules": []}, "knowledge_references": [], "revision_request": "",
        }
        before = copy.deepcopy(self.saved)
        preview_handler = self.handler()
        preview_handler.do_GET()
        status, report = self.response(preview_handler)
        self.assertEqual(200, status)
        self.assertTrue(report["can_apply"])
        self.assertEqual((14, 8, 6), (report["before"]["total_hours"], report["after"]["total_hours"], report["saved_hours"]))
        self.repository.save.assert_not_called()
        apply_handler = self.handler()
        apply_handler.do_POST()
        status, result = self.response(apply_handler)
        self.assertEqual(200, status)
        self.assertEqual({"core-a", "core-b"}, {task["id"] for task in result["tasks"]})
        self.assertTrue(result["validation"]["valid"])
        self.assertEqual(["optional"], result["input"]["project"]["excluded_features"])
        self.assertEqual(7, self.repository.save.call_args.kwargs["parent_plan_id"])
        self.assertEqual(before, self.saved)


if __name__ == "__main__":
    unittest.main()
