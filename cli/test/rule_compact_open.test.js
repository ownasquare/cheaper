'use strict';
// 014, points left open after the two reviews: M17, M19, M21. Temporary home, invented rules, a stand-in `claude`.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');

const RC = require('../src/rule_compact');
const WATCH = require('../src/rule_watch');
const L = require('../src/rule_ledger');
const stores = require('../src/stores');
const { world, read, put, cleanup } = require('./helpers/rule_models');

test.after(cleanup);

const DAY = 24 * 3600 * 1000;

test('a work folder goes as a whole, judged by its newest file (M21)', () => {
  const w = world([]);
  const now = Date.now();
  const aged = (folder, name, days) => {
    const f = put(path.join(w.dir, folder, name), 'invented\n');
    const at = new Date(now - days * DAY);
    fs.utimesSync(f, at, at);
    return f;
  };
  const used = [aged('20260101-aaaaaa', 'source.md', 20), aged('20260101-aaaaaa', 'meta.json', 20), aged('20260101-aaaaaa', 'judgement.json', 1)];
  const left = [aged('20260102-bbbbbb', 'source.md', 20), aged('20260102-bbbbbb', 'meta.json', 15)];
  const roots = { cheaper: path.join(w.home, '.cheaper'), claude_config: w.claude, hook_state: null };
  const got = stores.prune('rule_compact_work', now, { roots, env: {} });
  assert.deepStrictEqual(got.removed.sort(), left.sort());
  assert.ok(used.every((f) => fs.existsSync(f)), 'a folder in use keeps its old files');
});

// A loaded set, then a feature store that cannot be read: the originals come back, the choice cannot be kept.
async function setWithBadStore() {
  const w = world();
  await WATCH.sync({ ...w.o, auto: true });
  assert.strictEqual(w.installed().length, 2);
  put(w.features, 'not json');
  return w;
}

test('`off` says that the choice could not be stored, and fails (M19)', async (t) => {
  const w = await setWithBadStore();
  const lines = [];
  t.mock.method(console, 'log', (...a) => lines.push(a.join(' ')));
  const before = process.exitCode;
  RC.run(['off'], w.o);
  const code = process.exitCode;
  process.exitCode = before;
  t.mock.restoreAll();
  assert.strictEqual(code, 1);
  assert.match(lines.join('\n'), /features\.json cannot be read, so the choice cannot be stored/);
  assert.ok(!(JSON.parse(read(w.settings)).claudeMdExcludes || []).length, 'the originals load again');
  assert.strictEqual(read(w.features), 'not json');
});

test('`uninstall rule-compact` says that the choice could not be stored (M19)', async () => {
  const w = await setWithBadStore();
  const src = path.join(__dirname, '..', 'src');
  const code = `require(${JSON.stringify(path.join(src, 'autostart'))}).disable = () => ({ ok: true, msg: 'autostart -> (stub)' });`
    + `require(${JSON.stringify(path.join(src, 'uninstall'))}).run(['rule-compact']);`;
  const env = { PATH: '/usr/bin:/bin', HOME: w.home, USERPROFILE: w.home, CLAUDE_CONFIG_DIR: w.claude };
  const r = spawnSync(process.execPath, ['-e', code], { env, cwd: w.home, encoding: 'utf8', timeout: 60000 });
  assert.match(r.stdout + r.stderr, /2 original\(s\) load again.*NOT stored as off: .*features\.json cannot be read/);
});

const GROWN = {
  'gains an import': (w, text) => { put(path.join(w.claude, 'notes.txt'), 'invented\n'); return `${text}\nSee @../notes.txt\n`; },
  'passes 256 KB': (w, text) => `${text}${'a'.repeat(256 * 1024)}\n`,
};

for (const [how, change] of Object.entries(GROWN)) {
  test(`a loaded source that ${how} leaves the set: its original loads again, alone (M17)`, async () => {
    const w = world();
    await WATCH.sync({ ...w.o, auto: true });
    const file = w.files['billing-steps'];
    const text = change(w, read(file));
    put(file, text);
    w.t.now += 2 * 3600 * 1000;
    await WATCH.sync({ ...w.o, auto: true, noBuild: true });
    assert.deepStrictEqual(w.installed(), ['rules/tone-notes']);
    assert.deepStrictEqual(JSON.parse(read(w.settings)).claudeMdExcludes, [w.files['tone-notes']]);
    assert.ok(!fs.existsSync(w.place('billing-steps')), 'no second text beside the original');
    assert.strictEqual(read(file), text);
  });
}

// One compacted line, checked against its source; the first copy line names the linked document.
function codes(sourceLine, copyLine) {
  const source = `# billing-steps\n${sourceLine}\n`;
  const copy = `Full wording: /invented/billing-steps.md\n# billing-steps\n${copyLine}\n`;
  const entries = [{ from: 1, to: 1, how: 'verbatim', at: [2, 2] }, { from: 2, to: 2, how: 'compacted', at: [3, 3] }];
  const ledger = { source: { sha: L.sha(source) }, copy: { sha: L.sha(copy) }, entries };
  return L.check({ source, copy, ledger }).findings.map((f) => f.code);
}

test('a variable name added in plain text is a finding; one the source holds is not (FR-008)', () => {
  const line = 'Send the invoice with the INVOICE_TOKEN value from HOME.';
  for (const added of ['Send the invoice with INVOICE_TOKEN and BILLING_KEY from HOME.', 'Send the invoice with INVOICE_TOKEN from $BILLING.',
    'Send the invoice with INVOICE_TOKEN from ${BILLING_DIR}.']) assert.deepStrictEqual(codes(line, added), ['variable_invented'], added);
  for (const honest of ['Send invoice with INVOICE_TOKEN from HOME.', 'Send invoice with $INVOICE_TOKEN from ${HOME}.']) {
    assert.deepStrictEqual(codes(line, honest), [], honest);
  }
  // A line that did not change raises nothing, however the name is written.
  for (const same of ['Use process.env.FOO_BAR now.', 'Read `docs/FOO_BAR.md` first.', 'Pass a-FOO_BAR and MY.FOO_BAR=1 to $FOO_BAR/x.']) {
    assert.deepStrictEqual(codes(same, same), [], same);
  }
});

test('`status` says that an installed source is swapped, also before a session has recorded what loaded', async () => {
  const w = world();
  await WATCH.sync({ ...w.o, auto: true });
  w.rule('shed-rota');
  const out = RC.renderStatus(RC.status(w.o));
  const line = (name) => out.split('\n').find((l) => l.includes(`${name}.md  `));
  assert.match(line('billing-steps'), /swapped: a copy of it is installed/);
  assert.match(line('shed-rota'), /can be swapped/);
});
