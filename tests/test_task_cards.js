const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../web/app.js'), 'utf8');
const card = source.match(/function taskCard\([\s\S]*?\n\}/)?.[0];
const escape = source.match(/function escapeHtml\(value\)\{[^\r\n]+\}/)?.[0];
assert.ok(card && escape, 'Task renderer and HTML escape helper must exist');
const context = {
  document: {
    createElement() {
      return {
        set textContent(value) { this.value = String(value); },
        get innerHTML() { return this.value.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;'); },
      };
    },
  },
};
vm.createContext(context);
vm.runInContext(`${escape}\n${card}`, context);
const assignment = {task_id: 't1', member_id: 'm1', reason: '역량 적합', match_score: 80};
const members = {m1: {name: '팀원'}};
const task = {id: 't1', name: '아트 적용', category: 'Art', required_skills: {Unity: 3}, dependencies: [], deliverables: ['캐릭터 Prefab'], acceptance_criteria: ['시험 장면에서 상태 전환 확인'], evidence_source_ids: ['s1']};
const html = context.taskCard(assignment, 0, {t1: task}, members, {s1: {title: 'Unity input'}});
for (const text of ['산출물:', '캐릭터 Prefab', '완료 기준:', '상태 전환 확인', '계획 근거:', 'Unity input']) assert.ok(html.includes(text));
const attack = '<img src=x onerror=alert(1)>';
const malicious = {...task, name: attack, deliverables: [attack], acceptance_criteria: ['</p><script>alert(1)</script>']};
const safe = context.taskCard(assignment, 0, {t1: malicious}, members, {s1: {title: attack}});
assert.ok(!safe.includes('<img') && !safe.includes('<script>'));
assert.ok(safe.includes('&lt;img') && safe.includes('&lt;script&gt;'));
for (const fields of [{}, {deliverables: null, acceptance_criteria: 'legacy', evidence_source_ids: 's1'}, {deliverables: [null, 1, '', '  '], acceptance_criteria: [false]}]) {
  const old = {...task, ...fields};
  if (!Object.keys(fields).length) {
    delete old.deliverables;
    delete old.acceptance_criteria;
    delete old.evidence_source_ids;
  }
  const legacy = context.taskCard(assignment, 0, {t1: old}, members, {});
  assert.equal((legacy.match(/미등록/g) || []).length, 2);
}
console.log('PASS: completion fields, source titles, HTML escaping and legacy cards');
