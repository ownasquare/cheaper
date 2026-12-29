'use strict';
// `cheaper plan-score` (cli/src/plan_score.js, spec 011 FR-011 to FR-013, SC-003). The scoring grammar is
// specs/011-spend-notices/spec.md "Scoring rules"; docs/quality/plan-score.md says how to read a score.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const P = require('../src/plan_score');
const BIN = path.join(__dirname, '..', 'bin', 'cheaper.js');
const FIXTURES = path.join(__dirname, 'fixtures', 'plan_score');
const read = (dir) => {
  const out = {};
  for (const [k, n] of [['spec', 'spec.md'], ['plan', 'plan.md'], ['tasks', 'tasks.md']]) {
    try { out[k] = fs.readFileSync(path.join(dir, n), 'utf8'); } catch { out[k] = null; }
  }
  return out;
};

const SPEC = [
  '### User Story 1 (P1)', '1. **Given** a, **When** b, **Then** c.', '',
  '- **FR-001** The tool MUST work.', '- **SC-001** 1 result.', '',
].join('\n');
const TASKS = '- [ ] **T001** (FR-001) Files: `src/a.js`. Test: `test/a.test.js`.\n';
const docs = (over) => Object.assign({ spec: SPEC, plan: 'Plan.\n', tasks: TASKS }, over);
const codes = (r) => r.findings.map((f) => f.code + (f.id ? ' ' + f.id : ''));

test('the fixtures score 1.00, 0.76 and 0.00 (SC-003)', () => {
  const full = P.score(read(path.join(FIXTURES, 'full')));
  assert.equal(full.score, 1);
  assert.equal(full.pass, true);
  assert.deepEqual(full.findings, []);
  const mixed = P.score(read(path.join(FIXTURES, 'mixed')));
  assert.equal(mixed.score, 0.76);
  assert.equal(mixed.pass, false);
  assert.deepEqual(mixed.components, { criteria: 0.75, traceability: 0.75, scenarios: 0.5, files_tests: 0.875, open: 1 });
  assert.deepEqual(codes(mixed), ['criterion_not_measurable SC-004', 'requirement_uncovered FR-004',
    'story_without_scenario US2', 'task_no_test T004']);
  assert.equal(P.score(read(path.join(FIXTURES, 'empty'))).score, 0);
});

test('this feature directory scores at least 0.80 with the real command (SC-003)', () => {
  const dir = path.join(__dirname, '..', '..', 'specs', '011-spend-notices');
  const r = spawnSync(process.execPath, [BIN, 'plan-score', dir, '--json'], { encoding: 'utf8', timeout: 30000 });
  const out = JSON.parse(r.stdout);
  assert.ok(out.counts.requirements >= 17 && out.counts.tasks >= 7, 'non-vacuity: ' + JSON.stringify(out.counts));
  assert.ok(out.score >= 0.8, out.score + ' ' + codes(out).join(', '));
  assert.equal(r.status, 0);
});

test('the base plan is complete, so each part below is the only thing that differs', () => {
  const r = P.score(docs());
  assert.equal(r.score, 1);
  assert.equal(r.pass, true);
});

test('part A: a success criterion with no number or code span costs its share', () => {
  const r = P.score(docs({ spec: SPEC.replace('1 result.', 'People like it.') }));
  assert.equal(r.components.criteria, 0);
  assert.equal(r.score, 0.75);
  assert.deepEqual(codes(r), ['criterion_not_measurable SC-001']);
  const none = P.score(docs({ spec: SPEC.replace('- **SC-001** 1 result.', '') }));
  assert.equal(none.score, 0.75);
  assert.deepEqual(codes(none), ['no_criteria']);
});

test('part B: an uncovered requirement costs its share', () => {
  const r = P.score(docs({ spec: SPEC + '- **FR-002** The tool MUST also stop.\n' }));
  assert.equal(r.components.traceability, 0.5);
  assert.equal(r.score, 0.87);
  assert.deepEqual(codes(r), ['requirement_uncovered FR-002']);
  assert.equal(r.findings[0].line, 6);
});

