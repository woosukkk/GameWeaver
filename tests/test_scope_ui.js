const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../web/app.js'), 'utf8');
const start = source.indexOf('function scopeMarkup(');
const end = source.indexOf('\nfunction render(data)', start);
const escape = source.match(/function escapeHtml\(value\)\{[^\r\n]+\}/)?.[0];
assert.ok(start >= 0 && end > start && escape, 'The real scope UI and escape helper must exist');
const elements = Object.fromEntries(['scope-panel', 'apply-scope', 'retry-scope', 'scope-message', 'scope-status', 'scope-content'].map(id => [id, {hidden: false, disabled: false, textContent: '', innerHTML: ''}]));
const calls = [];
let requestHandler;
let rendered;
let filled;
let reloads = 0;
const context = {
  document: {
    querySelector(selector) { return elements[selector.slice(1)]; },
    createElement() {
      return {
        set textContent(value) { this.value = String(value); },
        get innerHTML() { return this.value.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;'); },
      };
    },
  },
  request(route, payload) { calls.push({route, payload}); return requestHandler(route, payload); },
  fillForm(data) { filled = data; },
  render(data) { rendered = data; vm.runInContext(`currentPlanId=${data.plan_id}; scopeRequestId++;`, context); },
  loadSaved() { reloads++; },
};
vm.createContext(context);
vm.runInContext(`let currentPlanId=7; let lastInput=null; let scopeRequestId=0; let scopeApplying=false; ${escape}\n${source.slice(start, end)}`, context);
const report = {
  needed: true, can_apply: true, can_edit: true, source_plan_id: 7, source_version: 2,
  message: '선택 작업을 다음 버전으로 미룹니다.', saved_hours: 8,
  keep: [{task_id: 'core', name: 'Core Loop', estimated_hours: 12, reason: '필수 기능의 선행 작업'}],
  reducible: [{task_id: 'extra', name: 'Extra UI', estimated_hours: 3, reason: '선택 작업'}],
  deferred: [{task_id: 'hint', name: 'Hint System', estimated_hours: 8, reason: '가용 시간 초과'}],
  before: {total_hours: 23, available_hours: 20, overload_hours: 3, end_week: 4.6, validation: {valid: false, errors: ['일정 초과']}},
  after: {total_hours: 15, available_hours: 20, overload_hours: 0, end_week: 4, validation: {valid: false, errors: ['업무 편중이 남아 있습니다.']}},
};

async function check() {
  const statusElements = new Map();
  const statusContext = {
    document: {querySelector(selector) { if(!statusElements.has(selector))statusElements.set(selector,{textContent:'',innerHTML:'',hidden:false,disabled:false,classList:{add(){}}});return statusElements.get(selector); }},
    showView() {}, group() { return ''; }, escapeHtml(value) { return String(value); }, statusLabel(value) { return String(value); },
    loadFeedback() {}, loadMembers() {}, loadDocuments() {}, loadScopeReduction() {},
  };
  vm.createContext(statusContext);
  const renderStart=source.indexOf('function render(data) {');
  const renderEnd=source.indexOf('\nasync function loadFeedback',renderStart);
  vm.runInContext(`let currentPlanId=null;let currentProjectKey=null;let lastInput={project:{duration_weeks:4},members:[]};${source.slice(renderStart,renderEnd)}`,statusContext);
  const plan={plan_id:7,project_key:'p',tasks:[],assignments:[],project_analysis:{name:'검증계획'},harness:{contexts:[],rules:[],tools:[],workflow:[]},member_workload:[],validation:{valid:false,errors:['일정 초과']},status:'draft'};
  statusContext.render(plan);
  assert.equal(statusElements.get('#plan-readiness').textContent,'검토 필요');
  assert.equal(statusElements.get('#confirm-plan').disabled,true);
  assert.equal(statusElements.get('#save-outcomes').disabled,true);
  assert.equal(statusElements.get('#save-retrospective').disabled,true);
  assert.match(statusElements.get('#outcome-status').textContent,/확정하면/);
  statusContext.render({...plan,validation:{valid:true,errors:[]},status:'confirmed'});
  assert.equal(statusElements.get('#plan-readiness').textContent,'바로 시작 가능');
  assert.equal(statusElements.get('#save-outcomes').disabled,false);
  assert.equal(statusElements.get('#outcome-status').textContent,'');
  assert.equal(statusElements.get('#confirm-plan').textContent,'확정됨');
  statusContext.render({...plan,validation:{valid:true,errors:[]},status:'completed'});
  assert.equal(statusElements.get('#confirm-plan').textContent,'완료된 계획');
  assert.equal(statusElements.get('#confirm-plan').disabled,true);
  statusContext.render({...plan,validation:{valid:true,errors:[]}});
  assert.equal(statusElements.get('#confirm-plan').textContent,'이 계획 확정');
  assert.equal(statusElements.get('#confirm-plan').disabled,false);

  context.renderScopeReduction(report);
  assert.equal(elements['scope-panel'].hidden, false);
  assert.equal(elements['apply-scope'].disabled, false);
  for (const text of ['필수 유지', '축소 가능', '다음 버전 연기', 'Core Loop', 'Hint System', '23시간', '15시간', '4.6주', '일정 초과', '업무 편중이 남아 있습니다.']) {
    assert.ok(elements['scope-content'].innerHTML.includes(text), text);
  }
  assert.ok(!elements['scope-content'].innerHTML.includes('검증 통과'));

  const attack = '<img src=x onerror=alert(1)>';
  context.renderScopeReduction({...report, message: attack, deferred: [{name: attack, reason: '</p><script>alert(1)</script>', estimated_hours: 8}], after: {...report.after, validation: {valid: false, errors: [attack]}}});
  assert.equal(elements['scope-message'].textContent, attack);
  assert.ok(!elements['scope-content'].innerHTML.includes('<img') && !elements['scope-content'].innerHTML.includes('<script>'));
  assert.ok(elements['scope-content'].innerHTML.includes('&lt;img'));

  context.renderScopeReduction({...report, can_edit: false});
  assert.equal(elements['apply-scope'].disabled, true);
  assert.ok(elements['scope-status'].textContent.includes('보기 전용'));
  context.renderScopeReduction({...report, can_apply: false});
  assert.equal(elements['apply-scope'].disabled, true);
  context.renderScopeReduction({...report, needed: false});
  assert.equal(elements['scope-panel'].hidden, true);

  calls.length = 0;
  await context.loadScopeReduction(7, report);
  assert.equal(calls.length, 0, 'Saved scope history must not fetch or reapply the source plan');
  assert.equal(elements['apply-scope'].hidden, true);
  assert.ok(elements['scope-content'].innerHTML.includes('적용 전') && elements['scope-content'].innerHTML.includes('적용 후'));
  assert.ok(elements['scope-status'].textContent.includes('v2 계획'));

  let resolveFirst;
  requestHandler = () => new Promise(resolve => { resolveFirst = resolve; });
  const old = context.loadScopeReduction(7);
  vm.runInContext('currentPlanId=8', context);
  requestHandler = async () => ({...report, source_plan_id: 8, message: '새 계획의 축소안'});
  await context.loadScopeReduction(8);
  resolveFirst({...report, message: '오래된 축소안'});
  await old;
  assert.equal(elements['scope-message'].textContent, '새 계획의 축소안');

  requestHandler = async () => { throw new Error('network failure'); };
  await context.loadScopeReduction(8);
  assert.equal(elements['scope-panel'].hidden, false);
  assert.equal(elements['retry-scope'].hidden, false);
  assert.ok(elements['scope-message'].textContent.includes('다시 시도'));
  assert.equal(elements['apply-scope'].hidden, true);
  requestHandler = async () => ({needed: false});
  await elements['retry-scope'].onclick();
  assert.equal(elements['scope-panel'].hidden, true, 'Legacy plans without a needed reduction remain usable');

  vm.runInContext('currentPlanId=7', context);
  context.renderScopeReduction(report);
  calls.length = 0;
  let resolveApply;
  requestHandler = () => new Promise(resolve => { resolveApply = resolve; });
  const pending = context.applyScopeReduction(7);
  await context.applyScopeReduction(7);
  assert.equal(calls.length, 1, 'Repeated clicks must produce only one request');
  assert.equal(calls[0].route, '/api/plans/7/scope-reduction');
  assert.equal(JSON.stringify(calls[0].payload), '{}');
  const next = {plan_id: 9, input: {project: {excluded_features: ['Hint System']}, members: []}, scope_change: report};
  resolveApply(next);
  await pending;
  assert.equal(rendered, next);
  assert.equal(filled, next.input);
  assert.equal(vm.runInContext('lastInput', context), next.input);
  assert.equal(reloads, 1);

  vm.runInContext('currentPlanId=7', context);
  context.renderScopeReduction(report);
  requestHandler = () => new Promise(resolve => { resolveApply = resolve; });
  const staleApply = context.applyScopeReduction(7);
  vm.runInContext('currentPlanId=10; scopeRequestId++', context);
  rendered = null; filled = null;
  resolveApply(next);
  await staleApply;
  assert.equal(rendered, null);
  assert.equal(filled, null);
  assert.equal(reloads, 2, 'An apply completed elsewhere still refreshes the saved list');

  vm.runInContext('currentPlanId=7', context);
  context.renderScopeReduction(report);
  requestHandler = async () => { throw new Error('보기 전용 권한으로 변경되었습니다.'); };
  await context.applyScopeReduction(7);
  assert.equal(elements['apply-scope'].disabled, false);
  assert.equal(elements['scope-status'].textContent, '보기 전용 권한으로 변경되었습니다.');
  console.log('PASS: scope groups, validation comparison, escaping, permissions, saved history, stale requests and safe apply');
}
check().catch(error => { console.error(error); process.exitCode = 1; });
