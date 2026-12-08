const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../web/app.js'), 'utf8');
const summary = source.match(/function progressSummary\([\s\S]*?\n\}/)?.[0];
assert.ok(summary, 'Progress summary must exist');
const context = {};
vm.createContext(context);
vm.runInContext(summary, context);

assert.equal(context.progressSummary([]), '완료 0/0 (0%) · 완료 업무 실제 0시간 / 예상 0시간');
assert.equal(context.progressSummary([
  {status: 'done', actual: '10.5', estimate: '8'},
  {status: 'blocked', actual: '3', estimate: '6'},
  {status: 'in_progress', actual: '', estimate: '12'},
  {status: 'done', actual: '4', estimate: '6'},
]), '완료 2/4 (50%) · 차단 1 · 완료 업무 실제 14.5시간 / 예상 14시간');
console.log('progress summary ok');
