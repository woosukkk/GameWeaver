import unittest
import json
from datetime import datetime
from unittest.mock import Mock, patch

from gameweaver.repository import ProjectRepository, mysql_config


class FakeCursor:
    lastrowid = 7
    rowcount = 1

    def __init__(self, connector, dictionary=False):
        self.connector = connector
        self.dictionary = dictionary  # like mysql.connector: dict rows, so tuple indexing fails as it does in production

    def execute(self, query, params=None):
        self.query = query
        self.connector.queries.append((query, params))
        if "INSERT INTO plans(" in query:
            self.connector.detail.update({"project_key": params[1], "project_name": params[2], "version": params[3], "parent_plan_id": params[4], "input_json": params[5], "result_json": params[6], "revision_request": params[7]})

    def fetchone(self):
        if "information_schema.columns" in self.query:
            return {"count": 0}
        if "MAX(version)" in self.query:
            return {"version": 1}
        if "GET_LOCK" in self.query:
            return {"acquired": 1}
        if "SELECT role FROM project_members" in self.query:
            return self.connector.membership
        if "SELECT COUNT(*)" in self.query and "FROM project_members" in self.query:
            return {"member_count": 1} if self.dictionary else (1,)
        if "FROM project_invitations" in self.query:
            return {"project_key": "project-1", "role": "editor", "email": "member@example.com"}
        if "FROM project_retrospectives" in self.query:
            return self.connector.retrospective
        return self.connector.detail

    def fetchall(self):
        if "JOIN users u ON u.id=pm.user_id" in self.query:
            return [{"email": "owner@example.com", "role": "owner"}]
        if "FROM project_retrospectives" in self.query:
            return [{"plan_id": 7, "project_name": "이전 게임", "genre": "Roguelike", "engine": "Unity", "satisfaction": 4, "core_loop_achieved": 1, "summary": "전투 범위를 줄여 완성", "went_well": "", "problems": "", "recommendations": "", "text_score": 1.0}]
        if "FROM task_outcomes" in self.query:
            if "WHERE plan_id" in self.query:
                return [{"task_id": "task_01", "actual_hours": 15, "completed": 1, "rework_hours": 2, "blockers": '["asset"]', "playtest_issues": 1}]
            return [
                {"genre": "Roguelike", "engine": "Unity", "task_name": "Combat", "estimated_hours": 10, "actual_hours": 15},
                {"genre": "Roguelike", "engine": "Unity", "task_name": "Combat", "estimated_hours": 10, "actual_hours": 20},
                {"genre": "Roguelike", "engine": "Unity", "task_name": "Combat", "estimated_hours": 10, "actual_hours": 10},
            ]
        if "FROM knowledge_documents" in self.query:
            return [{"id": 9, "document_type": "gdd", "title": "전투 기획", "source_url": "", "excerpt": "보스 전투", "text_score": 1.0}]
        return [{"id": 7, "project_name": "테스트", "revision_request": "균등하게", "created_at": datetime(2026, 1, 1)}]

    def close(self):
        pass


class FakeConnection:
    def __init__(self, connector):
        self.connector = connector

    def cursor(self, dictionary=False):
        return FakeCursor(self.connector, dictionary)

    def commit(self):
        self.connector.commits += 1

    def rollback(self):
        self.connector.rollbacks += 1

    def close(self):
        pass


class FakeConnector:
    def __init__(self):
        self.queries, self.commits, self.rollbacks = [], 0, 0
        self.membership = {"role": "owner"}
        self.detail = {"id": 7, "project_key": "project-1", "project_name": "테스트", "version": 1, "status": "draft", "input_json": '{"project":{"name":"테스트"}}', "result_json": '{"tasks":[],"validation":{"valid":true}}', "revision_request": "", "created_at": datetime(2026, 1, 1)}
        self.retrospective = {"satisfaction": 4, "core_loop_achieved": 1, "summary": "완료", "went_well": "", "problems": "", "recommendations": ""}

    def connect(self, **config):
        self.config = config
        return FakeConnection(self)


class PoolTests(unittest.TestCase):
    def test_pooled_connection_is_used_and_a_busy_pool_falls_back_to_a_plain_connection(self):
        class PoolError(Exception):
            pass
        connector = FakeConnector()
        connector.errors = Mock(PoolError=PoolError)
        connector.pooling = Mock(MySQLConnectionPool=Mock(return_value=Mock(get_connection=Mock(side_effect=lambda: FakeConnection(connector)))))
        repository = ProjectRepository({"database": "gameweaver"}, connector)
        self.assertTrue(connector.pooling.MySQLConnectionPool.call_args.kwargs["pool_reset_session"], "session reset releases GET_LOCK locks")
        self.assertFalse(hasattr(connector, "config"), "startup used the pool, not a plain connect")
        repository.pool.get_connection.side_effect = PoolError()
        with repository._db() as (connection, _):
            self.assertIsInstance(connection, FakeConnection)
        self.assertEqual({"database": "gameweaver"}, connector.config, "busy pool → plain connect with the same config")


