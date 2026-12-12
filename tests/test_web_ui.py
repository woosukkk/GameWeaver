from pathlib import Path
import os
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]


class WebUITests(unittest.TestCase):
    def test_planning_ui_assets_and_hidden_state_are_present(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        css = (ROOT / "web" / "ui.css").read_text(encoding="utf-8")
        js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")

        self.assertIn('href="/ui.css?v=30"', html)
        self.assertIn('게임 개발에서 <em>무엇을, 누가, 언제 만들지</em>', html)
        self.assertIn('게임 프로젝트 입력', html)
        self.assertIn('개발 업무 분해', html)
        self.assertIn('담당자·일정 추천', html)
        self.assertIn('@media (prefers-reduced-motion: reduce)', css)
        self.assertNotIn('/styles.css', html)
        self.assertIn('src="/app.js?v=28"', html)
        # A signed-in reload must not flash the sign-in form: it starts hidden and is shown only when /api/auth/me says no user.
        self.assertIn('<main id="auth" class="auth" hidden>', html)
        self.assertIn("request('/api/auth/me').catch(()=>({user:null}))", js)
        self.assertIn("if(me.user)showUser(me.user);else authEl.hidden=false", js)
        # Interview feedback 12-12: an input example, a table for the team, and a side-by-side load comparison.
        self.assertIn("<small>예: 친구 넷이서 8주 동안 유니티로 2D 로그라이크", html)
        self.assertIn("if(turn.missing.some(item=>item.startsWith('팀원')))", js)
        self.assertIn("if(event.target.dataset.action==='table')openTeamTable();else sendIntake(event.target.textContent)", js,
                      "the table button opens the form instead of being sent as a chat message")
        self.assertIn('<div id="load-compare" class="load-compare" role="list" aria-label="팀원별 배정 비율">', html)
        self.assertIn(".load-row {", css)
        # AI-coding estimates are fractional; the total must not show float noise like 157.20000000000002.
        self.assertIn("Math.round(data.tasks.reduce((sum,task)=>sum+task.estimated_hours,0)*10)/10", js)
        # A `//` comment on a one-line statement silently disables the rest of it (12-12: the draft was never kept).
        self.assertTrue(all("//" not in line.split("intakeDraft=turn.draft")[0] for line in js.splitlines() if "intakeDraft=turn.draft" in line))
        # The chat input hint follows the current question instead of keeping the opening example (user survey 12-12).
        self.assertIn("input.placeholder=turn.quick_replies[0]?`예: ${turn.quick_replies[0]}`:'답을 적어 주세요'", js)
        # Confirming saves the status once, then always opens who-does-what; an already confirmed plan just navigates.
        self.assertIn("if(!['confirmed','completed'].includes(currentPlan.status))await confirmPlan();showView('schedule')", js)
        self.assertIn('class="planning-progress"', html)
        self.assertIn('class="result-heading"', html)
        self.assertIn('id="document-form"', html)
        self.assertIn('id="knowledge-references"', html)
        self.assertIn('class="advanced-fields"', html)
        self.assertIn('추가 설정', html)
        self.assertIn('class="member-extra"', js)
        self.assertIn('id="next-actions"', html)
        for view in ("design", "plan", "schedule", "progress", "evidence"):
            self.assertIn(f'data-view="{view}"', html)
            self.assertIn(f'href="#{view}"', html)
        self.assertIn("firstAssignments", js)
        self.assertIn("Math.floor(schedule.start_week)+1", js)
        self.assertIn("['예상 시간'", js)
        self.assertLess(html.index('id="scope-panel"'), html.index('data-view="schedule"'))
        self.assertLess(html.index('data-view="schedule"'), html.index('id="outcomes"'))
        self.assertIn("showView('plan')", js)
        self.assertNotIn('id="save-outcomes"', html)
        self.assertIn('data-k="role"', js)
        self.assertLess(html.index('id="intake"'), html.index('id="planner-form"'))
        self.assertIn('class="advanced-fields manual-entry"', html)
        self.assertIn("request('/api/intake'", js)
        self.assertLess(html.index('id="people"'), html.index('id="tasks"'))
        self.assertNotIn('id="workloads"', html)
        for button in ("research", "draft-gdd", "draft-retro", "export-data"):
            self.assertIn(f'id="{button}"', html)
        self.assertIn('class="advanced-fields retro-more"', html)
        for field in ("platform", "contentScale", "deadline", "references", "excluded", "completed", "assets", "constraints", "useAi"):
            self.assertIn(f'name="{field}"', html)
        self.assertRegex(css, r"\[hidden\]\s*\{\s*display:\s*none\s*!important;\s*\}")

    def test_task_cards_render_safe_completion_fields_and_legacy_plans(self):
        node = os.environ.get("NODE_BINARY") or shutil.which("node")
        if not node:
            self.skipTest("Node.js is required for the task card rendering test")
        completed = subprocess.run([node, str(ROOT / "tests" / "test_task_cards.js")], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)

    def test_progress_summary_counts_done_and_blocked_tasks(self):
        node = os.environ.get("NODE_BINARY") or shutil.which("node")
        if not node:
            self.skipTest("Node.js is required for the progress summary test")
        completed = subprocess.run([node, str(ROOT / "tests" / "test_progress_summary.js")], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)

    def test_progress_records_save_on_change_and_confirm_drafts_once(self):
        node = os.environ.get("NODE_BINARY") or shutil.which("node")
        if not node:
            self.skipTest("Node.js is required for the progress record test")
        completed = subprocess.run([node, str(ROOT / "tests" / "test_record_progress.js")], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)

    def test_markdown_export_keeps_plan_facts_without_private_data(self):
        node = os.environ.get("NODE_BINARY") or shutil.which("node")
        if not node:
            self.skipTest("Node.js is required for the Markdown export test")
        completed = subprocess.run([node, str(ROOT / "tests" / "test_markdown_export.js")], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)

    def test_scope_reduction_renders_and_applies_without_stale_responses(self):
        node = os.environ.get("NODE_BINARY") or shutil.which("node")
        if not node:
            self.skipTest("Node.js is required for the scope reduction UI test")
        completed = subprocess.run([node, str(ROOT / "tests" / "test_scope_ui.js")], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)


if __name__ == "__main__":
    unittest.main()
