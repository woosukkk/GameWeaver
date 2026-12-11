"""GameWeaver HTTP API and static web server (standard library only)."""

import json
import logging
import os
import secrets
import sys
import threading
import time
from http.cookies import SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from gameweaver import create_plan, refine_plan
from gameweaver.config import load_env
from gameweaver.ai import AIError, PlanningAgent
from gameweaver.assist import as_documents, draft, knowledge_gaps, research, unfamiliar
from gameweaver.planner import _normalize
from gameweaver.rag import retrieve
from gameweaver.auth import RateLimiter, csrf_token
from gameweaver.intake import intake_turn
from gameweaver.observability import event, request_id
from gameweaver.repository import ProjectRepository
from gameweaver.scope import apply_scope, preview_scope

ROOT = Path(__file__).parent
load_env(ROOT / ".env")
REPOSITORY = ProjectRepository()
AUTH_LIMITER = RateLimiter()
# ponytail: process-local limiter; move counters to a shared store when multiple workers are deployed.
IP_AUTH_LIMITER = RateLimiter(limit=20)
# Each intake turn is one paid model call; 40 turns per user per 10 minutes.
INTAKE_LIMITER = RateLimiter(limit=40, window_seconds=600)
# Research and drafts are heavier calls (web search, long text); 20 per user per 10 minutes.
ASSIST_LIMITER = RateLimiter(limit=20, window_seconds=600)
LOGGER = logging.getLogger("gameweaver")
if not LOGGER.handlers:
    handler = logging.StreamHandler(sys.stdout)  # hosts such as Railway label every stderr line as an error
    handler.setFormatter(logging.Formatter("%(message)s"))
    LOGGER.addHandler(handler)
LOGGER.setLevel(logging.INFO)
RETRIEVAL_STATUS = "not-started"  # set by warm_retrieval; shown in /api/health so a deploy proves vector search works


def effort_factors(payload, user_id):
    project = payload["project"]
    return {item["task_name"]: item["effort_factor"] for item in REPOSITORY.calibrations(user_id=user_id) if item["genre"] == project["genre"] and item["engine"] == project["engine"]}


def warm_retrieval():
    """Load the semantic encoder at startup; the first load takes ~25s and would otherwise land on the first AI plan."""
    global RETRIEVAL_STATUS
    from gameweaver.rag import retrieve
    RETRIEVAL_STATUS = "warming"
    try:
        rows = retrieve({"name": "warmup", "genre": "Roguelike", "engine": "Unity", "dimension": "2D", "platform": "PC", "goal": "MVP",
                  "content_scale": "소규모", "description": "warmup", "mandatory_features": [], "reference_games": [], "use_ai": True})
        # retrieve() never raises on vector failure; it falls back to keywords and names the reason in a warning.
        warning = rows[0].get("retrieval_warning") if rows else "no-results"
        RETRIEVAL_STATUS = f"lexical-fallback:{warning}" if warning else rows[0]["retrieval_method"]
        LOGGER.info(event("retrieval_warmup", status=RETRIEVAL_STATUS))
    except Exception as exc:  # warming is best effort
        RETRIEVAL_STATUS = "warmup-failed"
        LOGGER.warning(event("retrieval_warmup_failed", error_type=type(exc).__name__))


def _scope_plan_id(path):
    parts = path.split("/")
    try:
        plan_id = int(parts[3]) if len(parts) == 5 else 0
        if not 0 < plan_id < 2 ** 64:
            raise ValueError
    except ValueError:
        raise ValueError("계획 ID가 올바르지 않습니다.") from None
    return plan_id


