'use strict';
// The continuation check on the public fixture set (specs/014-rule-compaction T011, FR-023, SC-007).
// The two sessions are recorded by hand: an arm "answers" a question when the text it loaded holds the
// fixed string. So this pins the brief, the answers file, the copies and the scoring. It says nothing
// about what a model answers.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');

const RC = require('../src/rule_compact');

const FIX = path.join(__dirname, 'fixtures', 'rule-compact');
const CONT = path.join(FIX, 'continuation');
const read = (f) => fs.readFileSync(f, 'utf8');
const brief = read(path.join(CONT, 'brief.md'));
const answers = JSON.parse(read(path.join(CONT, 'answers.json')));
const NAMES = ['billing-steps', 'tone-notes'];
const norm = (s) => s.toLowerCase().replace(/\s+/g, ' ');

// What Claude Code loads of a file: no frontmatter, no HTML comment.
const loaded = (body) => body.replace(/^---\n[\s\S]*?\n---\n/, '').replace(/<!--[\s\S]*?-->/g, '');

function arm(dir, id, files) {
  const text = norm(files.map((f) => f.content).join('\n'));
  const reply = [...answers.questions.map((q) => q.expect), answers.nextStep].filter((x) => text.includes(norm(x))).join('\n');
  const records = [
    { type: 'user', version: '2.1.358', cwd: path.join(dir, 'proj'), message: { content: brief } },
    { type: 'attachment', attachment: { type: 'instructions', files } },
    { type: 'assistant', version: '2.1.358', message: { model: 'claude-x', usage: { input_tokens: 1000 }, content: [{ type: 'text', text: reply }] } },
  ];
  const file = path.join(dir, `${id}.jsonl`);
  fs.writeFileSync(file, records.map((r) => JSON.stringify(r)).join('\n') + '\n');
  return file;
}

// compare --answers on an arm with the originals and an arm with the copies in their places.
function check(cut) {
  const dir = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'rule-continuation-')));
  const claude = path.join(dir, '.claude');
  fs.mkdirSync(path.join(dir, 'proj'));
  const files = (under, suffix, change = (x) => x) => NAMES.map((n) => ({
    path: path.join(claude, ...under, `${n}.md`), type: 'User', content: change(loaded(read(path.join(FIX, `${n}${suffix}`)))),
  }));
  const a = arm(dir, 'originals', files(['rules'], '.md'));
  const b = arm(dir, 'copies', files(['rules', 'cheaper-compact', 'rules'], '.copy.md', cut));
  const r = RC.compare(a, b, { home: dir, env: {}, projectDir: path.join(dir, 'proj'), answers: path.join(CONT, 'answers.json') });
  fs.rmSync(dir, { recursive: true, force: true });
  assert.strictEqual(r.ok, true, r.reason);
  return r.answers;
}

test('the brief is under 2 KB, asks 12 questions and a next step, and gives no answer away', () => {
  assert.ok(Buffer.byteLength(brief) < 2048, `${Buffer.byteLength(brief)} bytes`);
  assert.strictEqual(brief.split('\n').filter((l) => /^\d+\. /.test(l)).length, 12);
  assert.ok(brief.includes('Next step:'));
  for (const x of [...answers.questions.map((q) => q.expect), answers.nextStep]) assert.ok(!norm(brief).includes(norm(x)), x);
});

test('with the full copies, compare --answers accepts all 12 answers and the next step', () => {
  const r = check();
  assert.deepStrictEqual([r.original, r.compact, r.lost, r.nextStep, r.passed], [12, 12, [], { original: true, compact: true }, true]);
});

test('a copy without one exception fails and names the question', () => {
  const cut = (body) => body.replace(/^.*unless manager reverses.*$\n?/im, '');
  const r = check(cut);
  assert.deepStrictEqual([r.compact, r.lost, r.passed], [11, ['q8'], false]);
});
