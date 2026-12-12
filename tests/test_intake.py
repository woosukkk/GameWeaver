import json
import unittest

from gameweaver.ai import AIError
from gameweaver.intake import MAX_MESSAGES, clean_draft, intake_turn, missing


def model_project(**overrides):
    project = {"name": None, "genre": None, "engine": None, "dimension": None, "platform": None, "duration_weeks": None, "ai_coding": None,
               "goal": None, "content_scale": None, "mandatory_features": [], "excluded_features": [], "reference_games": [],
               "constraints": [], "description": None}
    return {**project, **overrides}


COMPLETE = {
    "project": model_project(name="Dungeon Loop", genre="Roguelike", engine="Unity", dimension="2D", duration_weeks=4, goal="MVP",
                             mandatory_features=["Boss Battle"], description="던전을 돌고 보스를 잡는 로그라이크", ai_coding=False),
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
        self.last_trace = {}

    def _request(self, body):
        self.bodies.append(body)
        return {"status": self.status, "output_text": json.dumps(self.result, ensure_ascii=False)}


def turn(result, messages=None, draft=None, status="completed", **payload):
    agent = FakeAgent(result, status)
    return intake_turn({"messages": messages or [{"role": "user", "content": "로그라이크 만들고 싶어"}], "draft": draft, **payload}, agent), agent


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

    def test_missing_asks_period_before_team_and_requires_two_ready_members(self):
        draft = clean_draft({"project": model_project(), "members": COMPLETE["members"][:1]})
        self.assertEqual(["genre", "duration_weeks", "members", "ai_coding"], missing(draft)[:4],
                         "the period comes first so weekly hours can be suggested to fit it")

    def test_ai_coding_is_asked_and_no_is_a_real_answer(self):
        unanswered = clean_draft({"project": model_project(ai_coding="yes"), "members": []})
        self.assertIsNone(unanswered["project"]["ai_coding"], "only true/false are kept")
        self.assertIn("ai_coding", missing(unanswered))
        answered = clean_draft({"project": {**COMPLETE["project"]}, "members": COMPLETE["members"]})
        self.assertFalse(answered["project"]["ai_coding"])
        self.assertNotIn("ai_coding", missing(answered), "'안 써요' (false) completes the item")
        result, agent = turn({"reply": "AI 코딩 도구를 쓰나요?", "quick_replies": ["네, 많이 써요", "안 써요"], "assumed": [],
                              "user_confirmed": False, "project": model_project(genre="Roguelike"), "members": []})
        self.assertIn("AI 코딩 도구 사용 여부", result["missing"])
        self.assertIn("Codex", agent.bodies[0]["instructions"])

    def test_turn_returns_question_draft_and_gaps(self):
        result, agent = turn({"reply": "좋아요! 팀은 몇 명이에요?", "quick_replies": ["2명", "3명", "4명"], "assumed": [], "user_confirmed": True,
                              "project": model_project(genre="Roguelike"), "members": []}, review_asked=True)
        self.assertEqual("좋아요! 팀은 몇 명이에요?", result["reply"])
        self.assertEqual("Roguelike", result["draft"]["project"]["genre"])
        self.assertFalse(result["done"], "the model cannot end the intake while required fields are missing")
        self.assertIn("팀원(2명 이상: 이름·잘하는 것·주당 시간)", result["missing"])
        body = agent.bodies[0]
        self.assertFalse(body["store"])
        self.assertEqual("developer", body["input"][-1]["role"])
        self.assertIn("MISSING", body["input"][-1]["content"])
        self.assertIn("Boss Battle", body["instructions"], "known task names are offered for mandatory features")

    def test_done_needs_confirmed_values_a_shown_summary_and_user_approval(self):
        reply = {"reply": "요약이에요. 이대로 계획을 만들까요?", "quick_replies": ["좋아요"], "assumed": [], "user_confirmed": True, **COMPLETE}
        stated = [{"role": "user", "content": "Unity 2D 로그라이크 Dungeon Loop를 4주 MVP로, 민수랑 지수가 만들어요"}]
        first, _ = turn(reply, messages=stated)
        self.assertEqual((False, True), (first["done"], first["review_asked"]), "complete draft → summary step first")
        approved = [*stated, {"role": "assistant", "content": reply["reply"]}, {"role": "user", "content": "좋아요"}]
        result, agent = turn(reply, messages=approved, draft=COMPLETE, review_asked=True, assumed=["engine"])
        self.assertTrue(result["done"])
        self.assertEqual({"Programming": 4}, result["draft"]["members"][0]["skills"])
        self.assertIn("게임 엔진", agent.bodies[0]["input"][-1]["content"], "previously assumed fields are sent as TO_CONFIRM")
        guessed, _ = turn({**reply, "assumed": ["engine", "bogus"]}, messages=stated, draft=COMPLETE, review_asked=True)
        self.assertFalse(guessed["done"], "a value the model chose itself must be confirmed first")
        self.assertEqual((["engine"], ["확인: 게임 엔진"], False), (guessed["assumed"], guessed["missing"], guessed["review_asked"]))
        declined, _ = turn({**reply, "user_confirmed": False}, review_asked=True)
        self.assertFalse(declined["done"])

    def test_code_keeps_guesses_unconfirmed_until_the_user_says_them(self):
        reply = {"reply": "다음 질문", "quick_replies": [], "assumed": [], "user_confirmed": False, **COMPLETE}
        unsaid, _ = turn(reply, messages=[{"role": "user", "content": "민수랑 지수가 보스전 있는 로그라이크 만들어요"}])
        self.assertEqual(["duration_weeks", "goal", "engine", "dimension"], unsaid["assumed"], "values the user never said stay to confirm")
        dropped, _ = turn(reply, messages=[{"role": "user", "content": "Unity 2D, MVP예요"}], draft=COMPLETE, assumed=["duration_weeks", "engine"])
        self.assertEqual(["duration_weeks"], dropped["assumed"], "engine was said; the model silently dropping duration is undone")
        month, _ = turn(reply, messages=[{"role": "user", "content": "한 달 동안 할 거야"}], draft=COMPLETE, assumed=["duration_weeks"])
        self.assertEqual([], month["assumed"], "'한 달' backs 4 weeks")

    def test_the_title_is_asked_last_and_only_the_user_picks_it(self):
        untitled = {**COMPLETE, "project": {**COMPLETE["project"], "name": None}}
        early, agent = turn({"reply": "다음 질문", "quick_replies": [], "assumed": [], "user_confirmed": False,
                             "project": model_project(genre="Roguelike", name="Dungeon Loop"), "members": []})
        self.assertIsNone(early["draft"]["project"]["name"], "a title the user never gave is not filled in")
        self.assertNotIn("프로젝트명", agent.bodies[0]["input"][-1]["content"], "the title is not asked while other items are open")
        reply = {"reply": "이름을 정해 볼까요?", "quick_replies": ["별빛 던전"], "assumed": [], "user_confirmed": False, **COMPLETE}
        _, agent = turn(reply, draft=untitled, assumed=["engine"])
        self.assertNotIn("프로젝트명", agent.bodies[0]["input"][-1]["content"], "values to confirm still come before the title")
        asked, agent = turn({**reply, "project": {**COMPLETE["project"], "name": "별빛 던전"}}, draft=untitled,
                            messages=[{"role": "user", "content": "모르겠어"}])
        self.assertIn("프로젝트명", agent.bodies[0]["input"][-1]["content"], "the title is the last question")
        self.assertIsNone(asked["draft"]["project"]["name"])
        self.assertEqual(["프로젝트명"], asked["missing"])
        for answer in ("별빛던전으로 할게", "좋아요"):
            picked, _ = turn({**reply, "project": {**COMPLETE["project"], "name": "별빛 던전"}}, draft=untitled,
                             messages=[{"role": "user", "content": answer}])
            self.assertEqual("별빛 던전", picked["draft"]["project"]["name"], answer)
        renamed, _ = turn(reply, draft={**COMPLETE, "project": {**COMPLETE["project"], "name": "별빛 던전"}},
                          messages=[{"role": "user", "content": "좋아요"}])
        self.assertEqual("별빛 던전", renamed["draft"]["project"]["name"], "a chosen title is not swapped without the user")

    def test_bad_conversations_are_rejected_before_any_model_call(self):
        agent = FakeAgent({})
        for messages in ([], [{"role": "assistant", "content": "안녕"}], [{"role": "system", "content": "x"}],
                         [{"role": "user", "content": "x" * 1001}], [{"role": "user", "content": "x"}] * (MAX_MESSAGES + 1)):
            with self.assertRaises(ValueError):
                intake_turn({"messages": messages}, agent)
        self.assertEqual([], agent.bodies)

    def test_broken_model_output_raises_ai_error(self):
        with self.assertRaises(AIError):
            turn({"reply": "", "quick_replies": [], "assumed": [], "user_confirmed": False, "project": model_project(), "members": []})
        with self.assertRaises(AIError):
            turn({}, status="incomplete")


if __name__ == "__main__":
    unittest.main()
