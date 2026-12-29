'use strict';
// `cheaper rules` status and reporting sync (spec 013 T001). Temporary homes only, never the real ~/.claude.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const R = require('../src/rule_diet');
const BIN = path.join(__dirname, '..', 'bin', 'cheaper.js');
const DAY = 86400000;
const made = [];
test.after(() => made.forEach((d) => fs.rmSync(d, { recursive: true, force: true })));

const BILLING = 'Run `ledger_export` then `runNightly` and `invoice.sync`.\n';
const TONE = '```\ntone_check --draft-pass\nplainWords\n```\n';

const user = (content, extra) => Object.assign({ type: 'user', message: { role: 'user', content } }, extra || {});
const say = (content) => ({ type: 'assistant', message: { role: 'assistant', content } });
const text = (t) => say([{ type: 'text', text: t }]);
const tool = (input) => say([{ type: 'tool_use', id: 't1', name: 'Bash', input }]);

// A home with rules, a project (no repository) and its transcript folder. `session(i)` is i days old.
function rig(rules, over) {
  const home = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'rd-')));
  made.push(home);
  const claudeDir = path.join(home, '.claude');
  const project = path.join(home, 'shop');
  fs.mkdirSync(path.join(claudeDir, 'rules'), { recursive: true });
  fs.mkdirSync(project);
  const rule = (name, body) => {
    const f = path.join(claudeDir, 'rules', name + '.md');
    fs.mkdirSync(path.dirname(f), { recursive: true });
    fs.writeFileSync(f, body);
  };
  for (const [name, body] of Object.entries(rules || { 'billing-steps': BILLING, 'tone-notes': TONE })) rule(name, body);
  const folder = (suffix) => path.join(claudeDir, 'projects', R.encode(project) + (suffix || ''));
  const write = (file, records, age) => {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, records.map((r) => (typeof r === 'string' ? r : JSON.stringify(r))).join('\n') + '\n');
    const at = new Date(Date.now() - (age || 0) * DAY);
    fs.utimesSync(file, at, at);
    return file;
  };
  const session = (i, records, suffix) => write(path.join(folder(suffix), 's' + i + '.jsonl'), records || [text('hello')], i);
  const sessions = (n) => { for (let i = 0; i < n; i++) session(i); };
  const env = { CHEAPER_RULE_DIET: 'shadow' };
  const o = Object.assign({ home, claudeDir, projectDir: project, env, now: Date.now() + 8 * DAY }, over || {});
  return { home, claudeDir, project, rule, folder, write, session, sessions, o };
}
const verdicts = (report) => Object.fromEntries(report.rules.map((r) => [r.name, r.verdict]));
const one = (report, name) => verdicts(report)[name];

test('a rule the history shows no sign of is a candidate, and one with a sign is used', () => {
  const r = rig();
  r.sessions(10);
  r.session(3, [text('ran ledger_export')]);
  assert.deepEqual(verdicts(R.sync(r.o)), { 'billing-steps': 'used', 'tone-notes': 'candidate' });
  assert.deepEqual(verdicts(R.status(r.o)), { 'billing-steps': 'used', 'tone-notes': 'candidate' });
});

test('rule text planted in an attachment, a tool result, a reminder, a compact summary or meta text is not a sign', () => {
  const r = rig();
  r.sessions(10);
  r.session(1, [
    // `detail.type` gets the line past the quick text filter, so the record's own type has to reject it.
    { type: 'attachment', attachment: { type: 'nested_memory', content: BILLING }, detail: { type: 'user' } },
    user([{ type: 'tool_result', tool_use_id: 't1', content: BILLING }]),
    user([{ type: 'text', text: 'ok' }, { type: 'tool_result', tool_use_id: 't1', content: BILLING }]),
    user('hi', { toolUseResult: { stdout: BILLING } }),
    user('typed <system-reminder>' + BILLING + '</system-reminder> words'),
    user(BILLING, { isCompactSummary: true }),
    user(BILLING, { isMeta: true }),
    user(BILLING, { origin: { kind: 'peer' } }),
    '{"type":"assistant", broken ledger_export',
  ]);
  assert.equal(one(R.sync(r.o), 'billing-steps'), 'candidate');
});

