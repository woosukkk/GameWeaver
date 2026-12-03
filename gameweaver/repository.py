"""MySQL persistence for project inputs and generated plans."""

import json
import os
from collections import defaultdict
from contextlib import contextmanager
from statistics import median
from uuid import uuid4

from .auth import hash_password, session_token, token_hash, verify_password

TASK_STATUSES = ("todo", "in_progress", "done", "blocked")


class ProjectRepository:
    def __init__(self, config=None, connector=None):
        if connector is None:
            try:
                import mysql.connector as connector
            except ImportError as exc:
                raise RuntimeError("mysql-connector-python을 설치해 주세요.") from exc
        self.connector = connector
        self.config = config or mysql_config()
        # Reuse connections with the real driver: a new one costs ~60ms and each signed-in request needs two.
        # pool_reset_session runs COM_RESET_CONNECTION on return, which also releases GET_LOCK locks after commit.
        pooling = getattr(connector, "pooling", None)
        self.pool = pooling.MySQLConnectionPool(pool_name="gameweaver", pool_size=10, pool_reset_session=True, **self.config) if pooling else None
        with self._db(dictionary=True) as (_, cursor):
            try:
                cursor.execute("SELECT version FROM schema_migrations ORDER BY version DESC LIMIT 1")
                if not cursor.fetchone():
                    raise RuntimeError("데이터베이스 마이그레이션을 먼저 실행하세요: python migrate.py")
            except self.connector.Error as exc:
                raise RuntimeError("데이터베이스 마이그레이션을 먼저 실행하세요: python migrate.py") from exc
            cursor.execute("DELETE FROM sessions WHERE expires_at<=NOW()")

    def register(self, email, password):
        email = str(email or "").strip().casefold()
        if "@" not in email or len(email) > 254:
            raise ValueError("올바른 이메일을 입력하세요.")
        with self._db() as (_, cursor):
            try:
                cursor.execute("INSERT INTO users(email,password_hash) VALUES(%s,%s)", (email, hash_password(password)))
            except self.connector.IntegrityError as exc:
                raise ValueError("이미 가입된 이메일입니다.") from exc
        return self.login(email, password)

    def login(self, email, password):
        with self._db(dictionary=True) as (_, cursor):
            cursor.execute("DELETE FROM sessions WHERE expires_at<=NOW()")
            cursor.execute("SELECT id,email,password_hash FROM users WHERE email=%s", (str(email or "").strip().casefold(),))
            user = cursor.fetchone()
            if not user or not verify_password(password, user["password_hash"]):
                raise ValueError("이메일 또는 비밀번호가 올바르지 않습니다.")
            token = session_token()
            cursor.execute("INSERT INTO sessions(token_hash,user_id,expires_at) VALUES(%s,%s,DATE_ADD(NOW(),INTERVAL 30 DAY))", (token_hash(token), user["id"]))
        return token, {"id": user["id"], "email": user["email"]}

    def session_user(self, token):
        if not token:
            return None
        with self._db(dictionary=True) as (_, cursor):
            cursor.execute("SELECT u.id,u.email FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=%s AND s.expires_at>NOW()", (token_hash(token),))
            return cursor.fetchone()

    def logout(self, token):
        if token:
            with self._db() as (_, cursor):
                cursor.execute("DELETE FROM sessions WHERE token_hash=%s", (token_hash(token),))

    def save(self, input_data, result, parent_plan_id=None, user_id=None, require_existing=False):
        for attempt in range(3):
            try:
                return self._save(input_data, result, parent_plan_id, user_id, require_existing)
            except Exception as exc:
                # Two new projects saved at once can deadlock on the membership gap lock; MySQL's advice is to retry.
                if getattr(exc, "errno", None) != 1213 or attempt == 2:
                    raise

    def _save(self, input_data, result, parent_plan_id, user_id, require_existing):
        project_key = input_data["project"].get("id") or str(uuid4())
        input_data["project"]["id"] = project_key
        with self._db(dictionary=True) as (_, cursor):
            cursor.execute("SELECT role FROM project_members WHERE project_key=%s AND user_id=%s FOR UPDATE", (project_key, user_id))
            membership = cursor.fetchone()
            if require_existing and (not membership or membership["role"] not in ("owner", "editor")):
                raise PermissionError("계획을 변경할 편집 권한이 없습니다.")
            if membership and membership["role"] == "viewer":
                raise ValueError("보기 전용 멤버는 계획을 변경할 수 없습니다.")
            if not membership:
                cursor.execute("INSERT INTO project_members(project_key,user_id,role) VALUES(%s,%s,'owner')", (project_key, user_id))
            lock_name = "gw:" + token_hash(str(project_key))[:48]
            cursor.execute("SELECT GET_LOCK(%s,5) AS acquired", (lock_name,))
            if cursor.fetchone()["acquired"] != 1:
                raise RuntimeError("프로젝트 버전 잠금을 얻지 못했습니다. 다시 시도하세요.")
            cursor.execute("SELECT COALESCE(MAX(version),0)+1 AS version FROM plans WHERE project_key=%s", (project_key,))
            version = cursor.fetchone()["version"]
            cursor.execute(
                "INSERT INTO plans(owner_user_id,project_key,project_name,version,parent_plan_id,input_json,result_json,revision_request) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
                (user_id, project_key, input_data["project"]["name"], version, parent_plan_id, _dump(input_data), _dump(result), result.get("revision_request", ""))
            )
            plan_id = cursor.lastrowid
            return {"plan_id": plan_id, "project_key": project_key, "version": version, "status": "draft"}

    def get(self, plan_id, user_id=None):
        with self._db(dictionary=True) as (_, cursor):
            cursor.execute("SELECT p.* FROM plans p JOIN project_members pm ON pm.project_key=p.project_key WHERE p.id=%s AND pm.user_id=%s", (plan_id, user_id))
            row = cursor.fetchone()
        return _row(row) if row else None

    def list(self, limit=20, user_id=None):
        with self._db(dictionary=True) as (_, cursor):
            cursor.execute("SELECT p.id,p.project_key,p.project_name,p.version,p.parent_plan_id,p.status,p.revision_request,p.created_at,pm.role FROM plans p JOIN project_members pm ON pm.project_key=p.project_key AND pm.user_id=%s ORDER BY p.id DESC LIMIT %s", (user_id, limit))
            rows = cursor.fetchall()
        return [_serialize_dates(row) for row in rows]

    def versions(self, project_key, user_id=None):
        with self._db(dictionary=True) as (_, cursor):
            cursor.execute("SELECT p.id,p.project_key,p.project_name,p.version,p.parent_plan_id,p.status,p.revision_request,p.created_at,pm.role FROM plans p JOIN project_members pm ON pm.project_key=p.project_key WHERE p.project_key=%s AND pm.user_id=%s ORDER BY p.version", (project_key, user_id))
            rows = cursor.fetchall()
        return [_serialize_dates(row) for row in rows]

    def confirm(self, plan_id, user_id=None):
        with self._db(dictionary=True) as (_, cursor):
            cursor.execute("SELECT p.status,p.result_json FROM plans p JOIN project_members pm ON pm.project_key=p.project_key WHERE p.id=%s AND pm.user_id=%s AND pm.role IN ('owner','editor') FOR UPDATE", (plan_id, user_id))
            plan = cursor.fetchone()
            if not plan:
                return False
            if not json.loads(plan["result_json"]).get("validation", {}).get("valid"):
                raise ValueError("검증을 통과한 계획만 확정할 수 있습니다.")
            if plan["status"] == "completed":
                raise ValueError("완료된 계획은 다시 확정할 수 없습니다.")
            if plan["status"] == "confirmed":
                return True
            cursor.execute("UPDATE plans SET status='confirmed' WHERE id=%s", (plan_id,))
            return cursor.rowcount > 0

    def delete_project(self, project_key, user_id=None):
        with self._db() as (_, cursor):
            cursor.execute("SELECT COUNT(*) FROM project_members WHERE project_key=%s AND user_id=%s AND role='owner'", (project_key, user_id))
            if cursor.fetchone()[0] == 0:
                return 0
            cursor.execute("DELETE o FROM task_outcomes o JOIN plans p ON p.id=o.plan_id WHERE p.project_key=%s", (project_key,))
            cursor.execute("DELETE FROM project_retrospectives WHERE project_key=%s", (project_key,))
            cursor.execute("DELETE FROM knowledge_documents WHERE project_key=%s", (project_key,))
            cursor.execute("DELETE FROM plans WHERE project_key=%s", (project_key,))
            deleted = cursor.rowcount
            cursor.execute("DELETE FROM project_invitations WHERE project_key=%s", (project_key,))
            cursor.execute("DELETE FROM project_members WHERE project_key=%s", (project_key,))
            return deleted

    def save_outcomes(self, plan_id, outcomes, user_id=None):
        plan = self.get(plan_id, user_id)
        if not plan:
            raise ValueError("계획을 찾을 수 없습니다.")
        if plan["status"] not in ("confirmed", "completed"):
            raise ValueError("확정된 계획에만 실측 데이터를 저장할 수 있습니다.")
        if not self.can_edit(plan["project_key"], user_id):
            raise ValueError("보기 전용 멤버는 실측 데이터를 변경할 수 없습니다.")
        tasks = {task["id"]: task for task in plan["result"]["tasks"]}
        project = plan["input"]["project"]
        with self._db() as (_, cursor):
            for outcome in outcomes:
                task = tasks.get(outcome.get("task_id"))
                if not task:
                    raise ValueError("계획에 없는 작업 결과가 포함되어 있습니다.")
                actual = outcome.get("actual_hours")
                rework = outcome.get("rework_hours", 0)
                issues = outcome.get("playtest_issues", 0)
                if not isinstance(actual, (int, float)) or actual < 0 or not isinstance(rework, (int, float)) or rework < 0 or not isinstance(issues, int) or issues < 0:
                    raise ValueError("실제 시간, 재작업 시간, 플레이테스트 이슈는 0 이상이어야 합니다.")
                # Older clients send only `completed`; calibration keeps reading the completed flag.
                status = outcome.get("status", "done" if outcome.get("completed", True) else "in_progress")
                if status not in TASK_STATUSES:
                    raise ValueError("작업 상태는 시작 전, 진행 중, 완료, 차단 중 하나여야 합니다.")
                cursor.execute("""INSERT INTO task_outcomes
                    (plan_id,task_id,task_name,genre,engine,estimated_hours,actual_hours,status,completed,rework_hours,blockers,playtest_issues)
                    VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON DUPLICATE KEY UPDATE actual_hours=VALUES(actual_hours),status=VALUES(status),completed=VALUES(completed),rework_hours=VALUES(rework_hours),blockers=VALUES(blockers),playtest_issues=VALUES(playtest_issues)""",
                    (plan_id, task["id"], task["name"], project["genre"], project["engine"], task["estimated_hours"], actual, status, status == "done", rework, _dump(outcome.get("blockers", [])), issues))
        return len(outcomes)

    def calibrations(self, min_samples=3, user_id=None):
        with self._db(dictionary=True) as (_, cursor):
            cursor.execute("""SELECT o.genre,o.engine,o.task_name,o.estimated_hours,o.actual_hours
                FROM task_outcomes o JOIN plans p ON p.id=o.plan_id JOIN project_members pm ON pm.project_key=p.project_key
                WHERE o.completed=TRUE AND o.actual_hours>0 AND o.estimated_hours>0 AND p.status IN ('confirmed','completed') AND pm.user_id=%s""", (user_id,))
            rows = cursor.fetchall()
        groups = defaultdict(list)
        for row in rows:
            groups[(row["genre"], row["engine"], row["task_name"])].append(float(row["actual_hours"]) / float(row["estimated_hours"]))
        return [{"genre": key[0], "engine": key[1], "task_name": key[2], "sample_count": len(values), "effort_factor": round(median(values), 2)} for key, values in groups.items() if len(values) >= min_samples]

    def save_retrospective(self, plan_id, data, user_id=None):
        plan = self.get(plan_id, user_id)
        if not plan or plan["status"] not in ("confirmed", "completed"):
            raise ValueError("확정된 계획만 완료할 수 있습니다.")
        if not self.can_edit(plan["project_key"], user_id):
            raise ValueError("보기 전용 멤버는 회고를 변경할 수 없습니다.")
        satisfaction = data.get("satisfaction")
        if not isinstance(satisfaction, int) or not 1 <= satisfaction <= 5:
            raise ValueError("만족도는 1~5 사이의 정수여야 합니다.")
        project = plan["input"]["project"]
        values = [str(data.get(name, "")).strip() for name in ("summary", "went_well", "problems", "recommendations")]
        if not values[0]:
            raise ValueError("회고 요약이 필요합니다.")
        with self._db() as (_, cursor):
            cursor.execute("""INSERT INTO project_retrospectives
                (plan_id,project_key,project_name,genre,engine,satisfaction,core_loop_achieved,summary,went_well,problems,recommendations)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON DUPLICATE KEY UPDATE satisfaction=VALUES(satisfaction),core_loop_achieved=VALUES(core_loop_achieved),summary=VALUES(summary),went_well=VALUES(went_well),problems=VALUES(problems),recommendations=VALUES(recommendations)""",
                (plan_id, plan["project_key"], plan["project_name"], project["genre"], project["engine"], satisfaction, bool(data.get("core_loop_achieved")), *values))
            cursor.execute("UPDATE plans SET status='completed' WHERE id=%s", (plan_id,))

    def similar_cases(self, project, limit=3, user_id=None):
        terms = " ".join([project.get("name", ""), project.get("genre", ""), project.get("engine", ""), *project.get("mandatory_features", [])]).strip()
        with self._db(dictionary=True) as (_, cursor):
            cursor.execute("""SELECT r.plan_id,r.project_name,r.genre,r.engine,r.satisfaction,r.core_loop_achieved,r.summary,r.went_well,r.problems,r.recommendations,
                MATCH(summary,went_well,problems,recommendations) AGAINST (%s IN NATURAL LANGUAGE MODE) AS text_score
                FROM project_retrospectives r JOIN plans p ON p.id=r.plan_id
                JOIN project_members pm ON pm.project_key=p.project_key
                WHERE pm.user_id=%s AND (r.genre=%s OR r.engine=%s OR MATCH(summary,went_well,problems,recommendations) AGAINST (%s IN NATURAL LANGUAGE MODE))
                ORDER BY (r.genre=%s)+(r.engine=%s) DESC,text_score DESC,r.updated_at DESC LIMIT %s""",
                (terms, user_id, project.get("genre"), project.get("engine"), terms, project.get("genre"), project.get("engine"), limit))
            rows = cursor.fetchall()
        return [_serialize_dates(row) for row in rows]

    def save_document(self, data, user_id=None):
        project_key = str(data.get("project_key", "")).strip()
        kind = str(data.get("document_type", "")).strip()
        title = str(data.get("title", "")).strip()
        content = str(data.get("content", "")).strip()
        source_url = str(data.get("source_url", "")).strip()
        if not self.can_edit(project_key, user_id):
            raise ValueError("문서를 추가할 수 있는 프로젝트가 아닙니다.")
        if kind not in ("gdd", "playtest", "research") or not title or not content:
            raise ValueError("문서 유형, 제목과 내용이 필요합니다.")
        if len(title) > 255 or len(content) > 100_000 or len(source_url) > 1000:
            raise ValueError("문서 크기가 허용 범위를 초과했습니다.")
        with self._db() as (_, cursor):
            cursor.execute("INSERT INTO knowledge_documents(project_key,document_type,title,source_url,content,created_by) VALUES(%s,%s,%s,%s,%s,%s)", (project_key, kind, title, source_url, content, user_id))
            return cursor.lastrowid

    def search_documents(self, project, limit=4, user_id=None):
        terms = " ".join([project.get("name", ""), project.get("genre", ""), project.get("engine", ""), project.get("description", ""), *project.get("mandatory_features", [])]).strip()
        project_key = project.get("id", "")
        with self._db(dictionary=True) as (_, cursor):
            cursor.execute("""SELECT d.id,d.project_key,d.document_type,d.title,d.source_url,LEFT(d.content,800) AS excerpt,
                MATCH(d.title,d.content) AGAINST (%s IN NATURAL LANGUAGE MODE) AS text_score
                FROM knowledge_documents d JOIN project_members pm ON pm.project_key=d.project_key
                WHERE pm.user_id=%s AND (d.project_key=%s OR MATCH(d.title,d.content) AGAINST (%s IN NATURAL LANGUAGE MODE))
                ORDER BY (d.project_key=%s) DESC,text_score DESC,d.created_at DESC LIMIT %s""",
                (terms, user_id, project_key, terms, project_key, limit))
            rows = cursor.fetchall()
        return [{**row, "source_id": f"document-{row['id']}", "citation": row["source_url"] or f"gameweaver://documents/{row['id']}"} for row in rows]

    def list_documents(self, project_key, user_id=None):
        with self._db(dictionary=True) as (_, cursor):
            cursor.execute("""SELECT d.id,d.document_type,d.title,d.source_url,d.created_at
                FROM knowledge_documents d JOIN project_members pm ON pm.project_key=d.project_key
                WHERE d.project_key=%s AND pm.user_id=%s ORDER BY d.id DESC""", (project_key, user_id))
            rows = cursor.fetchall()
        return [_serialize_dates(row) for row in rows]

    def delete_document(self, document_id, user_id=None):
        with self._db() as (_, cursor):
            cursor.execute("""DELETE d FROM knowledge_documents d JOIN project_members pm ON pm.project_key=d.project_key
                WHERE d.id=%s AND pm.user_id=%s AND pm.role IN ('owner','editor')""", (document_id, user_id))
            return cursor.rowcount > 0

    def feedback(self, plan_id, user_id=None):
        if not self.get(plan_id, user_id):
            return None
        with self._db(dictionary=True) as (_, cursor):
            cursor.execute("SELECT task_id,actual_hours,status,completed,rework_hours,blockers,playtest_issues FROM task_outcomes WHERE plan_id=%s ORDER BY id", (plan_id,))
            outcomes = cursor.fetchall()
            cursor.execute("SELECT satisfaction,core_loop_achieved,summary,went_well,problems,recommendations FROM project_retrospectives WHERE plan_id=%s", (plan_id,))
            retrospective = cursor.fetchone()
        for outcome in outcomes:
            outcome["actual_hours"] = float(outcome["actual_hours"])
            outcome["rework_hours"] = float(outcome["rework_hours"])
            outcome["blockers"] = json.loads(outcome["blockers"]) if isinstance(outcome["blockers"], str) else outcome["blockers"]
        return {"outcomes": outcomes, "retrospective": retrospective}

    def can_edit(self, project_key, user_id):
        with self._db() as (_, cursor):
            cursor.execute("SELECT COUNT(*) FROM project_members WHERE project_key=%s AND user_id=%s AND role IN ('owner','editor')", (project_key, user_id))
            return cursor.fetchone()[0] > 0

    def members(self, project_key, user_id):
        if not self.get_by_project(project_key, user_id):
            return None
        with self._db(dictionary=True) as (_, cursor):
            cursor.execute("SELECT u.email,pm.role FROM project_members pm JOIN users u ON u.id=pm.user_id WHERE pm.project_key=%s ORDER BY pm.created_at", (project_key,))
            return cursor.fetchall()

    def get_by_project(self, project_key, user_id):
        with self._db(dictionary=True) as (_, cursor):
            cursor.execute("SELECT p.id FROM plans p JOIN project_members pm ON pm.project_key=p.project_key WHERE p.project_key=%s AND pm.user_id=%s LIMIT 1", (project_key, user_id))
            return cursor.fetchone()

    def invite(self, project_key, email, role, user_id):
        if role not in ("editor", "viewer"):
            raise ValueError("초대 역할은 editor 또는 viewer여야 합니다.")
        email = str(email or "").strip().casefold()
        if "@" not in email or len(email) > 254:
            raise ValueError("올바른 이메일을 입력하세요.")
        with self._db() as (_, cursor):
            cursor.execute("SELECT COUNT(*) FROM project_members WHERE project_key=%s AND user_id=%s AND role='owner'", (project_key, user_id))
            if cursor.fetchone()[0] == 0:
                raise ValueError("프로젝트 소유자만 초대할 수 있습니다.")
            cursor.execute("SELECT COUNT(*) FROM project_members WHERE project_key=%s", (project_key,))
            if cursor.fetchone()[0] >= 6:
                raise ValueError("프로젝트 멤버는 최대 6명입니다.")
            token = session_token()
            cursor.execute("INSERT INTO project_invitations(token_hash,project_key,email,role,invited_by,expires_at) VALUES(%s,%s,%s,%s,%s,DATE_ADD(NOW(),INTERVAL 7 DAY))", (token_hash(token), project_key, email, role, user_id))
            return token

    def accept_invitation(self, token, user_id):
        with self._db(dictionary=True) as (_, cursor):
            cursor.execute("SELECT i.project_key,i.role,u.email FROM project_invitations i JOIN users u ON u.id=%s WHERE i.token_hash=%s AND i.email=u.email AND i.expires_at>NOW() FOR UPDATE", (user_id, token_hash(str(token or ""))))
            invitation = cursor.fetchone()
            if not invitation:
                raise ValueError("유효한 초대를 찾을 수 없습니다.")
            # This cursor returns dict rows, so the count must be read by name (tuple indexing raised KeyError on real MySQL).
            cursor.execute("SELECT COUNT(*) AS member_count FROM project_members WHERE project_key=%s", (invitation["project_key"],))
            if cursor.fetchone()["member_count"] >= 6:
                raise ValueError("프로젝트 멤버는 최대 6명입니다.")
            cursor.execute("INSERT INTO project_members(project_key,user_id,role) VALUES(%s,%s,%s) ON DUPLICATE KEY UPDATE role=VALUES(role)", (invitation["project_key"], user_id, invitation["role"]))
            cursor.execute("DELETE FROM project_invitations WHERE token_hash=%s", (token_hash(token),))
            return invitation["project_key"]

    @contextmanager
    def _db(self, dictionary=False):
        pool = getattr(self, "pool", None)
        if pool is None:
            connection = self.connector.connect(**self.config)
        else:
            try:
                connection = pool.get_connection()
            except self.connector.errors.PoolError:  # all pooled connections busy: open a plain one instead of failing
                connection = self.connector.connect(**self.config)
        cursor = connection.cursor(dictionary=dictionary)
        try:
            yield connection, cursor
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            try:
                cursor.close()
            finally:
                # Physical close releases named locks only after commit or rollback.
                connection.close()


def mysql_config():
    required = {"user": os.getenv("MYSQL_USER"), "password": os.getenv("MYSQL_PASSWORD"), "database": os.getenv("MYSQL_DATABASE")}
    missing = [f"MYSQL_{key.upper()}" for key, value in required.items() if not value]
    if missing:
        raise RuntimeError(f"MySQL 설정이 필요합니다: {', '.join(missing)}")
    return {"host": os.getenv("MYSQL_HOST", "127.0.0.1"), "port": int(os.getenv("MYSQL_PORT", "3306")), "charset": "utf8mb4", **required}


def _dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _row(row):
    result = _serialize_dates(dict(row))
    result["input"] = json.loads(result.pop("input_json"))
    result["result"] = json.loads(result.pop("result_json"))
    return result


def _serialize_dates(row):
    result = dict(row)
    if hasattr(result.get("created_at"), "isoformat"):
        result["created_at"] = result["created_at"].isoformat()
    return result