class Handler(SimpleHTTPRequestHandler):
    # Fixed types: Windows' registry can map .js to text/plain, which nosniff then refuses to run.
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".html": "text/html", ".js": "text/javascript", ".css": "text/css",
                      ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png"}

    def __init__(self, *args, **kwargs):
        self.started_at = time.monotonic()
        self.trace_id = None
        self.user_id = None
        super().__init__(*args, directory=str(ROOT / "web"), **kwargs)

    def _trace_id(self):
        if not self.trace_id:
            self.trace_id = request_id(self.headers.get("X-Request-ID"))
        return self.trace_id

    def log_request(self, code="-", size="-"):
        LOGGER.info(event("http_request", request_id=self._trace_id(), method=self.command, path=urlparse(self.path).path, status=code, duration_ms=round((time.monotonic() - self.started_at) * 1000, 1), user_id=self.user_id))

    def log_message(self, format, *args):
        LOGGER.warning(event("server_message", request_id=self._trace_id(), message=format % args))

    def end_headers(self):
        self.send_header("X-Request-ID", self._trace_id())
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")  # no page is meant to be framed; blocks clickjacking of signed-in screens
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        if urlparse(self.path).path.endswith(("/", ".html")):  # pages name versioned assets (app.js?v=N), so they must never be served stale
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def _json(self, status, payload, cookies=None):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for cookie in cookies or []:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def _user(self):
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        token = cookie.get("gameweaver_session")
        user = REPOSITORY.session_user(token.value if token else None)
        self.user_id = user["id"] if user else None
        return user

    def _cookies(self):
        return SimpleCookie(self.headers.get("Cookie", ""))

    def _csrf_valid(self):
        cookie = self._cookies().get("gameweaver_csrf")
        supplied = self.headers.get("X-CSRF-Token", "")
        return bool(cookie and supplied and secrets.compare_digest(cookie.value, supplied))

    def _csrf_cookie(self, token=None, clear=False):
        secure = "; Secure" if os.getenv("APP_ENV") == "production" else ""
        return f"gameweaver_csrf={token or ''}; SameSite=Lax; Path=/; Max-Age={'0' if clear else '2592000'}{secure}"

    def _plan_documents(self, plan_input, user, send):
        """Project documents for planning. When stored knowledge is thin, web research fills the gap before the plan."""
        send(message="내부 자료와 비슷한 프로젝트를 살펴보고 있어요")
        documents = REPOSITORY.search_documents(plan_input["project"], user_id=user["id"])
        agent = PlanningAgent.from_env() if plan_input["project"].get("use_ai") else None
        if not agent:
            return documents, [], []
        normalized = _normalize(plan_input)
        project, members = normalized["project"], normalized["members"]
        retrieved = retrieve(project)
        reasons = knowledge_gaps(project, retrieved, documents, members)
        if not reasons:
            send(message=f"내부 자료로 충분해요 (공개 자료 {len(retrieved)}건, 내 문서 {len(documents)}건)")
            return documents, [], []
        if not ASSIST_LIMITER.allow(user["id"]):
            send(message="자료가 부족하지만 AI 요청 한도에 걸려 웹 검색은 건너뛰어요")
            return documents, [], []
        send(message=f"자료가 부족해요 ({', '.join(reasons)}). 웹에서 찾아볼게요")
        try:
            found = research(project, agent, unfamiliar(project, members))
        except AIError:
            found = []  # planning still runs on what we have; the notice says nothing was found
        finally:
            self._log_ai("auto_research", user, agent)
        send(message=f"웹 자료 {len(found)}건을 찾았어요" if found else "웹에서 새 자료를 찾지 못했어요", items=[item["title"] for item in found])
        return [*documents, *as_documents(found)], found, reasons

    def _make_plan(self, payload, user, send):
        refine = self.path == "/api/refine"
        plan_input = payload["input"] if refine else payload
        documents, found, reasons = self._plan_documents(plan_input, user, send)
        agent = PlanningAgent.from_env() if plan_input["project"].get("use_ai") else None
        if agent:
            agent.on_event = lambda message: send(message=message)
        else:
            send(message="규칙으로 업무를 나누고 담당자를 맞추고 있어요")
        options = {"agent": agent, "effort_factors": effort_factors(plan_input, user["id"]), "knowledge_documents": documents,
                   "similar_cases": REPOSITORY.similar_cases(plan_input["project"], user_id=user["id"])}
        result = refine_plan(payload, **options) if refine else create_plan(payload, **options)
        if result["ai"].get("fallback_reason") and result["ai"].get("requested"):
            send(message="AI 계획을 끝내지 못해 규칙 기반 계획으로 바꿨어요")
        send(message="계획을 저장하고 있어요")
        result.update(REPOSITORY.save(plan_input, result, payload.get("parent_plan_id") if refine else None, user["id"]))
        self._save_research(result["project_key"], found, user)
        result["auto_research"] = {"reasons": reasons, "saved": len(found)} if reasons else None
        return result

    def _start_stream(self):
        """Progress as JSON lines while the plan is made; the last line carries the result or an error."""
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.close_connection = True  # no Content-Length: the body ends when the connection closes

        def send(**fields):
            try:
                self.wfile.write((json.dumps(fields, ensure_ascii=False) + "\n").encode())
                self.wfile.flush()
            except OSError:  # the browser left; the plan is still made and saved
                pass
        return send

    def _save_research(self, project_key, found, user):
        known = {item["source_url"] for item in REPOSITORY.list_documents(project_key, user["id"])}
        for item in found:
            if item["url"] not in known:
                REPOSITORY.save_document({"project_key": project_key, "document_type": "research", "title": item["title"],
                                          "source_url": item["url"], "content": item["summary"]}, user["id"])

    def _log_ai(self, kind, user, agent):
        trace = agent.last_trace or {}
        LOGGER.info(event("ai_call", request_id=self._trace_id(), kind=kind, user_id=user["id"],
                          input_tokens=trace.get("input_tokens", 0), output_tokens=trace.get("output_tokens", 0)))

    def _require_user(self):
        user = self._user()
        if not user:
            self._json(401, {"error": "로그인이 필요합니다."})
        return user

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/health":
            return self._json(200, {"status": "ok", "ai_configured": bool(os.getenv("OPENAI_API_KEY")), "retrieval": RETRIEVAL_STATUS})
        if path == "/api/auth/me":
            user = self._user()
            if not user:
                return self._json(200, {"user": None})  # "not signed in" is an answer, not an error (keeps the console clean)
            csrf = self._cookies().get("gameweaver_csrf")
            return self._json(200, {"user": user}, [] if csrf else [self._csrf_cookie(csrf_token())])
        if path.startswith("/api/") and not (user := self._require_user()):
            return
        if path == "/api/projects":
            return self._json(200, {"projects": REPOSITORY.list(user_id=user["id"])})
        if path == "/api/export":
            # Everything the user can see, as one JSON file: plans with input/result, progress, retrospectives, document list.
            plans = [{**REPOSITORY.get(item["id"], user["id"]), "feedback": REPOSITORY.feedback(item["id"], user["id"])}
                     for item in REPOSITORY.list(limit=1000, user_id=user["id"])]
            documents = {key: REPOSITORY.list_documents(key, user["id"]) for key in sorted({plan["project_key"] for plan in plans})}
            return self._json(200, {"exported_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "user": {"email": user["email"]},
                                    "plans": plans, "documents": documents})
        if path == "/api/calibrations":
            return self._json(200, {"calibrations": REPOSITORY.calibrations(user_id=user["id"])})
        if path == "/api/documents":
            project_key = parse_qs(urlparse(self.path).query).get("project_key", [""])[0]
            return self._json(200, {"documents": REPOSITORY.list_documents(project_key, user["id"])})
        if path.startswith("/api/plans/") and path.endswith("/feedback"):
            try:
                feedback = REPOSITORY.feedback(int(path.split("/")[3]), user["id"])
            except ValueError:
                feedback = None
            return self._json(200, feedback) if feedback is not None else self._json(404, {"error": "계획을 찾을 수 없습니다."})
        if path.startswith("/api/projects/") and path.endswith("/members"):
            members = REPOSITORY.members(path.split("/")[3], user["id"])
            return self._json(200, {"members": members}) if members is not None else self._json(404, {"error": "프로젝트를 찾을 수 없습니다."})
        if path.startswith("/api/plans/") and path.endswith("/scope-reduction"):
            try:
                plan_id = _scope_plan_id(path)
                plan = REPOSITORY.get(plan_id, user["id"])
                if not plan:
                    return self._json(404, {"error": "저장된 계획을 찾을 수 없습니다."})
                report = preview_scope(plan["input"], plan["result"])
                report.update(source_plan_id=plan["id"], source_version=plan["version"],
                              can_edit=REPOSITORY.can_edit(plan["project_key"], user["id"]))
                if not report["can_edit"]:
                    report.update(can_apply=False, message="보기 전용 멤버는 축소안을 적용할 수 없습니다.")
                elif plan["status"] == "completed":
                    report.update(can_apply=False, message="완료된 계획에는 축소안을 적용할 수 없습니다.")
                return self._json(200, report)
            except ValueError as exc:
                return self._json(400, {"error": str(exc)})
        if path.startswith("/api/plans/"):
            try:
                plan = REPOSITORY.get(int(path.rsplit("/", 1)[1]), user["id"])
            except ValueError:
                plan = None
            return self._json(200, plan) if plan else self._json(404, {"error": "저장된 계획을 찾을 수 없습니다."})
        if path.startswith("/api/projects/") and path.endswith("/plans"):
            project_key = path.split("/")[3]
            return self._json(200, {"plans": REPOSITORY.versions(project_key, user["id"])})
        if path.startswith("/api/projects/"):
            try:
                plan = REPOSITORY.get(int(path.rsplit("/", 1)[1]), user["id"])
            except ValueError:
                plan = None
            return self._json(200, plan) if plan else self._json(404, {"error": "저장된 계획을 찾을 수 없습니다."})
        if path == "/":
            self.path = "/index.html"
        return super().do_GET()

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            if length > 1_000_000:
                return self._json(413, {"error": "요청이 너무 큽니다."})
            payload = json.loads(self.rfile.read(length))
            if self.path in ("/api/auth/register", "/api/auth/login"):
                ip = self.client_address[0]
                key = str(payload.get("email", "")).strip().casefold()
                if not IP_AUTH_LIMITER.allow(ip) or not AUTH_LIMITER.allow(key):
                    return self._json(429, {"error": "로그인 시도가 너무 많습니다. 5분 후 다시 시도하세요."})
                token, user = REPOSITORY.register(payload.get("email"), payload.get("password")) if self.path.endswith("register") else REPOSITORY.login(payload.get("email"), payload.get("password"))
                AUTH_LIMITER.reset(key)
                secure = "; Secure" if os.getenv("APP_ENV") == "production" else ""
                cookie = f"gameweaver_session={token}; HttpOnly; SameSite=Lax; Path=/; Max-Age=2592000{secure}"
                return self._json(200, {"user": user}, [cookie, self._csrf_cookie(csrf_token())])
            user = self._require_user()
            if not user:
                return
            if not self._csrf_valid():
                return self._json(403, {"error": "요청 보안 토큰이 올바르지 않습니다."})
            if self.path == "/api/auth/logout":
                cookie = self._cookies().get("gameweaver_session")
                REPOSITORY.logout(cookie.value if cookie else None)
                expired = "gameweaver_session=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0"
                return self._json(200, {"logged_out": True}, [expired, self._csrf_cookie(clear=True)])
            if self.path in ("/api/plan", "/api/refine"):
                _normalize(payload["input"] if self.path == "/api/refine" else payload)  # reject bad input before streaming starts
                if "application/x-ndjson" not in self.headers.get("Accept", ""):
                    return self._json(200, self._make_plan(payload, user, lambda **fields: None))
                send = self._start_stream()
                try:
                    send(result=self._make_plan(payload, user, send))
                except ValueError as exc:
                    send(error=str(exc))
                except Exception as exc:
                    LOGGER.exception(event("unhandled_error", request_id=self._trace_id(), method=self.command, path=self.path, error_type=type(exc).__name__))
                    send(error="계획 생성 중 오류가 발생했습니다.")
                return
            if self.path == "/api/intake":
                agent = PlanningAgent.from_env()
                if not agent:
                    return self._json(503, {"error": "AI 키가 없어 대화 입력을 쓸 수 없어요. 아래 직접 입력을 이용해 주세요."})
                if not INTAKE_LIMITER.allow(user["id"]):
                    return self._json(429, {"error": "대화 요청이 너무 많아요. 잠시 후 다시 시도하거나 직접 입력을 이용해 주세요."})
                try:
                    return self._json(200, intake_turn(payload, agent))
                except AIError as exc:
                    return self._json(502, {"error": str(exc)})
                finally:
                    self._log_ai("intake", user, agent)
            path = urlparse(self.path).path
            if path.startswith("/api/plans/") and path.endswith(("/research", "/draft")):
                plan = REPOSITORY.get(_scope_plan_id(path), user["id"])
                if not plan:
                    return self._json(404, {"error": "저장된 계획을 찾을 수 없습니다."})
                if not REPOSITORY.can_edit(plan["project_key"], user["id"]):
                    return self._json(403, {"error": "보기 전용 멤버는 AI 도움을 쓸 수 없어요."})
                agent = PlanningAgent.from_env()
                if not agent:
                    return self._json(503, {"error": "AI 키가 없어 이 기능을 쓸 수 없어요."})
                if not ASSIST_LIMITER.allow(user["id"]):
                    return self._json(429, {"error": "AI 요청이 너무 많아요. 잠시 후 다시 시도해 주세요."})
                try:
                    if path.endswith("/draft"):
                        kind = payload.get("kind")
                        result = draft(kind, plan, REPOSITORY.feedback(plan["id"], user["id"]) if kind == "retrospective" else None, agent)
                    else:
                        known = {item["source_url"] for item in REPOSITORY.list_documents(plan["project_key"], user["id"])}
                        items = [item for item in research(plan["input"]["project"], agent, unfamiliar(plan["input"]["project"], plan["input"].get("members", []))) if item["url"] not in known]
                        for item in items:
                            REPOSITORY.save_document({"project_key": plan["project_key"], "document_type": "research", "title": item["title"],
                                                      "source_url": item["url"], "content": item["summary"]}, user["id"])
                        result = {"saved": len(items), "items": items}
                except AIError as exc:
                    return self._json(502, {"error": str(exc)})
                finally:
                    self._log_ai(path.rsplit("/", 1)[1], user, agent)
                return self._json(200, result)
            if self.path == "/api/invitations/accept":
                return self._json(200, {"project_key": REPOSITORY.accept_invitation(payload.get("token"), user["id"])})
            if self.path.startswith("/api/projects/") and self.path.endswith("/invitations"):
                project_key = self.path.split("/")[3]
                token = REPOSITORY.invite(project_key, payload.get("email"), payload.get("role", "editor"), user["id"])
                return self._json(200, {"invitation_token": token, "expires_in_days": 7})
            path = urlparse(self.path).path
            if path.startswith("/api/plans/") and path.endswith("/scope-reduction"):
                plan_id = _scope_plan_id(path)
                plan = REPOSITORY.get(plan_id, user["id"])
                if not plan:
                    return self._json(404, {"error": "저장된 계획을 찾을 수 없습니다."})
                if not REPOSITORY.can_edit(plan["project_key"], user["id"]):
                    return self._json(403, {"error": "보기 전용 멤버는 축소안을 적용할 수 없습니다."})
                if plan["status"] == "completed":
                    raise ValueError("완료된 계획에는 축소안을 적용할 수 없습니다.")
                if not isinstance(payload, dict) or payload:
                    raise ValueError("축소안은 저장된 계획을 기준으로 적용합니다. 빈 객체를 보내 주세요.")
                new_input, result = apply_scope(plan["input"], plan["result"])
                result["scope_change"].update(source_plan_id=plan["id"], source_version=plan["version"])
                try:
                    metadata = REPOSITORY.save(new_input, result, parent_plan_id=plan["id"], user_id=user["id"], require_existing=True)
                except PermissionError as exc:
                    return self._json(403, {"error": str(exc)})
                result.update(metadata)
                return self._json(200, {**result, "input": new_input})
            if self.path.startswith("/api/plans/") and self.path.endswith("/confirm"):
                try:
                    plan_id = int(self.path.split("/")[3])
                except ValueError:
                    return self._json(400, {"error": "계획 ID가 올바르지 않습니다."})
                return self._json(200, {"confirmed": True}) if REPOSITORY.confirm(plan_id, user["id"]) else self._json(404, {"error": "계획을 찾을 수 없습니다."})
            if self.path.startswith("/api/plans/") and self.path.endswith("/outcomes"):
                try:
                    plan_id = int(self.path.split("/")[3])
                except ValueError:
                    return self._json(400, {"error": "계획 ID가 올바르지 않습니다."})
                outcomes = payload.get("outcomes")
                if not isinstance(outcomes, list) or not outcomes:
                    return self._json(400, {"error": "작업 결과가 필요합니다."})
                return self._json(200, {"saved": REPOSITORY.save_outcomes(plan_id, outcomes, user["id"])})
            if self.path.startswith("/api/plans/") and self.path.endswith("/retrospective"):
                try:
                    plan_id = int(self.path.split("/")[3])
                except ValueError:
                    return self._json(400, {"error": "계획 ID가 올바르지 않습니다."})
                REPOSITORY.save_retrospective(plan_id, payload, user["id"])
                return self._json(200, {"completed": True})
            if self.path == "/api/documents":
                return self._json(200, {"document_id": REPOSITORY.save_document(payload, user["id"])})
            return self._json(404, {"error": "API를 찾을 수 없습니다."})
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            return self._json(400, {"error": str(exc)})
        except Exception as exc:
            LOGGER.exception(event("unhandled_error", request_id=self._trace_id(), method=self.command, path=urlparse(self.path).path, error_type=type(exc).__name__))
            return self._json(500, {"error": "계획 생성 중 오류가 발생했습니다."})

    def do_DELETE(self):
        path = urlparse(self.path).path
        user = self._require_user()
        if not user:
            return
        if not self._csrf_valid():
            return self._json(403, {"error": "요청 보안 토큰이 올바르지 않습니다."})
        if path.startswith("/api/projects/") and "/" not in path.removeprefix("/api/projects/"):
            deleted = REPOSITORY.delete_project(path.rsplit("/", 1)[1], user["id"])
            return self._json(200, {"deleted_plans": deleted}) if deleted else self._json(404, {"error": "프로젝트를 찾을 수 없습니다."})
        if path.startswith("/api/documents/"):
            try:
                deleted = REPOSITORY.delete_document(int(path.rsplit("/", 1)[1]), user["id"])
            except ValueError:
                deleted = False
            return self._json(200, {"deleted": True}) if deleted else self._json(404, {"error": "문서를 찾을 수 없습니다."})
        return self._json(404, {"error": "API를 찾을 수 없습니다."})


if __name__ == "__main__":
    port = int(os.getenv("GAMEWEAVER_PORT") or os.getenv("PORT") or "8000")  # PORT: injected by Railway and similar hosts
    print(f"GameWeaver: http://localhost:{port}")
    if os.getenv("OPENAI_API_KEY"):
        threading.Thread(target=warm_retrieval, daemon=True).start()
    # Docker sets GAMEWEAVER_HOST=0.0.0.0; local runs stay on loopback only.
    ThreadingHTTPServer((os.getenv("GAMEWEAVER_HOST", "127.0.0.1"), port), Handler).serve_forever()