for (const [name, record, sub] of [
  ['typed text', user('please run ledger_export'), false],
  ['typed text with a human origin', user([{ type: 'text', text: 'ledger_export' }], { origin: { kind: 'human' } }), false],
  ['assistant text', text('I used LEDGER_EXPORT'), false],
  ['a nested string in a tool input', tool({ edits: [{ old: 'x', new: 'call runNightly()' }] }), false],
  ["a subagent's tool input", tool({ command: 'invoice.sync' }), true],
]) {
  test('a sign of use: ' + name, () => {
    const r = rig();
    r.sessions(10);
    if (sub) r.write(path.join(r.folder(), 's1', 'subagents', 'agent-a.jsonl'), [record], 1);
    else r.session(1, [record]);
    assert.equal(one(R.sync(r.o), 'billing-steps'), 'used');
  });
}

test("a subagent's typed text is not a sign", () => {
  const r = rig();
  r.sessions(10);
  r.write(path.join(r.folder(), 's1', 'subagents', 'agent-a.jsonl'), [user('ledger_export')], 1);
  assert.equal(one(R.sync(r.o), 'billing-steps'), 'candidate');
});

test('protected, kept, on demand, cannot judge, the shared identifier and the file name', () => {
  const r = rig({
    'security-basics': BILLING,
    'held-rule': '---\ncheaper: keep\n---\n' + BILLING,
    'on-demand': '---\npaths:\n  - "src/**"\n---\n' + BILLING,
    'two-signals': 'only `alpha_one` and `beta_two`, and plain `short`\n',
    'kept-by-hand': '`kept_alpha` `kept_beta` `kept_gamma`\n',
    'common-a': '`shared_word` `a_one` `a_two2`\n',
    'common-b': '`shared_word` `b_one` `b_two2`\n',
    'common-c': '`shared_word` `c_one1` `c_two2`\n',
    'deep/nightly-notes': '`night_one` `night_two` `night_three`\n',
  });
  r.sessions(10);
  r.session(2, [text('see the nightly-notes file and shared_word')]);
  fs.mkdirSync(path.join(r.home, '.cheaper'));
  fs.writeFileSync(path.join(r.home, '.cheaper', 'rule-diet.json'), JSON.stringify({ version: 1, keep: ['kept-by-hand'] }));
  assert.deepEqual(verdicts(R.sync(r.o)), {
    'security-basics': 'protected', 'held-rule': 'protected', 'on-demand': 'loads on demand', 'two-signals': 'cannot judge',
    'kept-by-hand': 'kept', 'common-a': 'cannot judge', 'common-b': 'cannot judge', 'common-c': 'cannot judge',
    'deep/nightly-notes': 'used',
  });
});

test('10 sessions spanning 7 days are needed', () => {
  for (const [ages, want] of [
    [[0, 1, 2, 3, 4, 5, 6, 7, 8], 'not enough history'],          // 9 sessions
    [[0, 1, 2, 3, 4, 5, 6, 6, 6, 6], 'not enough history'],       // 10 sessions over 6 days
    [[0, 1, 2, 3, 4, 5, 6, 7, 7, 7], 'candidate'],                // 10 sessions over 7 days
  ]) {
    const r = rig();
    ages.forEach((age, i) => r.write(path.join(r.folder(), 's' + i + '.jsonl'), [text('hello')], age));
    assert.equal(one(R.sync(r.o), 'billing-steps'), want, ages.join());
  }
});

test('a rule known for less than 7 days is too new', () => {
  const r = rig();
  r.sessions(10);
  assert.equal(one(R.sync(Object.assign({}, r.o, { now: Date.now() + 6 * DAY })), 'billing-steps'), 'too new');
  assert.equal(one(R.sync(Object.assign({}, r.o, { now: Date.now() + 7 * DAY + 60000 })), 'billing-steps'), 'candidate');
  // The first day it was seen survives a rewrite of the rules folder.
  const rec = R.loadRecord(R.resolvePaths(r.o));
  assert.equal(rec.firstSeen['billing-steps'], new Date(Date.now() + 6 * DAY).toISOString().slice(0, 10));
});