class DeadlockRetryTests(unittest.TestCase):
    def test_save_retries_a_deadlock_but_not_other_errors(self):
        class DatabaseError(Exception):
            def __init__(self, errno):
                self.errno = errno
        repository = ProjectRepository.__new__(ProjectRepository)
        with patch.object(ProjectRepository, "_save", side_effect=[DatabaseError(1213), {"plan_id": 1}]) as inner:
            self.assertEqual({"plan_id": 1}, repository.save({"project": {}}, {}))
        self.assertEqual(2, inner.call_count)
        with patch.object(ProjectRepository, "_save", side_effect=DatabaseError(1062)) as inner, self.assertRaises(DatabaseError):
            repository.save({"project": {}}, {})
        self.assertEqual(1, inner.call_count)
        with patch.object(ProjectRepository, "_save", side_effect=DatabaseError(1213)) as inner, self.assertRaises(DatabaseError):
            repository.save({"project": {}}, {})
        self.assertEqual(3, inner.call_count, "gives up after three attempts")


class RepositoryLockingTests(unittest.TestCase):
    def setUp(self):
        self.repository = ProjectRepository.__new__(ProjectRepository)
        self.repository.config = {"database": "gameweaver"}
        self.repository.connector = Mock()
        self.connection = self.repository.connector.connect.return_value
        self.cursor = self.connection.cursor.return_value
        self.cursor.lastrowid = 7
        self.events = []
        self.connection.commit.side_effect = lambda: self.events.append("commit")
        self.connection.rollback.side_effect = lambda: self.events.append("rollback")
        self.cursor.close.side_effect = lambda: self.events.append("cursor_close")
        self.connection.close.side_effect = lambda: self.events.append("connection_close")
        self.cursor.execute.side_effect = self.record_query
        self.cursor.fetchone.side_effect = self.fetchone

    def record_query(self, query, params=None):
        if "GET_LOCK" in query:
            self.events.append("get_lock")
        elif "INSERT INTO plans(" in query:
            self.events.append("insert")

    def fetchone(self):
        query = self.cursor.execute.call_args.args[0]
        if "SELECT role FROM project_members" in query:
            return {"role": "owner"}
        if "GET_LOCK" in query:
            return {"acquired": 1}
        if "MAX(version)" in query:
            return {"version": 1}
        raise AssertionError(query)

    def save(self, project_key="project-1", user_id=1):
        return self.repository.save({"project": {"name": "테스트", "id": project_key}}, {"tasks": []}, user_id=user_id)

    def test_version_lock_is_shared_by_project_members_and_separate_between_projects(self):
        for project, user in (("project-1", 1), ("project-1", 2), ("project-2", 1)):
            self.save(project, user)
        calls = self.cursor.execute.call_args_list
        names = [call.args[1][0] for call in calls if "GET_LOCK" in call.args[0]]
        self.assertEqual(names[0], names[1])
        self.assertNotEqual(names[0], names[2])
        self.assertFalse(any("RELEASE_LOCK" in call.args[0] for call in calls))

    def test_named_lock_is_held_until_commit_and_physical_close(self):
        self.save()
        self.assertEqual(["get_lock", "insert", "commit", "cursor_close", "connection_close"], self.events)

    def test_failed_insert_rolls_back_before_closing(self):
        execute = self.cursor.execute.side_effect
        def fail_insert(query, params=None):
            execute(query, params)
            if "INSERT INTO plans(" in query:
                raise RuntimeError("insert failed")
        self.cursor.execute.side_effect = fail_insert
        with self.assertRaises(RuntimeError):
            self.save()
        self.assertEqual(["get_lock", "insert", "rollback", "cursor_close", "connection_close"], self.events)
        self.assertFalse(any("RELEASE_LOCK" in call.args[0] for call in self.cursor.execute.call_args_list))

    def test_cursor_close_failure_still_closes_connection_after_transaction(self):
        for failed_transaction in (False, True):
            with self.subTest(failed_transaction=failed_transaction):
                self.events.clear()
                def fail_close():
                    self.events.append("cursor_close")
                    raise OSError("cursor close failed")
                self.cursor.close.side_effect = fail_close
                with self.assertRaises(OSError):
                    with self.repository._db():
                        if failed_transaction:
                            raise RuntimeError("transaction failed")
                self.assertEqual(["rollback" if failed_transaction else "commit", "cursor_close", "connection_close"], self.events)