test('part C: a story without a Given, When, Then scenario costs its share', () => {
  const r = P.score(docs({ spec: SPEC + '\n### US2 (P2)\nThen it was When, Given out of order.\n' }));
  assert.equal(r.components.scenarios, 0.5);
  assert.equal(r.score, 0.92);
  assert.deepEqual(codes(r), ['story_without_scenario US2']);
  const flat = SPEC.replace('### User Story 1 (P1)', '## Behaviour');
  assert.equal(P.score(docs({ spec: flat })).components.scenarios, 1);
  assert.equal(P.score(docs({ spec: flat.replace('**Then** c.', 'c.') })).components.scenarios, 0);
});

test('part D: a task that names no test costs half of it', () => {
  const r = P.score(docs({ tasks: '- [ ] T001 (FR-001) Files: `src/a.js`.\n' }));
  assert.equal(r.components.files_tests, 0.5);
  assert.equal(r.score, 0.87);
  assert.deepEqual(codes(r), ['task_no_test T001']);
  const neither = P.score(docs({ tasks: '- [ ] T001 (FR-001) Think about it and/or not.\n' }));
  assert.equal(neither.components.files_tests, 0.5, '"and/or" is a word with a slash, so it counts as a path');
  assert.equal(P.score(docs({ tasks: '- [ ] T001 (FR-001) Think. Test: N/A (text only).\n' })).components.files_tests, 0.5);
});

test('part E: an open marker costs 0.10, and a marker in a code span or fence does not', () => {
  const r = P.score(docs({ plan: 'Plan.\n[NEEDS CLARIFICATION: which?]\n' }));
  assert.equal(r.components.open, 0);
  assert.equal(r.score, 0.9);
  assert.equal(r.pass, true, 'only an open marker can still pass');
  assert.deepEqual(codes(r), ['open_clarification']);
  assert.equal(r.findings[0].line, 2);
  assert.equal(P.score(docs({ plan: 'Write `[NEEDS CLARIFICATION` here.\n' })).score, 1);
  assert.equal(P.score(docs({ plan: '```\n[NEEDS CLARIFICATION]\n```\n<!-- [NEEDS CLARIFICATION]\nstill comment -->\n' })).score, 1);
});

test('fenced code is not read: a fenced requirement and task do not count', () => {
  const r = P.score(docs({ spec: SPEC + '```\n- **FR-009** fenced\n```\n', tasks: TASKS + '```\n- [ ] T009 fenced\n```\n' }));
  assert.equal(r.counts.requirements, 1);
  assert.equal(r.counts.tasks, 1);
});

test('ranges and table rows cover requirements; a row naming a missing task does not', () => {
  const spec = SPEC + ['FR-002', 'FR-003', 'FR-004'].map((i) => `- **${i}** MUST.`).join('\n') + '\n';
  const ranged = P.score(docs({ spec, tasks: '- [ ] T001 (FR-001 to FR-004) Files: `src/a.js`. Test: `test/a.js`.\n' }));
  assert.equal(ranged.components.traceability, 1);
  const table = (task) => TASKS + '\n| Requirement | Task |\n|---|---|\n| FR-002 to FR-004 | ' + task + ' |\n';
  assert.equal(P.score(docs({ spec, tasks: table('T001') })).components.traceability, 1);
  assert.equal(P.score(docs({ spec, tasks: table('T099') })).components.traceability, 0.25);
  assert.equal(P.score(docs({ spec, tasks: table('T1') })).components.traceability, 1, 'ids are compared by number');
});

test('0.7999 stays below 0.80', () => {
  assert.equal(P.roundDown(0.7999), 0.79);
  assert.equal(P.roundDown(0.8), 0.8);
  // A, C, D and E full (0.75) and 499 of 2500 requirements covered (0.0499): 0.7999.
  const reqs = [];
  for (let i = 1; i <= 2500; i++) reqs.push('- **FR-' + i + '** MUST.');
  const spec = SPEC.replace('- **FR-001** The tool MUST work.', reqs.join('\n'));
  const tasks = '- [ ] T001 (FR-1 to FR-200, FR-201 to FR-400, FR-401 to FR-499) Files: `src/a.js`. Test: `test/a.js`.\n';
  const r = P.score(docs({ spec, tasks }));
  assert.equal(r.counts.covered, 499);
  assert.equal(r.score, 0.79);
  assert.equal(r.pass, false);
});

