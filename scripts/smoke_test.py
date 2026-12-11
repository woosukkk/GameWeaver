"""End-to-end smoke check of a running GameWeaver: sign up, plan, list, clean up, log out (stdlib only).

Usage: python scripts/smoke_test.py <base_url> [--ai]
  --ai  also makes one AI plan (one paid model run, about a minute).
Creates a throwaway account (random @example.test email and password, never printed) and deletes the plans it made.
There is no account-deletion API, so the empty test account stays in the database.
"""
import json
import secrets
import sys
import time
import urllib.request
from http.cookies import SimpleCookie

PROJECT = {"name": "배포 점검", "genre": "Puzzle", "engine": "Unity", "dimension": "2D", "platform": "Mobile", "duration_weeks": 4,
           "deadline": "", "goal": "MVP", "content_scale": "소규모", "reference_games": [], "mandatory_features": ["Hint System"],
           "excluded_features": [], "completed_features": [], "available_assets": [], "constraints": [],
           "description": "퍼즐 단계 20개, 되돌리기와 힌트가 있는 모바일 퍼즐", "use_ai": False}
MEMBERS = [{"id": "member_01", "name": "가", "skills": {"Programming": 4, "Unity": 3}, "available_hours_per_week": 12},
           {"id": "member_02", "name": "나", "skills": {"Art": 4, "UI": 3}, "available_hours_per_week": 10}]


def call(base, path, payload=None, method=None, headers=None, timeout=60):
    request = urllib.request.Request(base + path, data=json.dumps(payload).encode() if payload is not None else None,
                                     method=method or ("POST" if payload is not None else "GET"), headers=dict(headers or {}))
    if payload is not None:
        request.add_header("Content-Type", "application/json")
    started = time.perf_counter()
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read()
        return round(time.perf_counter() - started, 2), json.loads(body) if body else None, response.headers


def summarize(plan, seconds):
    tasks = plan["tasks"]
    return {"seconds": seconds, "ai_used": plan["ai"]["used"], "valid": plan["validation"]["valid"], "tasks": len(tasks),
            "cited_tasks": sum(bool(task.get("evidence_source_ids")) for task in tasks), "fallback": plan["ai"].get("fallback_reason")}


def run(base, use_ai=False):
    base = base.rstrip("/")
    report = {"base": base, "steps": {}}
    seconds, health, _ = call(base, "/api/health")
    report["steps"]["health"] = {"seconds": seconds, **health}
    email = f"smoke-{int(time.time())}-{secrets.token_hex(3)}@example.test"
    seconds, _, headers = call(base, "/api/auth/register", {"email": email, "password": secrets.token_urlsafe(18)})
    jar = SimpleCookie()
    for value in headers.get_all("Set-Cookie") or []:
        jar.load(value)
    auth = {"Cookie": "; ".join(f"{key}={morsel.value}" for key, morsel in jar.items()), "X-CSRF-Token": jar["gameweaver_csrf"].value}
    report["steps"]["register"] = {"seconds": seconds}
    seconds, me, _ = call(base, "/api/auth/me", headers=auth)
    report["steps"]["me"] = {"seconds": seconds, "signed_in": bool(me and me.get("user"))}
    keys = []
    try:
        for name, ai in (("rule_plan", False), ("ai_plan", True)):
            if ai and not use_ai:
                continue
            seconds, plan, _ = call(base, "/api/plan", {"project": {**PROJECT, "use_ai": ai}, "members": MEMBERS}, headers=auth, timeout=300)
            keys.append(plan["project_key"])
            report["steps"][name] = summarize(plan, seconds)
        seconds, projects, _ = call(base, "/api/projects", headers=auth)
        listed = {item.get("project_key") for item in (projects.get("projects", projects) if isinstance(projects, dict) else projects)}
        report["steps"]["list"] = {"seconds": seconds, "all_listed": set(keys) <= listed}
    finally:  # never leave test plans behind, even when a step fails
        for key in keys:
            call(base, f"/api/projects/{key}", method="DELETE", headers=auth)
        report["steps"]["cleanup"] = {"deleted_projects": len(keys)}
        call(base, "/api/auth/logout", {}, headers=auth)
    return report


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    print(json.dumps(run(sys.argv[1], "--ai" in sys.argv[2:]), ensure_ascii=False, indent=2))
