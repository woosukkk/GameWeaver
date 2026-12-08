"""Local load test for GameWeaver's non-AI endpoints (stdlib only). Creates and deletes its own test plans.

Usage: python scripts/load_test.py [base_url]   (default http://127.0.0.1:8000; use 127.0.0.1, not localhost, on Windows)
AI endpoints are left out on purpose: each call is a paid model request.
"""
import json
import sys
import secrets
import statistics
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.cookies import SimpleCookie

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")


def call(path, payload=None, method=None, headers=None):
    request = urllib.request.Request(BASE + path, data=json.dumps(payload).encode() if payload is not None else None,
                                     method=method or ("POST" if payload is not None else "GET"), headers=headers or {})
    if payload is not None:
        request.add_header("Content-Type", "application/json")
    start = time.perf_counter()
    with urllib.request.urlopen(request, timeout=30) as response:
        body = response.read()
        return (time.perf_counter() - start) * 1000, response.status, body, response.headers


# A fresh test account; its session and CSRF cookies are reused by every worker.
_, _, _, headers = call("/api/auth/register", {"email": f"e2e-load-{int(time.time())}@example.test", "password": secrets.token_urlsafe(16)})
jar = SimpleCookie()
for value in headers.get_all("Set-Cookie"):
    jar.load(value)
auth = {"Cookie": "; ".join(f"{k}={v.value}" for k, v in jar.items()), "X-CSRF-Token": jar["gameweaver_csrf"].value}
plan_input = {"project": {"name": "부하 시험", "genre": "Roguelike", "engine": "Unity", "dimension": "2D", "platform": "PC", "duration_weeks": 4,
                          "deadline": "", "goal": "MVP", "content_scale": "소규모", "reference_games": [], "mandatory_features": ["Boss Battle"],
                          "excluded_features": [], "completed_features": [], "available_assets": [], "constraints": [], "description": "부하 시험",
                          "use_ai": False},
              "members": [{"id": "member_01", "name": "가", "skills": {"Programming": 4, "Unity": 3}, "available_hours_per_week": 12},
                          {"id": "member_02", "name": "나", "skills": {"Art": 4, "UI": 3}, "available_hours_per_week": 10}]}
created = []


def scenario(name, fn, total, workers):
    timings, errors = [], 0
    started = time.perf_counter()
    with ThreadPoolExecutor(workers) as pool:
        for result in pool.map(lambda _: _safe(fn), range(total)):
            if result is None:
                errors += 1
            else:
                timings.append(result)
    elapsed = time.perf_counter() - started
    timings.sort()
    p95 = timings[int(len(timings) * 0.95) - 1] if timings else 0
    print(f"{name:<34} {total:>4}건 동시 {workers:>2} | 초당 {total / elapsed:6.1f}건 | 중앙값 {statistics.median(timings):6.1f}ms | p95 {p95:6.1f}ms | 실패 {errors}")


def _safe(fn):
    try:
        return fn()
    except Exception:
        return None


def make_plan():
    ms, _, body, _ = call("/api/plan", json.loads(json.dumps(plan_input)), headers=auth)
    created.append(json.loads(body)["project_key"])
    return ms


scenario("정적 화면 GET /", lambda: call("/")[0], 300, 20)
scenario("상태 확인 GET /api/health", lambda: call("/api/health")[0], 300, 20)
scenario("최근 계획 GET /api/projects", lambda: call("/api/projects", headers=auth)[0], 200, 10)
scenario("규칙 기반 계획 생성 POST /api/plan", make_plan, 60, 10)
for key in set(created):
    call(f"/api/projects/{key}", method="DELETE", headers=auth)
print(f"정리: 시험 계획 {len(set(created))}개 프로젝트 삭제")
