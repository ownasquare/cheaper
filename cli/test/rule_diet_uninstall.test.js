'use strict';
// `cheaper uninstall` and `--purge` with the rule diet (spec 013 T003). Temporary homes only.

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

// A home with one invented rule; `projects` each have ten sessions that show no sign of it.
function rig(projects, apply) {
  const home = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'rdu-')));
  made.push(home);
  const claudeDir = path.join(home, '.claude');
  fs.mkdirSync(path.join(claudeDir, 'rules'), { recursive: true });
  fs.writeFileSync(path.join(claudeDir, 'rules', 'billing-steps.md'), '`ledger_export` `runNightly` `invoice.sync`\n');
  const out = (projects || []).map((name) => {
    const dir = path.join(home, name);
    fs.mkdirSync(dir);
    const sessions = path.join(claudeDir, 'projects', R.encode(dir));
    fs.mkdirSync(sessions, { recursive: true });
    for (let i = 0; i < 10; i++) {
      const f = path.join(sessions, 's' + i + '.jsonl');
      fs.writeFileSync(f, JSON.stringify({ type: 'assistant', message: { content: [{ type: 'text', text: 'hello' }] } }) + '\n');
      const at = new Date(Date.now() - i * DAY);
      fs.utimesSync(f, at, at);
    }
    const o = { home, claudeDir, projectDir: dir, env: { CHEAPER_RULE_DIET: 'on' }, now: Date.now() + 8 * DAY };
    const file = path.join(dir, '.claude', 'settings.local.json');
    if (apply !== false) { R.sync(o); assert.ok(fs.existsSync(file), 'the exclusion was written'); }
    return { dir, file };
  });
  // No `claude` on the PATH: the uninstaller must stay inside this home.
  const env = { PATH: '/usr/bin:/bin', HOME: home, USERPROFILE: home, CLAUDE_CONFIG_DIR: claudeDir };
  const cli = (...args) => {
    const r = spawnSync(process.execPath, [BIN, ...args], { env, cwd: home, encoding: 'utf8', timeout: 60000 });
    return { status: r.status, out: r.stdout + r.stderr };
  };
  return { home, projects: out, cli, record: path.join(home, '.cheaper', 'rule-diet.json') };
}

test('uninstall restores every project', () => {
  const r = rig(['shop', 'depot']);
  const res = r.cli('uninstall', 'rule-diet');
  assert.equal(res.status, 0, res.out);
  assert.match(res.out, /rules load again in 2 project\(s\)/);
  for (const p of r.projects) assert.ok(!fs.existsSync(p.file));
});

test('a scoped uninstall --purge restores before it deletes the record', () => {
  const r = rig(['shop']);
  const res = r.cli('uninstall', 'gateway', '--purge');
  assert.match(res.out, /restored before --purge/);
  assert.ok(!fs.existsSync(r.projects[0].file));
  assert.ok(!fs.existsSync(path.join(r.home, '.cheaper')), 'then the purge went ahead');
});

test('a file that cannot be parsed gives a red row and keeps ~/.cheaper', () => {
  const r = rig(['shop']);
  fs.writeFileSync(r.projects[0].file, '{ broken');
  const res = r.cli('uninstall', 'gateway', '--purge');
  assert.notEqual(res.status, 0);
  assert.match(res.out, /refusing to delete/);
  assert.match(res.out, /cheaper rules restore/);
  assert.ok(fs.existsSync(r.record), 'the only record survives');
  const plain = r.cli('uninstall', 'rule-diet');
  assert.notEqual(plain.status, 0);
  assert.match(plain.out, /rules still excluded/);
});

test('a record that cannot be read is kept by a purge', () => {
  const r = rig(['shop']);
  fs.writeFileSync(r.record, '{ broken');
  const res = r.cli('uninstall', 'gateway', '--purge');
  assert.match(res.out, /refusing to delete/);
  assert.equal(fs.readFileSync(r.record, 'utf8'), '{ broken');
});

test('a user who never used the rule diet gets no new file', () => {
  const r = rig(['shop'], false);
  const res = r.cli('uninstall', 'rule-diet');
  assert.equal(res.status, 0, res.out);
  assert.match(res.out, /no rule excluded by Cheaper/);
  assert.ok(!fs.existsSync(path.join(r.home, '.cheaper')));
  assert.ok(!fs.existsSync(path.join(r.projects[0].dir, '.claude')));
});
