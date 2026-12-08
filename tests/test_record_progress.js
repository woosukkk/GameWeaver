const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../web/app.js'), 'utf8');
const pick = name => source.match(new RegExp(`(async )?function ${name}\\([\\s\\S]*?\\n\\}`))?.[0];
const record = pick('recordProgress'), role = pick('applyRole');
const escape = source.match(/function escapeHtml\(value\)\{[^\r\n]+\}/)?.[0];
assert.ok(record && role && escape, 'recordProgress, applyRole and escapeHtml must exist');

function setup({status, valid, answer, switchPlanDuringConfirm = false}) {
  const radios = ['todo', 'in_progress', 'done'].map(value => ({value, checked: value === 'todo', defaultChecked: value === 'todo'}));
  const row = {querySelectorAll: () => radios};
  const calls = {confirmed: [], saved: []};
  const context = {
    currentPlanId: 7, currentPlan: {status, validation: {valid}},
    showProgress() {}, confirm: () => answer,
    confirmPlan: async (planId, plan) => {
      calls.confirmed.push(planId); plan.status = 'confirmed';
      if (switchPlanDuringConfirm) { context.currentPlanId = 99; context.currentPlan = {status: 'draft'}; }
    },
    outcomeOf: () => ({task_id: 't1', status: 'done'}),
    saveOutcome(planId, savedRow, outcome) { calls.saved.push([planId, savedRow === row, outcome.status]); },
    document: {querySelector: () => ({textContent: ''})},
  };
  vm.createContext(context);
  vm.runInContext(record, context);
  radios[0].checked = false; radios[2].checked = true;
  const event = {target: {type: 'radio', closest: () => row}};
  return {context, calls, radios, event};
}

(async () => {
  let t = setup({status: 'draft', valid: true, answer: false});
  await t.context.recordProgress(t.event);
  assert.deepEqual([t.calls.confirmed, t.calls.saved], [[], []], 'declining must not confirm or save');
  assert.equal(t.radios[0].checked, true, 'declining restores the default status');

  t = setup({status: 'draft', valid: false, answer: true});
  await t.context.recordProgress(t.event);
  assert.deepEqual([t.calls.confirmed, t.calls.saved], [[], []], 'invalid drafts are never confirmed');

  t = setup({status: 'draft', valid: true, answer: true});
  await t.context.recordProgress(t.event);
  assert.deepEqual([t.calls.confirmed, t.calls.saved], [[7], [[7, true, 'done']]], 'accepting confirms once then saves that one row');

  t = setup({status: 'confirmed', valid: true, answer: false});
  await t.context.recordProgress(t.event);
  assert.deepEqual([t.calls.confirmed, t.calls.saved], [[], [[7, true, 'done']]], 'confirmed plans save without asking');

  t = setup({status: 'draft', valid: true, answer: true, switchPlanDuringConfirm: true});
  await t.context.recordProgress(t.event);
  assert.deepEqual(t.calls.saved, [[7, true, 'done']], 'opening another plan mid-confirm still saves to the plan that was clicked');

  const fields = {};
  const card = {querySelector: selector => (fields[selector] ??= {value: ''})};
  const roleContext = {form: {elements: {namedItem: () => ({value: 'Godot'})}}};
  vm.createContext(roleContext);
  vm.runInContext(`const rolePresets={programmer:['ENGINE:4, Programming:4, AI:2','Gameplay Programmer']};${role}`, roleContext);
  roleContext.applyRole(card, 'programmer');
  assert.equal(fields['[data-k=skills]'].value, 'Godot:4, Programming:4, AI:2');
  roleContext.applyRole(card, '');
  assert.equal(fields['[data-k=skills]'].value, 'Godot:4, Programming:4, AI:2', 'direct input keeps typed skills');

  const escapeContext = {};
  vm.createContext(escapeContext);
  vm.runInContext(escape, escapeContext);
  assert.equal(escapeContext.escapeHtml(`X" onmouseover="alert(1)' <b>&`), 'X&quot; onmouseover=&quot;alert(1)&#39; &lt;b&gt;&amp;', 'quotes are escaped for attributes');
  assert.equal(escapeContext.escapeHtml(null), '');
  console.log('PASS: one-row autosave to the clicked plan, one-time draft confirmation, undo on decline, role presets, attribute-safe escaping');
})().catch(error => { console.error(error); process.exit(1); });
