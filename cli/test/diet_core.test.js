'use strict';
// What the two history diets share (spec 015 T002): one read pass, settings lists, two records on one file, and the
// write lock `cheaper tools` takes too. Temporary homes only.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');

const core = require('../src/diet_core');
const R = require('../src/rule_diet');

const made = [];
test.after(() => made.forEach((d) => fs.rmSync(d, { recursive: true, force: true })));
const tmp = () => { const d = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'dc-'))); made.push(d); return d; };

// A stand-in scanner that records what it was given.
function collector(wantsAll) {
  const got = [];
  return { got, scanner: {
    finished: () => false,
    needs: () => true,
    open: () => ({ wants: (l) => wantsAll || l.includes('"keep"'), record: (r) => got.push(r), end: () => {} }),
  } };
}

test('two scanners read each file once and each gets what it would get alone', () => {
  const dir = tmp();
  const list = ['a', 'b'].map((n) => {
    const file = path.join(dir, n + '.jsonl');
    fs.writeFileSync(file, '{"n":"' + n + '","keep":1}\n{"n":"' + n + '2"}\n');
    return { file, size: fs.statSync(file).size };
  });
  const alone = [collector(false), collector(true)];
  for (const a of alone) core.scan([a.scanner], list, () => false);
  const both = [collector(false), collector(true)];
  let opened = 0;
  const real = fs.openSync;
  fs.openSync = (...args) => { opened += 1; return real(...args); };
  try { core.scan(both.map((x) => x.scanner), list, () => false); } finally { fs.openSync = real; }
  assert.equal(opened, list.length);
  both.forEach((x, i) => assert.deepEqual(x.got, alone[i].got));
  assert.equal(both[0].got.length, 2);
  assert.equal(both[1].got.length, 4);
});

// A second diet that writes a nested list, with its own record beside the rule diet's.
function stubDiet(home, root) {
  const cheaperDir = path.join(home, '.cheaper');
  const p = core.basePaths({ home, cheaperDir, projectDir: root, env: {} });
  p.record = path.join(cheaperDir, 'mcp-diet.json');
  p.backups = path.join(cheaperDir, 'mcp-diet-backups');
  const list = ['permissions', 'deny'];
  const diet = {
    label: 'stub diet', lists: [list], paths: () => p,
    load: () => (fs.existsSync(p.record) ? JSON.parse(fs.readFileSync(p.record, 'utf8')) : { epoch: 0, projects: {} }),
    items: (a) => a.entries,
    retain: (a, keep) => Object.assign({}, a, { entries: a.entries.filter((x, i) => keep.has(i)) }),
    createdKeys: (a) => a.createdKeys,
    addCreated(a, keys) { a.createdKeys = [...new Set(a.createdKeys.concat(keys))]; },
    made: (file, notes) => ({ file, entries: [], createdKeys: [], createdFile: notes.createdFile, createdDir: notes.createdDir }),
    add(a, x) { a.entries.push(x); },
  };
  const on = () => {
    fs.mkdirSync(cheaperDir, { recursive: true });
    const rec = diet.load();
    const entry = rec.projects[root] || {};
    assert.equal(core.reconcile(p, diet, entry, [{ name: 'tide-tables', list, value: 'mcp__tide-tables' }], () => false), null);
    rec.projects[root] = entry;
    core.saveRecord(p, rec);
  };
  const off = () => { const rec = diet.load(); core.removeEverywhere(p, diet, rec); core.saveRecord(p, rec); };
  return { on, off, diet, p };
}

function project(original) {
  const home = tmp();
  const root = path.join(home, 'shop');
  const file = path.join(root, '.claude', 'settings.local.json');
  fs.mkdirSync(root, { recursive: true });
  if (original !== null) { fs.mkdirSync(path.dirname(file)); fs.writeFileSync(file, original); }
  const rule = path.join(home, '.claude', 'rules', 'billing-steps.md');
  fs.mkdirSync(path.dirname(rule), { recursive: true });
  fs.writeFileSync(rule, 'Run `ledger_export` then `runNightly` and `invoice.sync`.\n');
  const o = { home, env: {}, claudeDir: path.join(home, '.claude'), projectDir: root };
  const ruleOn = () => {
    fs.mkdirSync(path.join(home, '.cheaper'), { recursive: true });
    const p = R.resolvePaths(o);
    const rec = R.loadRecord(p);
    const entry = rec.projects[root] || {};
    const rules = R.loadRules(p);
    const items = rules.map((r) => ({ name: r.name, list: ['claudeMdExcludes'], value: r.file, sig: r.sig }));
    assert.equal(core.reconcile(p, R.DIET, entry, items, () => false), null);
    rec.projects[root] = entry;
    R.saveRecord(p, rec);
  };
  const ruleOff = () => { assert.equal(R.restore(o).ok, true); };
  const stub = stubDiet(home, root);
  return { root, file, ruleOn, ruleOff, stubOn: stub.on, stubOff: stub.off };
}

const ORIGINALS = [
  ['no file', null],
  ['an empty object', '{}\n'],
  ['user entries', '{\n  "permissions": {\n    "deny": [\n      "Bash(rm:*)"\n    ]\n  }\n}\n'],
  ['tabs', '{\n\t"env": {\n\t\t"A": "1"\n\t}\n}\n'],
];

for (const [name, original] of ORIGINALS) {
  for (const [firstOn, firstOff] of [['rule', 'rule'], ['rule', 'stub'], ['stub', 'rule'], ['stub', 'stub']]) {
    test('two diets, ' + name + ': ' + firstOn + ' applies first, ' + firstOff + ' restores first', () => {
      const s = project(original);
      const other = (x) => (x === 'rule' ? 'stub' : 'rule');
      s[firstOn + 'On']();
      s[other(firstOn) + 'On']();
      const both = JSON.parse(fs.readFileSync(s.file, 'utf8'));
      assert.ok(both.claudeMdExcludes.length && both.permissions.deny.includes('mcp__tide-tables'));
      s[firstOff + 'Off']();
      s[other(firstOff) + 'Off']();
      if (original === null) {
        assert.equal(fs.existsSync(s.file), false);
        assert.equal(fs.existsSync(path.dirname(s.file)), false);
      } else assert.equal(fs.readFileSync(s.file, 'utf8'), original);
    });
  }
}

test('`cheaper tools on` waits while a diet holds the write lock', async () => {
  const home = tmp();
  const root = path.join(home, 'shop');
  fs.mkdirSync(root);
  fs.mkdirSync(path.join(home, '.cheaper'));
  const release = core.tryLock(path.join(home, '.cheaper', 'rule-diet.write.lock'), 60000);
  assert.ok(release);
  const file = path.join(root, '.claude', 'settings.local.json');
  const code = 'const t=require(' + JSON.stringify(require.resolve('../src/tool_diet')) + ');'
    + 'const id=t.loadRegistry().servers.find((s)=>s.claudeCode&&s.claudeCode.kind==="enabledPlugins").id;'
    + 'const r=t.turnOn(id,{home:' + JSON.stringify(home) + ',claudeDir:' + JSON.stringify(path.join(home, '.claude'))
    + ',projectDir:' + JSON.stringify(root) + '});process.exit(r.ok?0:1)';
  const child = spawn(process.execPath, ['-e', code], { env: { ...process.env, HOME: home }, stdio: 'inherit' });
  const ended = new Promise((resolve) => child.on('exit', resolve));
  await new Promise((resolve) => setTimeout(resolve, 1000));
  assert.equal(fs.existsSync(file), false, 'nothing is written while the lock is held');
  release();
  assert.equal(await ended, 0);
  assert.ok(fs.existsSync(file));
});
