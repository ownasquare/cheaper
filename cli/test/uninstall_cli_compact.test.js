'use strict';
// 014 FR-018a: `cheaper uninstall cli` removes the only command that can take an installed rule-compaction set back, so
// it restores the set first, and keeps the command when that fails. Temporary home, invented rule.

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const made = [];
test.after(() => made.forEach((d) => fs.rmSync(d, { recursive: true, force: true })));
const put = (f, body) => { fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, body); return f; };

// A home with a set as an install leaves it: the original excluded, the guard hooked, the record.
function world(settingsText) {
  const home = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'ucc-')));
  made.push(home);
  const claude = path.join(home, '.claude');
  const rule = put(path.join(claude, 'rules', 'billing-steps.md'), '# billing-steps\n\n- Send the invoice on day 3.\n');
  const settings = path.join(claude, 'settings.json');
  const hook = 'invented-guard-hook';
  put(settings, settingsText || JSON.stringify({ theme: 'dark', claudeMdExcludes: [rule], hooks: { SessionStart: [{ hooks: [{ type: 'command', command: hook }] }] } }, null, 2));
  const record = put(path.join(claude, 'cheaper-rules', 'manifest.json'), JSON.stringify({
    version: 1, epoch: 1, settings: { file: settings, paths: [rule], pending: [], hook, createdKeys: [], createdFile: false },
    sources: { 'rules/billing-steps': { path: rule, sha: 'x', copySha: 'x', bytes: 1, copyBytes: 1 } },
  }));
  const bin = put(path.join(home, '.cheaper', 'cli', 'bin', 'cheaper.js'), '// invented\n');
  return { home, claude, rule, settings, record, bin, hook };
}

function uninstallCli(w) {
  const src = path.join(__dirname, '..', 'src');
  const code = `require(${JSON.stringify(path.join(src, 'autostart'))}).disable = () => ({ ok: true, msg: 'autostart -> (stub)' });`
    + `require(${JSON.stringify(path.join(src, 'uninstall'))}).run(['cli']);`;
  const env = { PATH: '/usr/bin:/bin', HOME: w.home, USERPROFILE: w.home, CLAUDE_CONFIG_DIR: w.claude };
  const r = spawnSync(process.execPath, ['-e', code], { env, cwd: w.home, encoding: 'utf8', timeout: 60000 });
  return { status: r.status, out: r.stdout + r.stderr };
}

test('uninstall cli restores rule compaction first and stores no choice', () => {
  const w = world();
  const r = uninstallCli(w);
  assert.equal(r.status, 0, r.out);
  const after = JSON.parse(fs.readFileSync(w.settings, 'utf8'));
  assert.ok(!(after.claudeMdExcludes || []).includes(w.rule), r.out);
  assert.ok(!JSON.stringify(after).includes(w.hook));
  assert.equal(fs.existsSync(w.record), false);
  assert.equal(fs.existsSync(w.bin), false);
  assert.equal(fs.existsSync(path.join(w.home, '.cheaper', 'features.json')), false);
});

test('uninstall cli keeps the command while the originals are still left out', () => {
  const w = world('{ not json');
  const r = uninstallCli(w);
  assert.equal(r.status, 1, r.out);
  assert.match(r.out, /cli -> NOT removed/);
  assert.equal(fs.existsSync(w.bin), true);
  assert.equal(fs.existsSync(w.record), true);
});
