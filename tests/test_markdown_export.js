const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../web/app.js'), 'utf8');
const exporter = source.match(/function planMarkdown\([\s\S]*?\n\}/)?.[0];
const statusLabel = source.match(/function statusLabel\(status\)\{[^\r\n]+\}/)?.[0];
assert.ok(exporter && statusLabel, 'Markdown exporter and status label helper must exist');
const context = {};
vm.createContext(context);
vm.runInContext(`${statusLabel}\n${exporter}`, context);

const input = {project: {duration_weeks: 4}, members: [
  {id: 'm1', name: '민수', email: 'minsu@example.com'},
  {id: 'm2', name: '지|수'},
]};
const plan = {
  version: 2, status: 'confirmed',
  project_analysis: {name: 'Dungeon\nLoop', genre: 'Roguelike', engine: 'Unity'},
  tasks: [
    {id: 't2', name: 'Core Combat', estimated_hours: 12, dependencies: ['t1'], deliverables: ['전투 모듈'], acceptance_criteria: ['피해 처리를 확인합니다.']},
    {id: 't1', name: 'Player Controller', estimated_hours: 8, dependencies: [], deliverables: null},
    {id: 't3', name: 'HUD', estimated_hours: 6, dependencies: ['t1']},
  ],
  assignments: [{task_id: 't1', member_id: 'm1'}, {task_id: 't2', member_id: 'm1'}, {task_id: 't3', member_id: 'm2'}],
  schedule: [{task_id: 't1', start_week: 0}, {task_id: 't2', start_week: 0.67}, {task_id: 't3', start_week: 1.2}],
  member_workload: [{member_id: 'm1', assigned_hours: 20, available_hours: 48}, {member_id: 'm2', assigned_hours: 6, available_hours: 40}],
  validation: {valid: false, errors: ['일정 초과']},
  knowledge_references: [{source_id: 's1', title: 'Doc', excerpt: 'RAG 원문 발췌'}],
};
const md = context.planMarkdown(plan, input);

for (const text of ['# Dungeon Loop 실행 계획', '- 계획 버전: v2 · 확정', '- 검증: 확인 필요', '  - 일정 초과',
  '## 이번 주 시작할 작업', '- [ ] Player Controller (민수, 8시간)', '- [ ] Core Combat (민수, 12시간)',
  '| 1 | Player Controller | 민수 | 8h | 1주차 | - |', '| 3 | HUD | 지\\|수 | 6h | 2주차 | Player Controller |',
  '- 민수: 20 / 48시간', '### Core Combat', '- 산출물: 전투 모듈', '- [ ] 피해 처리를 확인합니다.']) {
  assert.ok(md.includes(text), `missing: ${text}\n${md}`);
}
assert.ok(!md.includes('HUD (지'), 'tasks starting after week 1 are not listed for this week');
assert.ok(!md.includes('minsu@example.com') && !md.includes('RAG 원문 발췌'), 'contact info and RAG excerpts stay out');
assert.ok(md.indexOf('Player Controller') < md.indexOf('Core Combat'), 'tasks follow the schedule order');
console.log('markdown export ok');
