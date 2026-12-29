'use strict';
// `cheaper uninstall` and `--purge` with the MCP diet beside the rule diet (spec 015 T005). Temporary homes only.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');

const M = require('../src/mcp_diet');
const R = require('../src/rule_diet');
const { rig, DAY } = require('./mcp_diet_rig');

const BIN = path.join(__dirname, '..', 'bin', 'cheaper.js');

// Two projects with both diets applied (unless `apply` is false).
function home(apply) {
  const r = rig({ mode: 'on' });
  r.env.CHEAPER_RULE_DIET = 'on';
  r.put(path.join(r.claudeDir, 'rules', 'billing-steps.md'), '`ledger_export` `runNightly` `invoice.sync`\n');
  const projects = ['shop', 'depot'].map((name) => {
    const p = r.project(name);
    p.sessions(10);
    if (apply !== false) {
      M.sync(p.o);
      R.sync(p.o);
      const d = JSON.parse(fs.readFileSync(p.file, 'utf8'));
      assert.ok(d.disabledMcpjsonServers.length && d.claudeMdExcludes.length, 'both diets wrote');
    }
    return p;
  });
  // No `claude` on the PATH: the uninstaller must stay inside this home.
  const env = { PATH: '/usr/bin:/bin', HOME: r.home, USERPROFILE: r.home, CLAUDE_CONFIG_DIR: r.claudeDir };
  const cli = (...args) => {
    const out = spawnSync(process.execPath, [BIN, ...args], { env, cwd: r.home, encoding: 'utf8', timeout: 60000 });
    return { status: out.status, out: out.stdout + out.stderr };
  };
  return { r, projects, cli, record: path.join(r.home, '.cheaper', 'mcp-diet.json') };
}

test('uninstall of both diets restores both projects', () => {
  const h = home();
  const res = h.cli('uninstall', 'rule-diet', 'mcp-diet');
  assert.equal(res.status, 0, res.out);
  assert.match(res.out, /MCP servers load again in 2 project\(s\)/);
  assert.match(res.out, /rules load again in 2 project\(s\)/);
  for (const p of h.projects) assert.ok(!fs.existsSync(p.file));
});

test('a scoped uninstall --purge restores before it deletes the records', () => {
  const h = home();
  const res = h.cli('uninstall', 'gateway', '--purge');
  assert.match(res.out, /MCP servers load again\s+\(restored before --purge\)/);
  for (const p of h.projects) assert.ok(!fs.existsSync(p.file));
  assert.ok(!fs.existsSync(path.join(h.r.home, '.cheaper')), 'then the purge went ahead');
});

test('a file that cannot be parsed gives a red row and keeps ~/.cheaper', () => {
  const h = home();
  fs.writeFileSync(h.projects[0].file, '{ broken');
  const res = h.cli('uninstall', 'gateway', '--purge');
  assert.notEqual(res.status, 0);
  assert.match(res.out, /refusing to delete/);
  assert.ok(fs.existsSync(h.record), 'the only record survives');
  const plain = h.cli('uninstall', 'mcp-diet');
  assert.notEqual(plain.status, 0);
  assert.match(plain.out, /servers still off/);
  assert.match(plain.out, /cheaper mcp restore/);
});

test('an MCP record that cannot be read blocks the purge and is left as it is', () => {
  const h = home();
  h.r.env.CHEAPER_MCP_DIET = 'off';
  fs.writeFileSync(h.record, '{ broken');
  const res = h.cli('uninstall', 'gateway', '--purge');
  assert.match(res.out, /refusing to delete/);
  assert.match(res.out, /cheaper mcp restore/);
  assert.equal(fs.readFileSync(h.record, 'utf8'), '{ broken');
});

test('a user who never used either diet gets no new file', () => {
  const h = home(false);
  const res = h.cli('uninstall', 'mcp-diet');
  assert.equal(res.status, 0, res.out);
  assert.match(res.out, /no MCP server switched off by Cheaper/);
  assert.ok(!fs.existsSync(path.join(h.r.home, '.cheaper')));
  assert.ok(!fs.existsSync(path.join(h.projects[0].dir, '.claude')));
});