test("a sibling project's folder is evidence but its sessions are not counted", () => {
  const r = rig();
  for (let i = 0; i < 9; i++) r.session(i);
  for (let i = 9; i < 14; i++) r.session(i, [text('hello')], '-other');
  assert.equal(one(R.sync(r.o), 'billing-steps'), 'not enough history');
  r.session(20, [text('ledger_export')], '-other');
  assert.equal(one(R.sync(r.o), 'billing-steps'), 'used');
});

test('a worktree folder is counted, and an old transcript is not read', () => {
  const r = rig();
  for (let i = 0; i < 10; i++) r.session(i, [text('hello')], '--claude-worktrees-lane');
  r.session(40, [text('ledger_export')]);
  assert.equal(one(R.sync(r.o), 'billing-steps'), 'candidate');
});

test('a scan cut short makes no candidate but keeps a rule with a sign, and the next run finishes', () => {
  const r = rig();
  r.sessions(10);
  r.session(0, [text('ledger_export')]);
  let n = 0;
  const cut = R.sync(Object.assign({}, r.o, { clock: () => n++, limitMs: 3 }));
  assert.deepEqual(verdicts(cut), { 'billing-steps': 'used', 'tone-notes': 'still reading' });
  assert.ok(cut.history.readShare < 1);
  const done = R.sync(r.o);
  assert.deepEqual(verdicts(done), { 'billing-steps': 'used', 'tone-notes': 'candidate' });
});

test('a grown transcript is read again', () => {
  const r = rig();
  r.sessions(10);
  assert.equal(one(R.sync(r.o), 'billing-steps'), 'candidate');
  const f = path.join(r.folder(), 's2.jsonl');
  const at = fs.statSync(f).mtime;
  fs.appendFileSync(f, JSON.stringify(text('ledger_export')) + '\n');
  fs.utimesSync(f, at, at);
  assert.equal(one(R.status(r.o), 'billing-steps'), 'still reading');
  assert.equal(one(R.sync(r.o), 'billing-steps'), 'used');
});

test('a changed rule is judged again only after all transcripts are read again', () => {
  const r = rig();
  r.sessions(10);
  R.sync(r.o);
  r.rule('billing-steps', '`fresh_one` `fresh_two` `fresh_three`\n');
  assert.deepEqual(verdicts(R.status(r.o)), { 'billing-steps': 'still reading', 'tone-notes': 'candidate' });
  assert.equal(one(R.sync(r.o), 'billing-steps'), 'candidate');
});

test('off scans and writes nothing', () => {
  const r = rig(undefined, { env: {} });
  r.sessions(10);
  assert.equal(R.sync(r.o).skipped, 'off');
  assert.equal(one(R.status(r.o), 'billing-steps'), 'not checked');
  assert.ok(!fs.existsSync(path.join(r.home, '.cheaper')));
});

test('nothing stored holds a prompt, a transcript path or a signal', () => {
  const r = rig();
  r.sessions(10);
  r.session(1, [user('zebra-phrase please run ledger_export')]);
  R.sync(r.o);
  const dir = path.join(r.home, '.cheaper');
  const names = fs.readdirSync(dir);
  assert.ok(names.includes('rule-diet.json') && names.includes('rule-diet-scan.json'), names.join());
  for (const n of names) {
    const body = fs.readFileSync(path.join(dir, n), 'utf8').toLowerCase();
    for (const bad of ['zebra-phrase', '.jsonl', 'ledger_export', 'runnightly', 'tone_check']) assert.ok(!body.includes(bad), n + ' holds ' + bad);
  }
});

test('cheaper rules status prints a verdict and a labelled estimate for each rule, and changes no settings', () => {
  const r = rig();
  r.sessions(10);
  const env = { PATH: process.env.PATH, HOME: r.home, USERPROFILE: r.home, CLAUDE_CONFIG_DIR: r.claudeDir, CHEAPER_RULE_DIET: 'shadow' };
  const run = (...args) => spawnSync(process.execPath, [BIN, 'rules', ...args, '--project', r.project], { env, encoding: 'utf8', timeout: 60000 });
  assert.equal(run('sync').status, 0);
  const out = run('status');
  assert.equal(out.status, 0);
  assert.match(out.stdout, /billing-steps\s+too new\s+.*tokens \(estimate\)/);
  assert.equal(JSON.parse(run('status', '--json').stdout).tokens.estimate, true);
  assert.ok(!fs.existsSync(path.join(r.project, '.claude')));
});
