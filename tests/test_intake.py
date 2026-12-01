import json
import unittest

from gameweaver.ai import AIError
from gameweaver.intake import MAX_MESSAGES, clean_draft, intake_turn, missing


def model_project(**overrides):
    project = {"name": None, "genre": None, "engine": None, "dimension": None, "platform": None, "duration_weeks": None,
               "goal": None, "content_scale": None, "mandatory_features": [], "excluded_features": [], "reference_games": [],
               "constraints": [], "description": None}
    return {**project, **overrides}


COMPLETE = {
    "project": model_project(name="Dungeon Loop", genre="Roguelike", engine="Unity", dimension="2D", duration_weeks=4, goal="MVP",
                             mandatory_features=["Boss Battle"], description="던전을 돌고 보스를 잡는 로그라이크"),
    "members": [
        {"name": "민수", "skills": [{"name": "Programming", "level": 4}], "available_hours_per_week": 12, "preferred_roles": []},
        {"name": "지수", "skills": [{"name": "Art", "level": 4}], "available_hours_per_week": 10, "preferred_roles": ["Artist"]},
    ],
}


class FakeAgent:
    model = "test-model"

    def __init__(self, result, status="completed"):
        self.result, self.status, self.bodies = result, status, []

    def start_run(self):
        pass

    def _request(self, body):
        self.bodies.append(body)
        return {"status": self.status, "output_text": json.dumps(self.result, ensure_ascii=False)}


def turn(result, messages=None, draft=None, **agent_options):
    agent = FakeAgent(result, **agent_options)
    return intake_turn({"messages": messages or [{"role": "user", "content": "로그라이크 만들고 싶어"}], "draft": draft}, agent), agent


class IntakeTests(unittest.TestCase):
    def test_clean_draft_drops_values_outside_the_allowed_lists(self):
        draft = clean_draft({"project": model_project(genre="MMORPG", engine="Unity", duration_weeks=99, goal="MVP", name="  "),
                             "members": [{"name": "민수", "skills": [{"name": "Programming", "level": 9}, {"name": "UI", "level": 3}],
                                          "available_hours_per_week": 0, "preferred_roles": []}, {"name": "", "skills": []}]})
        self.assertIsNone(draft["project"]["genre"])
        self.assertEqual("Unity", draft["project"]["engine"])
        self.assertIsNone(draft["project"]["duration_weeks"])
        self.assertIsNone(draft["project"]["name"])
        self.assertEqual([{"id": "member_01", "name": "민수", "skills": {"UI": 3}, "available_hours_per_week": None, "preferred_roles": []}], draft["members"])

    def test_browser_draft_in_planner_shape_round_trips(self):
        once = clean_draft(COMPLETE)
        self.assertEqual(once, clean_draft(once))
        self.assertEqual([], missing(once))

    def test_missing_lists_team_second_and_requires_two_ready_members(self):
        draft = clean_draft({"project": model_project(), "members": COMPLETE["members"][:1]})
        self.assertEqual(["genre", "members"], missing(draft)[:2])

    def test_turn_returns_question_draft_and_gaps(self):
        result, agent = turn({"reply": "좋아요! 팀은 몇 명이에요?", "quick_replies": ["2명", "3명", "4명"], "done": True,
                              "project": model_project(genre="Roguelike"), "members": []})
        self.assertEqual("좋아요! 팀은 몇 명이에요?", result["reply"])
        self.assertEqual("Roguelike", result["draft"]["project"]["genre"])
        self.assertFalse(result["done"], "done is ignored while required fields are missing")
        self.assertIn("팀원(2명 이상: 이름·잘하는 것·주당 시간)", result["missing"])
        body = agent.bodies[0]
        self.assertFalse(body["store"])
        self.assertEqual("developer", body["input"][-1]["role"])
        self.assertIn("MISSING", body["input"][-1]["content"])
        self.assertIn("Boss Battle", body["instructions"], "known task names are offered for mandatory features")

    def test_turn_is_done_only_when_everything_is_valid(self):
        result, _ = turn({"reply": "준비됐어요!", "quick_replies": [], "done": True, **COMPLETE})
        self.assertTrue(result["done"])
        self.assertEqual({"Programming": 4}, result["draft"]["members"][0]["skills"])

    def test_bad_conversations_are_rejected_before_any_model_call(self):
        agent = FakeAgent({})
        for messages in ([], [{"role": "assistant", "content": "안녕"}], [{"role": "system", "content": "x"}],
                         [{"role": "user", "content": "x" * 1001}], [{"role": "user", "content": "x"}] * (MAX_MESSAGES + 1)):
            with self.assertRaises(ValueError):
                intake_turn({"messages": messages}, agent)
        self.assertEqual([], agent.bodies)

    def test_broken_model_output_raises_ai_error(self):
        with self.assertRaises(AIError):
            turn({"reply": "", "quick_replies": [], "done": False, "project": model_project(), "members": []})
        with self.assertRaises(AIError):
            turn({}, status="incomplete")


if __name__ == "__main__":
    unittest.main()