class RepositoryTests(unittest.TestCase):
    def test_existing_membership_is_locked_and_required_for_scope_save(self):
        for membership in (None, {"role": "viewer"}, {"role": "unknown"}):
            with self.subTest(membership=membership):
                connector = FakeConnector()
                connector.membership = membership
                repository = ProjectRepository({"database": "gameweaver"}, connector)
                with self.assertRaises(PermissionError):
                    repository.save({"project": {"name": "테스트", "id": "project-1"}}, {"tasks": []}, user_id=1, require_existing=True)
                self.assertTrue(any("SELECT role FROM project_members" in query and "FOR UPDATE" in query for query, _ in connector.queries))
                self.assertFalse(any("INSERT INTO project_members" in query or "INSERT INTO plans(" in query for query, _ in connector.queries))
                self.assertEqual(1, connector.rollbacks)

    def test_existing_owner_and_editor_can_save_without_new_membership(self):
        for role in ("owner", "editor"):
            with self.subTest(role=role):
                connector = FakeConnector()
                connector.membership = {"role": role}
                repository = ProjectRepository({"database": "gameweaver"}, connector)
                result = repository.save({"project": {"name": "테스트", "id": "project-1"}}, {"tasks": []}, parent_plan_id=6, user_id=1, require_existing=True)
                self.assertEqual(7, result["plan_id"])
                self.assertFalse(any("INSERT INTO project_members" in query for query, _ in connector.queries))
                insert = next(params for query, params in connector.queries if "INSERT INTO plans(" in query)
                self.assertEqual((6, 1), (insert[4], insert[0]))

    def test_default_save_still_creates_project_membership(self):
        connector = FakeConnector()
        connector.membership = None
        repository = ProjectRepository({"database": "gameweaver"}, connector)
        repository.save({"project": {"name": "새 프로젝트"}}, {"tasks": []}, user_id=1)
        self.assertTrue(any("INSERT INTO project_members" in query for query, _ in connector.queries))

    def test_plan_round_trip_queries(self):
        connector = FakeConnector()
        repository = ProjectRepository({"database": "gameweaver"}, connector)
        metadata = repository.save({"project": {"name": "테스트", "id": "project-1"}}, {"tasks": [], "revision_request": "균등하게"})
        saved = repository.get(metadata["plan_id"])
        listed = repository.list()
        self.assertEqual(7, metadata["plan_id"])
        self.assertEqual(1, metadata["version"])
        self.assertEqual("테스트", saved["input"]["project"]["name"])
        self.assertEqual("2026-01-01T00:00:00", listed[0]["created_at"])
        self.assertTrue(any("INSERT INTO plans" in query for query, _ in connector.queries))
        self.assertEqual(4, connector.commits)
        self.assertTrue(any("JOIN project_members" in query for query, _ in connector.queries))

    def test_confirm_versions_and_delete(self):
        connector = FakeConnector()
        repository = ProjectRepository({"database": "gameweaver"}, connector)
        self.assertTrue(repository.confirm(7))
        self.assertEqual(1, repository.delete_project("project-1"))
        self.assertEqual("테스트", repository.versions("project-1")[0]["project_name"])

    def test_task_completion_fields_survive_json_save_and_reload(self):
        connector = FakeConnector()
        repository = ProjectRepository({"database": "gameweaver"}, connector)
        task = {"id": "task_01", "name": "Character Import", "deliverables": ["캐릭터 Prefab", "상태별 애니메이션 목록"], "acceptance_criteria": ["시험 장면에서 크기와 상태 전환을 확인합니다."], "evidence_source_ids": ["unity-input"]}
        result = {"tasks": [task], "validation": {"valid": True}, "revision_request": ""}
        metadata = repository.save({"project": {"name": "테스트", "id": "project-1"}}, result, user_id=1)
        loaded = repository.get(metadata["plan_id"], user_id=1)
        self.assertEqual(task, loaded["result"]["tasks"][0])
        insert = next(params for query, params in connector.queries if "INSERT INTO plans(" in query)
        self.assertEqual(task, json.loads(insert[6])["tasks"][0])

    def test_legacy_task_json_without_completion_fields_remains_readable(self):
        connector = FakeConnector()
        task = {"id": "task_01", "name": "Legacy Combat", "estimated_hours": 10}
        connector.detail["result_json"] = json.dumps({"tasks": [task], "validation": {"valid": True}})
        repository = ProjectRepository({"database": "gameweaver"}, connector)
        self.assertEqual(task, repository.get(7, user_id=1)["result"]["tasks"][0])

    def test_outcomes_produce_median_calibration(self):
        connector = FakeConnector()
        connector.detail["status"] = "confirmed"
        connector.detail["input_json"] = '{"project":{"name":"테스트","genre":"Roguelike","engine":"Unity"}}'
        connector.detail["result_json"] = '{"tasks":[{"id":"task_01","name":"Combat","estimated_hours":10}]}'
        repository = ProjectRepository({"database": "gameweaver"}, connector)
        saved = repository.save_outcomes(7, [{"task_id": "task_01", "actual_hours": 15, "rework_hours": 2, "playtest_issues": 1}])
        calibration = repository.calibrations()[0]
        self.assertEqual(1, saved)
        self.assertEqual(1.5, calibration["effort_factor"])
        self.assertEqual(3, calibration["sample_count"])

    def test_progress_status_is_stored_and_only_done_counts_as_completed(self):
        connector = FakeConnector()
        connector.detail["status"] = "confirmed"
        connector.detail["input_json"] = '{"project":{"name":"테스트","genre":"Roguelike","engine":"Unity"}}'
        connector.detail["result_json"] = '{"tasks":[{"id":"task_01","name":"Combat","estimated_hours":10},{"id":"task_02","name":"HUD","estimated_hours":6}]}'
        repository = ProjectRepository({"database": "gameweaver"}, connector)
        repository.save_outcomes(7, [{"task_id": "task_01", "actual_hours": 4, "status": "blocked", "blockers": ["asset"]},
                                     {"task_id": "task_02", "actual_hours": 5, "status": "done"}])
        rows = [params for query, params in connector.queries if "INSERT INTO task_outcomes" in query]
        self.assertEqual([("blocked", False), ("done", True)], [(row[7], row[8]) for row in rows])
        with self.assertRaisesRegex(ValueError, "작업 상태"):
            repository.save_outcomes(7, [{"task_id": "task_01", "actual_hours": 1, "status": "paused"}])

    def test_invalid_plan_cannot_be_confirmed(self):
        connector = FakeConnector()
        connector.detail["result_json"] = '{"validation":{"valid":false}}'
        repository = ProjectRepository({"database": "gameweaver"}, connector)
        with self.assertRaisesRegex(ValueError, "검증을 통과"):
            repository.confirm(7)

    def test_feedback_round_trip_is_returned(self):
        connector = FakeConnector()
        repository = ProjectRepository({"database": "gameweaver"}, connector)
        feedback = repository.feedback(7)
        self.assertEqual(15.0, feedback["outcomes"][0]["actual_hours"])
        self.assertEqual(["asset"], feedback["outcomes"][0]["blockers"])
        self.assertEqual("완료", feedback["retrospective"]["summary"])

    def test_owner_can_invite_and_member_can_accept(self):
        connector = FakeConnector()
        repository = ProjectRepository({"database": "gameweaver"}, connector)
        token = repository.invite("project-1", "member@example.com", "editor", 1)
        project_key = repository.accept_invitation(token, 2)
        self.assertEqual("project-1", project_key)
        self.assertTrue(any("INSERT INTO project_invitations" in query for query, _ in connector.queries))
        self.assertTrue(any("INSERT INTO project_members" in query for query, _ in connector.queries))

    def test_project_members_are_listed(self):
        connector = FakeConnector()
        repository = ProjectRepository({"database": "gameweaver"}, connector)
        self.assertEqual("owner", repository.members("project-1", 1)[0]["role"])

    def test_completed_retrospective_is_searchable(self):
        connector = FakeConnector()
        connector.detail["status"] = "confirmed"
        connector.detail["input_json"] = '{"project":{"name":"테스트","genre":"Roguelike","engine":"Unity"}}'
        repository = ProjectRepository({"database": "gameweaver"}, connector)
        repository.save_retrospective(7, {"satisfaction": 4, "core_loop_achieved": True, "summary": "핵심 전투 완성"})
        cases = repository.similar_cases({"name": "새 게임", "genre": "Roguelike", "engine": "Unity", "mandatory_features": ["Combat"]})
        self.assertEqual("이전 게임", cases[0]["project_name"])
        self.assertTrue(any("MATCH(summary" in query for query, _ in connector.queries))

    def test_project_documents_are_saved_and_searchable(self):
        connector = FakeConnector()
        repository = ProjectRepository({"database": "gameweaver"}, connector)
        document_id = repository.save_document({"project_key": "project-1", "document_type": "gdd", "title": "전투 기획", "content": "보스 전투 단계"}, 1)
        documents = repository.search_documents({"id": "project-1", "name": "테스트", "genre": "Roguelike", "engine": "Unity"}, user_id=1)
        self.assertEqual(7, document_id)
        self.assertEqual("document-9", documents[0]["source_id"])
        self.assertTrue(any("INSERT INTO knowledge_documents" in query for query, _ in connector.queries))
        self.assertEqual(9, repository.list_documents("project-1", 1)[0]["id"])
        self.assertTrue(repository.delete_document(9, 1))

    def test_mysql_config_requires_credentials(self):
        with patch.dict("os.environ", {}, clear=True), self.assertRaisesRegex(RuntimeError, "MYSQL_USER"):
            mysql_config()


if __name__ == "__main__":
    unittest.main()
