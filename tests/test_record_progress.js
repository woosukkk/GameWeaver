const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../web/app.js'), 'utf8');
const pick = name => source.match(new RegExp(`(async )?function ${name}\\([\\s\\S]*?\\n\\}`))?.[0];
const record = pick('recordProgress'), role = pick('applyRole');
assert.ok(record && role, 'recordProgress and applyRole must exist');

function setup({status, valid, answer}) {
  const radios = ['todo', 'in_progress', 'done'].map(value => ({value, checked: value === 'todo', defaultChecked: value === 'todo'}));
  const row = {querySelectorAll: () => radios};
  const calls = {confirmed: 0, saved: 0};
  const context = {
    currentPlanId: 7, currentPlan: {status, validation: {valid}},
    showProgress() {}, confirm: () => answer,
    confirmPlan: async () => { calls.confirmed++; context.currentPlan.status = 'confirmed'; },
    saveOutcomes() { calls.saved++; }, clearTimeout() {}, setTimeout: fn => fn(),
    document: {querySelector: () => ({textContent: ''})},
  };
  vm.createContext(context);
  vm.runInContext(`let outcomeTimer=0;${record}`, context);
  radios[0].checked = false; radios[2].checked = true;
  const event = {target: {type: 'radio', closest: () => row}};
  return {context, calls, radios, event};
}

(async () => {
  let t = setup({status: 'draft', valid: true, answer: false});
  await t.context.recordProgress(t.event);
  assert.deepEqual([t.calls.confirmed, t.calls.saved], [0, 0], 'declining must not confirm or save');
  assert.equal(t.radios[0].checked, true, 'declining restores the default status');

  t = setup({status: 'draft', valid: false, answer: true});
  await t.context.recordProgress(t.event);
  assert.deepEqual([t.calls.confirmed, t.calls.saved], [0, 0], 'invalid drafts are never confirmed');

  t = setup({status: 'draft', valid: true, answer: true});
  await t.context.recordProgress(t.event);
  assert.deepEqual([t.calls.confirmed, t.calls.saved], [1, 1], 'accepting confirms once then saves');

  t = setup({status: 'confirmed', valid: true, answer: false});
  await t.context.recordProgress(t.event);
  assert.deepEqual([t.calls.confirmed, t.calls.saved], [0, 1], 'confirmed plans save without asking');

  const fields = {};
  const card = {querySelector: selector => (fields[selector] ??= {value: ''})};
  const roleContext = {form: {elements: {namedItem: () => ({value: 'Godot'})}}};
  vm.createContext(roleContext);
  vm.runInContext(`const rolePresets={programmer:['ENGINE:4, Programming:4, AI:2','Gameplay Programmer']};${role}`, roleContext);
  roleContext.applyRole(card, 'programmer');
  assert.equal(fields['[data-k=skills]'].value, 'Godot:4, Programming:4, AI:2');
  roleContext.applyRole(card, '');
  assert.equal(fields['[data-k=skills]'].value, 'Godot:4, Programming:4, AI:2', 'direct input keeps typed skills');
  console.log('PASS: autosave, one-time draft confirmation, undo on decline, role presets');
})().catch(error => { console.error(error); process.exit(1); });
