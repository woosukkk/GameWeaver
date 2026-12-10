import unittest
from email.message import Message
from unittest.mock import patch

from scripts import smoke_test


def _headers(cookies=()):
    headers = Message()
    for cookie in cookies:
        headers["Set-Cookie"] = cookie
    return headers


class SmokeTestScriptTests(unittest.TestCase):
    def fake_call(self, fail_on=None):
        calls = []

        def call(base, path, payload=None, method=None, headers=None, timeout=60):
            calls.append((method or ("POST" if payload is not None else "GET"), path, payload))
            if path == fail_on:
                raise OSError("network down")
            if path == "/api/health":
                return 0.1, {"status": "ok", "retrieval": "hybrid"}, _headers()
            if path == "/api/auth/register":
                return 0.2, {"user": {"id": 1}}, _headers(["gameweaver_session=s; Path=/", "gameweaver_csrf=c; Path=/"])
            if path == "/api/auth/me":
                return 0.1, {"user": {"id": 1}}, _headers()
            if path == "/api/plan":
                ai = payload["project"]["use_ai"]
                plan = {"project_key": f"key-{ai}", "tasks": [{"evidence_source_ids": ["a"]}, {}],
                        "ai": {"used": ai, "fallback_reason": None}, "validation": {"valid": True}}
                return 1.0, plan, _headers()
            if path == "/api/projects":
                return 0.1, {"projects": [{"project_key": "key-False"}, {"project_key": "key-True"}]}, _headers()
            return 0.1, None, _headers()
        return calls, call

    def test_signs_up_plans_lists_and_deletes_its_plans_without_leaking_the_password(self):
        calls, call = self.fake_call()
        with patch.object(smoke_test, "call", side_effect=call):
            report = smoke_test.run("https://example.test/", use_ai=True)
        steps = report["steps"]
        self.assertTrue(steps["me"]["signed_in"])
        self.assertEqual({"seconds": 1.0, "ai_used": True, "valid": True, "tasks": 2, "cited_tasks": 1, "fallback": None}, steps["ai_plan"])
        self.assertTrue(steps["list"]["all_listed"])
        self.assertIn(("DELETE", "/api/projects/key-False", None), calls)
        self.assertIn(("DELETE", "/api/projects/key-True", None), calls)
        password = next(payload["password"] for _, path, payload in calls if path == "/api/auth/register")
        self.assertNotIn(password, str(report))

    def test_failed_step_still_deletes_created_plans_and_logs_out(self):
        calls, call = self.fake_call(fail_on="/api/projects")
        with patch.object(smoke_test, "call", side_effect=call), self.assertRaises(OSError):
            smoke_test.run("https://example.test", use_ai=False)
        self.assertIn(("DELETE", "/api/projects/key-False", None), calls)
        self.assertEqual("/api/auth/logout", calls[-1][1])
        self.assertFalse(any(payload and payload.get("project", {}).get("use_ai") for _, _, payload in calls))


if __name__ == "__main__":
    unittest.main()