test('a missing plan.md never passes, whatever the score', () => {
  const r = P.score(docs({ plan: null }), 0.5);
  assert.ok(r.score >= 0.5);
  assert.equal(r.pass, false);
  assert.deepEqual(codes(r), ['missing_file']);
});

function quiet(argv) {
  const out = [];
  const err = [];
  const code = P.run(argv, { out: (s) => out.push(s), err: (s) => err.push(s) });
  return { code, out: out.join('\n'), err: err.join('\n') };
}

test('exit codes: 0 passes, 1 does not, 2 for a wrong argument or an empty directory', (t) => {
  assert.equal(quiet([path.join(FIXTURES, 'full')]).code, 0);
  assert.equal(quiet([path.join(FIXTURES, 'mixed')]).code, 1);
  assert.equal(quiet([path.join(FIXTURES, 'mixed'), '--min', '0.76']).code, 0);
  assert.equal(quiet([path.join(FIXTURES, 'mixed'), '--min=0.77']).code, 1);
  const bare = fs.mkdtempSync(path.join(os.tmpdir(), 'plan-score-'));
  t.after(() => fs.rmSync(bare, { recursive: true, force: true }));
  const full = path.join(FIXTURES, 'full');
  for (const argv of [[], [bare], [path.join(bare, 'none')], [full, '--min', '2'], [full, '--min', 'x'],
    [full, '--min'], [full, '--nope'], [full, full]]) {
    assert.equal(quiet(argv).code, 2, argv.join(' '));
  }
  fs.writeFileSync(path.join(bare, 'spec.md'), 'x'.repeat(2 * 1024 * 1024 + 1));
  assert.equal(quiet([bare]).code, 2, 'a file over 2 MB');
  const bin = spawnSync(process.execPath, [BIN, 'plan-score', path.join(FIXTURES, 'mixed')], { encoding: 'utf8', timeout: 30000 });
  assert.equal(bin.status, 1);
  assert.match(bin.stdout, /Plan score: 0\.76/);
});

test('two runs give the same bytes, and the JSON holds no document text', () => {
  const argv = [path.join(FIXTURES, 'mixed'), '--json'];
  const a = quiet(argv).out;
  assert.equal(a, quiet(argv).out);
  const doc = JSON.parse(a);
  assert.equal(doc.schema, 'cheaper.plan_score/1');
  assert.ok(doc.findings.length === 4);
  for (const text of ['People find it useful', 'readonly.js', 'write nothing', 'The score is shown', FIXTURES]) {
    assert.ok(!a.includes(text), text);
  }
});

test('a one-line backtick span, a blank line in a task and a sub-heading naming its story cost nothing', () => {
  const spec = ['# S', '### User Story 1 - a', 'Given x, When y, Then z.', '#### US1 acceptance notes', 'text',
    '```npm test``` must pass.', '- **FR-001** does it', '## Success Criteria', '- **SC-001** `x` is 1'].join('\n');
  const tasks = ['# T', '- [ ] T001 [US1] change `src/a.js` for FR-001', '', '  Test: `test/a.test.js`'].join('\n');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'score-'));
  fs.writeFileSync(path.join(dir, 'spec.md'), spec);
  fs.writeFileSync(path.join(dir, 'plan.md'), '# P\n');
  fs.writeFileSync(path.join(dir, 'tasks.md'), tasks);
  const r = spawnSync(process.execPath, [path.join(__dirname, '..', 'bin', 'cheaper.js'), 'plan-score', dir, '--json'], { encoding: 'utf8' });
  const out = JSON.parse(r.stdout);
  assert.deepEqual(out.findings, []);
  assert.equal(out.counts.requirements, 1);
  fs.rmSync(dir, { recursive: true, force: true });
});
