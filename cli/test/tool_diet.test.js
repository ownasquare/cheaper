'use strict';
// `cheaper tools`: the host side of the tool diet. Every test runs against a temporary home, never the
// real ~/.claude (that file is every session's configuration). Each safety rule has its own test.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const T = require('../src/tool_diet');
const BIN = path.join(__dirname, '..', 'bin', 'cheaper.js');
const CD = 'chrome-devtools-mcp@claude-plugins-official';

function rig(settings, opts) {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'td-'));
  fs.mkdirSync(path.join(home, '.claude'), { recursive: true });
  const file = path.join(home, '.claude', 'settings.json');
  if (settings !== undefined) fs.writeFileSync(file, typeof settings === 'string' ? settings : JSON.stringify(settings, null, 2) + '\n', { mode: 0o644 });
  const project = path.join(home, 'proj');
  fs.mkdirSync(project);
  return Object.assign({
    home, file, project,
    o: Object.assign({ home, claudeDir: path.join(home, '.claude'), projectDir: project, env: {}, countProcesses: () => 0 }, opts || {}),
  });
}
const read = (f) => JSON.parse(fs.readFileSync(f, 'utf8'));

test('the registry both halves read names the heavy servers and the app-managed ones', () => {
  const reg = T.loadRegistry();
  assert.equal(reg.error, null);
  assert.deepEqual(reg.servers.map((s) => s.id).sort(), ['chrome-devtools', 'desktop-commander-extension', 'desktop-commander-plugin']);
  assert.ok(reg.servers.every((s) => s.mbPerSession === null || s.mbPerSession >= reg.thresholdMb));
  const ext = reg.servers.find((s) => s.id === 'desktop-commander-extension');
  assert.equal(ext.mbPerSession, null, 'an unmeasured server carries no memory figure, not a copied one');
  assert.notDeepEqual(ext.patterns, reg.servers.find((s) => s.id === 'desktop-commander-plugin').patterns);
  const kinds = Object.fromEntries(reg.servers.map((s) => [s.id, s.claudeCode.kind]));
  assert.deepEqual(kinds, { 'chrome-devtools': 'enabledPlugins', 'desktop-commander-plugin': 'app-managed', 'desktop-commander-extension': 'app-managed' });
  assert.equal(T.loadRegistry('/nonexistent/x.json').servers.length, 0, 'a missing registry is no servers, not a crash');
});

test('apply switches only the heavy enabledPlugins key off and keeps every other key, the order and the indent', () => {
  const r = rig({ model: 'x', enabledPlugins: { 'a@m': true, [CD]: true, 'playwright@m': true }, hooks: { Stop: [] } });
  const res = T.apply(r.o);
  assert.deepEqual(res.changes.map((c) => c.id), ['chrome-devtools']);
  const s = read(r.file);
  assert.deepEqual(s.enabledPlugins, { 'a@m': true, [CD]: false, 'playwright@m': true });
  assert.deepEqual(Object.keys(s), ['model', 'enabledPlugins', 'hooks']);
  assert.match(fs.readFileSync(r.file, 'utf8'), /^\{\n  "model"/, 'two-space indent kept');
  if (process.platform !== 'win32') assert.equal(fs.statSync(r.file).mode & 0o777, 0o644, 'file mode kept');
});

test('a tab-indented settings file stays tab-indented', () => {
  const r = rig('{\n\t"enabledPlugins": {\n\t\t"' + CD + '": true\n\t}\n}\n');
  T.apply(r.o);
  assert.match(fs.readFileSync(r.file, 'utf8'), /^\{\n\t"enabledPlugins"/);
});

test('the original is copied to a backup before the first write, with the prior value recorded', () => {
  const r = rig({ enabledPlugins: { [CD]: true } });
  const before = fs.readFileSync(r.file, 'utf8');
  const res = T.apply(r.o);
  assert.equal(fs.readFileSync(res.backup, 'utf8'), before);
  if (process.platform !== 'win32') assert.equal(fs.statSync(res.backup).mode & 0o777, 0o600);
  const st = read(path.join(r.home, '.cheaper', 'tool-diet.json'));
  assert.deepEqual(st.applied.map((a) => [a.key, a.prior, a.file]), [[CD, true, r.file]]);
});

test('apply is idempotent and a dry run writes nothing', () => {
  const r = rig({ enabledPlugins: { [CD]: true } });
  const before = fs.readFileSync(r.file, 'utf8');
  const dry = T.apply(Object.assign({ dryRun: true }, r.o));
  assert.equal(dry.changes.length, 1);
  assert.equal(fs.readFileSync(r.file, 'utf8'), before);
  assert.ok(!fs.existsSync(path.join(r.home, '.cheaper')), 'a dry run creates no state');
  T.apply(r.o);
  const once = fs.readFileSync(r.file, 'utf8');
  assert.equal(T.apply(r.o).changes.length, 0);
  assert.equal(fs.readFileSync(r.file, 'utf8'), once);
});

test('a server already off, or not listed at all, is left alone and nothing is written', () => {
  for (const ep of [{ [CD]: false }, {}, { 'other@m': true }]) {
    const r = rig({ enabledPlugins: ep });
    const before = fs.readFileSync(r.file, 'utf8');
    const res = T.apply(r.o);
    assert.equal(res.changes.length, 0);
    assert.equal(fs.readFileSync(r.file, 'utf8'), before);
    assert.ok(!fs.existsSync(path.join(r.home, '.cheaper', 'tool-diet-backups')));
  }
});

test('a settings file that is not valid JSON, or has no file at all, is reported and left exactly as it was', () => {
  const bad = rig('{ "enabledPlugins": { oops');
  const before = fs.readFileSync(bad.file, 'utf8');
  const res = T.apply(bad.o);
  assert.equal(res.ok, false);
  assert.match(res.error, /not valid JSON/);
  assert.equal(fs.readFileSync(bad.file, 'utf8'), before);
  const none = rig(undefined);
  const r2 = T.apply(none.o);
  assert.equal(r2.ok, true);
  assert.equal(r2.skipped, 'no-settings-file');
  assert.ok(!fs.existsSync(none.file), 'it never creates the user settings file');
});

test('desktop-app-managed servers are never written: apply touches no key for them and on says where the switch is', () => {
  const r = rig({ enabledPlugins: { 'desktop-commander@knowledge-work-plugins': true } });
  const before = fs.readFileSync(r.file, 'utf8');
  T.apply(r.o);
  assert.equal(fs.readFileSync(r.file, 'utf8'), before, 'the account-synced plugin key is not edited');
  const on = T.turnOn('desktop-commander-plugin', r.o);
  assert.equal(on.ok, false);
  assert.equal(on.appManaged, true);
  assert.match(on.how, /Claude desktop app/);
  assert.ok(!fs.existsSync(path.join(r.project, '.claude')), 'nothing was written to the project either');
  const st = T.status(r.o).servers.find((s) => s.id === 'desktop-commander-plugin');
  assert.equal(st.state, 'app-managed');
  assert.match(st.how, /Claude desktop app/);
});

test('restore puts the prior value back exactly, including a key that was absent', () => {
  const r = rig({ enabledPlugins: { [CD]: true } });
  const original = fs.readFileSync(r.file, 'utf8');
  T.apply(r.o);
  assert.notEqual(fs.readFileSync(r.file, 'utf8'), original);
  const res = T.restore(r.o);
  assert.deepEqual(res.results.map((x) => x.action), ['restored']);
  assert.equal(fs.readFileSync(r.file, 'utf8'), original, 'byte for byte');
  assert.deepEqual(read(path.join(r.home, '.cheaper', 'tool-diet.json')).applied, []);
});

test('restore never overwrites a value the user changed after Cheaper wrote it', () => {
  const r = rig({ enabledPlugins: { [CD]: true } });
  T.apply(r.o);
  const s = read(r.file);
  s.enabledPlugins[CD] = 'later-by-hand';
  fs.writeFileSync(r.file, JSON.stringify(s, null, 2) + '\n');
  const res = T.restore(r.o);
  assert.equal(res.results[0].action, 'left-alone');
  assert.equal(read(r.file).enabledPlugins[CD], 'later-by-hand');
});

test('opt-out restores what Cheaper switched off and keeps apply from running again; opt-in lifts it', () => {
  const r = rig({ enabledPlugins: { [CD]: true } });
  T.apply(r.o);
  const res = T.setOptOut(r.o, true);
  assert.equal(res.optOut, true);
  assert.equal(read(r.file).enabledPlugins[CD], true);
  const again = T.apply(r.o);
  assert.equal(again.skipped, 'opt-out');
  assert.equal(read(r.file).enabledPlugins[CD], true);
  assert.equal(T.status(r.o).enabled, false);
  T.setOptOut(r.o, false);
  assert.equal(T.apply(r.o).changes.length, 1);
});

test('CHEAPER_TOOL_DIET=off is honoured by apply and shown by status, and wins without any state file', () => {
  const r = rig({ enabledPlugins: { [CD]: true } });
  const o = Object.assign({}, r.o, { env: { CHEAPER_TOOL_DIET: 'OFF' } });
  assert.equal(T.apply(o).skipped, 'CHEAPER_TOOL_DIET');
  assert.equal(read(r.file).enabledPlugins[CD], true);
  const st = T.status(o);
  assert.equal(st.enabled, false);
  assert.equal(st.disabledBy, 'CHEAPER_TOOL_DIET');
  assert.equal(T.envOff({ CHEAPER_TOOL_DIET: 'on' }), false);
  assert.equal(T.envOff({}), false);
});

test('status reports what is off by Cheaper, the measured per-session memory and the live process count, and says the memory is the registry figure', () => {
  const r = rig({ enabledPlugins: { [CD]: true } });
  T.apply(r.o);
  const st = T.status(Object.assign({}, r.o, { countProcesses: () => 7 }));
  const cd = st.servers.find((s) => s.id === 'chrome-devtools');
  assert.equal(cd.state, 'off');
  assert.equal(cd.byCheaper, true);
  assert.equal(cd.processes, 7);
  assert.equal(st.savedMbPerNewSession, 153, 'only what Cheaper itself switched off is claimed, at the measured median');
  assert.match(st.note, /not read from this machine now/);
  const unknown = T.status(Object.assign({}, r.o, { countProcesses: () => null }));
  assert.equal(unknown.servers[0].processes, null, 'unknown stays unknown');
  assert.match(T.render(unknown), /processes: unknown/);
});

test('a server that was already off before Cheaper is not claimed as a saving', () => {
  const r = rig({ enabledPlugins: { [CD]: false } });
  T.apply(r.o);
  const st = T.status(r.o);
  assert.equal(st.servers.find((s) => s.id === 'chrome-devtools').byCheaper, false);
  assert.equal(st.savedMbPerNewSession, 0);
});

test('on writes one key into the project-local settings only, off puts it back and removes a file Cheaper created', () => {
  const r = rig({ enabledPlugins: { [CD]: false } });
  const userBefore = fs.readFileSync(r.file, 'utf8');
  const on = T.turnOn('chrome-devtools', r.o);
  assert.equal(on.ok, true);
  const local = path.join(r.project, '.claude', 'settings.local.json');
  assert.deepEqual(read(local), { enabledPlugins: { [CD]: true } });
  if (process.platform !== 'win32') assert.equal(fs.statSync(local).mode & 0o777, 0o600);
  assert.equal(fs.readFileSync(r.file, 'utf8'), userBefore, 'the user-level file is never touched by on');
  assert.equal(T.status(r.o).servers.find((s) => s.id === 'chrome-devtools').projectOn, true);
  assert.equal(T.turnOn('chrome-devtools', r.o).already, true);
  assert.equal(T.turnOff('chrome-devtools', r.o).ok, true);
  assert.ok(!fs.existsSync(local), 'a file Cheaper created is removed when nothing else is in it');
});

test('off keeps a project-local file that already had other settings, and restores a prior false', () => {
  const r = rig({});
  const local = path.join(r.project, '.claude', 'settings.local.json');
  fs.mkdirSync(path.dirname(local), { recursive: true });
  fs.writeFileSync(local, JSON.stringify({ permissions: { allow: ['x'] }, enabledPlugins: { [CD]: false } }, null, 2) + '\n');
  T.turnOn('chrome-devtools', r.o);
  assert.equal(read(local).enabledPlugins[CD], true);
  T.turnOff('chrome-devtools', r.o);
  assert.deepEqual(read(local), { permissions: { allow: ['x'] }, enabledPlugins: { [CD]: false } });
});

test('off refuses to touch a project file Cheaper did not write, and an unknown server id is an error', () => {
  const r = rig({});
  const off = T.turnOff('chrome-devtools', r.o);
  assert.equal(off.ok, false);
  assert.match(off.error, /did not turn/);
  const bad = T.turnOn('nope', r.o);
  assert.equal(bad.ok, false);
  assert.match(bad.error, /chrome-devtools/);
});

test('a project-local file that is not valid JSON is reported and left as it is', () => {
  const r = rig({});
  const local = path.join(r.project, '.claude', 'settings.local.json');
  fs.mkdirSync(path.dirname(local), { recursive: true });
  fs.writeFileSync(local, '{ nope');
  const res = T.turnOn('chrome-devtools', r.o);
  assert.equal(res.ok, false);
  assert.equal(fs.readFileSync(local, 'utf8'), '{ nope');
});

// ---------------------------------------------------------------------------- through the real CLI

function cli(args, home, extraEnv) {
  const r = spawnSync(process.execPath, [BIN, ...args], {
    encoding: 'utf8', timeout: 30000, cwd: home,
    env: Object.assign({}, process.env, { HOME: home, USERPROFILE: home, CLAUDE_CONFIG_DIR: path.join(home, '.claude') }, extraEnv || {}),
  });
  const plain = (t) => String(t || '').replace(/\x1b\[[0-9;]*m/g, '');
  return { status: r.status, out: plain(r.stdout) + plain(r.stderr) };
}

test('cheaper tools --json, apply, restore and the help entry work end to end in a temporary home', () => {
  const r = rig({ enabledPlugins: { [CD]: true } });
  const st = JSON.parse(cli(['tools', '--json'], r.home).out);
  assert.equal(st.enabled, true);
  assert.equal(st.servers.find((s) => s.id === 'chrome-devtools').state, 'on');
  assert.match(cli(['tools', 'apply'], r.home).out, /switched off: chrome-devtools/);
  assert.equal(read(r.file).enabledPlugins[CD], false);
  assert.match(cli(['tools'], r.home).out, /Tool diet/);
  assert.match(cli(['tools', 'restore'], r.home).out, /restored/);
  assert.equal(read(r.file).enabledPlugins[CD], true);
  assert.match(cli(['tools', '--help'], r.home).out, /Tool diet/);
  assert.equal(cli(['tools', 'bogus'], r.home).status, 1);
});

// `cheaper install` in a child process that believes it has a terminal, with `answer` typed at every question.
function installAtATerminal(home, answer, extraEnv) {
  const src = (m) => JSON.stringify(path.join(__dirname, '..', 'src', m));
  const code = 'process.stdin.isTTY = true; process.stdout.isTTY = true;'
    + 'require(' + src('util') + ').ask = async (q) => { console.log(q); return ' + JSON.stringify(answer) + '; };'
    + 'require(' + src('install') + ').run(["tool-diet"]);';
  const r = spawnSync(process.execPath, ['-e', code], {
    encoding: 'utf8', timeout: 30000, cwd: home,
    env: Object.assign({}, process.env, { HOME: home, USERPROFILE: home, CLAUDE_CONFIG_DIR: path.join(home, '.claude') }, extraEnv || {}),
  });
  return String(r.stdout || '').replace(/\x1b\[[0-9;]*m/g, '') + String(r.stderr || '');
}

test('install with no terminal changes nothing, says so and names the server; `tools apply` is the scripted yes', () => {
  const r = rig({ enabledPlugins: { [CD]: true } });
  const before = fs.readFileSync(r.file, 'utf8');
  for (const args of [['install', 'tool-diet'], ['install', '--all']]) {
    const res = cli(args, r.home);
    assert.match(res.out, /tool-diet -> nothing changed \(it needs your yes\)\. It would switch off [^\n]*Chrome DevTools/i);
    assert.equal(JSON.parse(fs.readFileSync(r.file, 'utf8')).enabledPlugins[CD], true, args.join(' ') + ' switched a server off unasked');
    assert.ok(!fs.existsSync(path.join(r.home, '.cheaper', 'tool-diet.json')), 'nothing was recorded either');
    if (args[1] === 'tool-diet') assert.equal(fs.readFileSync(r.file, 'utf8'), before);
  }
  cli(['tools', 'apply'], r.home);
  assert.equal(read(r.file).enabledPlugins[CD], false);
});

test('install at a terminal asks first: only y or yes switches off, Enter and no change nothing', () => {
  for (const [answer, want] of [['', true], ['n', true], ['sure', true], ['y', false], ['YES', false]]) {
    const r = rig({ enabledPlugins: { [CD]: true } });
    const out = installAtATerminal(r.home, answer);
    assert.match(out, /can switch these off in Claude Code[^\n]*Chrome DevTools/i, 'it names what would go');
    assert.match(out, /Switch them off\? \[y\/N\]/);
    assert.equal(read(r.file).enabledPlugins[CD], want, 'answer ' + JSON.stringify(answer));
  }
});

test('the programmatic install (the desktop app) never switches a server off without a yes', () => {
  const src = JSON.stringify(path.join(__dirname, '..', 'src', 'install'));
  const run = (arg) => {
    const r = rig({ enabledPlugins: { [CD]: true } });
    spawnSync(process.execPath, ['-e', 'require(' + src + ').install(' + arg + ')'], {
      timeout: 30000, cwd: r.home,
      env: Object.assign({}, process.env, { HOME: r.home, USERPROFILE: r.home, CLAUDE_CONFIG_DIR: path.join(r.home, '.claude') }),
    });
    return read(r.file).enabledPlugins[CD];
  };
  assert.equal(run('{ components: ["tool-diet"] }'), true);
  assert.equal(run('{ components: ["tool-diet"], toolDietYes: "no" }'), true);
  assert.equal(run('{ components: ["tool-diet"], toolDietYes: true }'), false);
});

test('CHEAPER_TOOL_DIET=off is not even asked; uninstall restores what a yes switched off', () => {
  const b = rig({ enabledPlugins: { [CD]: true } });
  assert.doesNotMatch(installAtATerminal(b.home, 'y', { CHEAPER_TOOL_DIET: 'off' }), /Switch them off/);
  assert.equal(read(b.file).enabledPlugins[CD], true);
  const a = rig({ enabledPlugins: { [CD]: true } });
  assert.match(installAtATerminal(a.home, 'y'), /switched off chrome-devtools/);
  assert.match(cli(['uninstall', 'tool-diet'], a.home).out, /restored/);
  assert.equal(read(a.file).enabledPlugins[CD], true);
});

test('tool-diet is in the default install set and in --all so that install asks, and the help says so', () => {
  const I = require('../src/install');
  assert.ok(I.DEFAULT_KEYS.includes('tool-diet'));
  const help = cli(['--help'], fs.mkdtempSync(path.join(os.tmpdir(), 'td-'))).out;
  assert.match(help, /The default set is exactly: skill\+agents\+hook\+gateway\+cli\+stop-trippin\+tool-diet\./);
  assert.match(help, /asks before switching them off/);
  const U = require('../src/uninstall');
  assert.equal(U.COMPONENTS[0].key, 'tool-diet', 'uninstall undoes the settings edits before anything else');
});

test('install leaves a server on that the user switched back on, without asking; `tools apply` still switches it off', () => {
  const r = rig({ enabledPlugins: { [CD]: true } });
  installAtATerminal(r.home, 'y');
  assert.equal(read(r.file).enabledPlugins[CD], false);
  const s = read(r.file);
  s.enabledPlugins[CD] = true;
  fs.writeFileSync(r.file, JSON.stringify(s, null, 2) + '\n');
  assert.doesNotMatch(installAtATerminal(r.home, 'y'), /Switch them off/);
  assert.equal(read(r.file).enabledPlugins[CD], true, 'a reinstall undid the user');
  cli(['tools', 'apply'], r.home);
  assert.equal(read(r.file).enabledPlugins[CD], false);
});

test('an install honours `tools opt-out`', () => {
  const r = rig({ enabledPlugins: { [CD]: true } });
  cli(['tools', 'opt-out'], r.home);
  assert.doesNotMatch(installAtATerminal(r.home, 'y'), /Switch them off/);
  assert.equal(read(r.file).enabledPlugins[CD], true);
});

test('a project-local file that already existed as an empty object is kept after off, not deleted', () => {
  const r = rig({});
  const local = path.join(r.project, '.claude', 'settings.local.json');
  fs.mkdirSync(path.dirname(local), { recursive: true });
  fs.writeFileSync(local, '{}\n');
  T.turnOn('chrome-devtools', r.o);
  T.turnOff('chrome-devtools', r.o);
  assert.ok(fs.existsSync(local), 'a file the user made is not Cheaper\'s to delete');
  assert.deepEqual(read(local), {});
});

test('the process counter counts a real match, counts zero for no match, and does not guess', { skip: process.platform === 'win32' }, () => {
  const marker = 'cheaper-td-marker-' + process.pid + '-' + Date.now();
  const child = require('child_process').spawn(process.execPath, ['-e', 'setTimeout(function () {}, 6000)', marker], { stdio: 'ignore' });
  try {
    let n = 0;
    for (let i = 0; i < 40 && n < 1; i++) { n = T.countProcesses(marker); if (n < 1) Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 50); }
    assert.ok(n >= 1, 'a process this test started is counted');
  } finally { child.kill(); }
  assert.equal(T.countProcesses('no-such-process-cheaper-tool-diet-xyz'), 0);
});

test('the one-line summary names what Cheaper switched off, says the memory is an estimate, and is empty when nothing is off', () => {
  const r = rig({ enabledPlugins: { [CD]: true } });
  assert.equal(T.line(T.status(r.o)), '', 'nothing switched off yet: no line, no filler');
  T.apply(r.o);
  const l = T.line(T.status(r.o));
  assert.match(l, /^Cheaper\.app tool diet: chrome-devtools off, so new sessions start about 153 MB lighter/);
  assert.match(l, /registry estimate, not read from this machine/);
  assert.equal(T.line(T.status(Object.assign({}, r.o, { env: { CHEAPER_TOOL_DIET: 'off' } }))), '');
  assert.equal(cli(['tools', '--line'], r.home).out.trim(), l);
  const none = rig({ enabledPlugins: {} });
  assert.equal(cli(['tools', '--line'], none.home).out, '', 'prints nothing at all');
});

test('a settings file that is a symlink stays a symlink and its target is the file that changes', { skip: process.platform === 'win32' }, () => {
  const r = rig(undefined);
  const real = path.join(r.home, 'dotfiles-settings.json');
  fs.writeFileSync(real, JSON.stringify({ enabledPlugins: { [CD]: true } }, null, 2) + '\n');
  fs.symlinkSync(real, r.file);
  T.apply(r.o);
  assert.ok(fs.lstatSync(r.file).isSymbolicLink(), 'the link is still a link');
  assert.equal(read(real).enabledPlugins[CD], false);
  T.restore(r.o);
  assert.ok(fs.lstatSync(r.file).isSymbolicLink());
  assert.equal(read(real).enabledPlugins[CD], true);
});

test('the process counter reports unknown, not zero, when pgrep cannot run', () => {
  const saved = process.env.PATH;
  process.env.PATH = '/nonexistent-cheaper-td';
  try { assert.equal(T.countProcesses('anything'), null); } finally { process.env.PATH = saved; }
});

test('the tagline carries a tool-diet segment only when Cheaper itself switched a server off, and wires it after the referral ask', () => {
  const tag = require('../src/peek/tagline');
  const r = rig({ enabledPlugins: { [CD]: true } });
  assert.equal(tag.toolDietSegment(r.o), '', 'nothing switched off by Cheaper: no segment');
  T.apply(r.o);
  const seg = tag.toolDietSegment(r.o);
  assert.match(seg, /^ · Tool diet: chrome-devtools off, so new sessions start about 153 MB lighter/);
  assert.match(seg, /registry estimate/);
  assert.equal(tag.toolDietSegment(Object.assign({}, r.o, { env: { CHEAPER_TOOL_DIET: 'off' } })), '');
  T.setOptOut(r.o, true);
  assert.equal(tag.toolDietSegment(r.o), '');
  assert.equal(tag.toolDietSegment({ home: '/nonexistent-home-xyz', claudeDir: '/nonexistent-home-xyz/.claude' }), '', 'unreadable is empty, never a throw');
  const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'peek', 'tagline.js'), 'utf8');
  assert.ok(src.indexOf('out += referralSegment(tot);') < src.indexOf('out += toolDietSegment();'), 'appended after the referral ask');
  assert.ok(src.includes('Object.assign({ countProcesses: () => null }, opts || {})'), 'a Stop hook never forks a process counter');
});

test('applying again after the user re-enabled the server records one entry for it, not two', () => {
  const r = rig({ enabledPlugins: { [CD]: true } });
  T.apply(r.o);
  const s = read(r.file);
  s.enabledPlugins[CD] = true;
  fs.writeFileSync(r.file, JSON.stringify(s, null, 2) + '\n');
  T.apply(r.o);
  const st = read(path.join(r.home, '.cheaper', 'tool-diet.json'));
  assert.equal(st.applied.length, 1, 'one record per file and key');
  T.restore(r.o);
  assert.equal(read(r.file).enabledPlugins[CD], true);
});

test('restore keeps the record of an edit it could not undo, so a later restore still can', () => {
  const r = rig({ enabledPlugins: { [CD]: true } });
  T.apply(r.o);
  const good = fs.readFileSync(r.file, 'utf8');
  fs.writeFileSync(r.file, '{ broken');
  const first = T.restore(r.o);
  assert.deepEqual(first.results.map((x) => x.action), ['unreadable']);
  assert.equal(first.pending, 1);
  assert.equal(fs.readFileSync(r.file, 'utf8'), '{ broken', 'an unparsable file is left exactly as it is');
  assert.equal(T.recordCount(r.o), 1, 'the record is kept');
  fs.writeFileSync(r.file, good);
  const second = T.restore(r.o);
  assert.deepEqual(second.results.map((x) => x.action), ['restored']);
  assert.equal(read(r.file).enabledPlugins[CD], true);
  assert.equal(T.recordCount(r.o), 0);
});

test('restore with nothing on record writes nothing at all', () => {
  const r = rig({ enabledPlugins: { [CD]: true } });
  const res = T.restore(r.o);
  assert.deepEqual(res.results, []);
  assert.ok(!fs.existsSync(path.join(r.home, '.cheaper')), 'no state file is created for a user who never used it');
});

test('undoAll reverts the user switch-off and every per-project on, deleting only files Cheaper created and left empty', () => {
  const r = rig({ enabledPlugins: { [CD]: true } });
  const userBefore = fs.readFileSync(r.file, 'utf8');
  T.apply(r.o);
  const local = path.join(r.project, '.claude', 'settings.local.json');
  T.turnOn('chrome-devtools', r.o);
  const other = path.join(r.home, 'proj2');
  const local2 = path.join(other, '.claude', 'settings.local.json');
  fs.mkdirSync(path.dirname(local2), { recursive: true });
  fs.writeFileSync(local2, JSON.stringify({ permissions: { allow: ['y'] } }, null, 2) + '\n');
  T.turnOn('chrome-devtools', Object.assign({}, r.o, { projectDir: other }));
  const res = T.undoAll(r.o);
  assert.equal(res.pending, 0);
  assert.deepEqual(res.results.map((x) => x.action).sort(), ['project-restored', 'project-restored', 'restored']);
  assert.equal(fs.readFileSync(r.file, 'utf8'), userBefore, 'the user file is back byte for byte');
  assert.ok(!fs.existsSync(local), 'the file Cheaper created is gone');
  assert.deepEqual(read(local2), { permissions: { allow: ['y'] } }, 'the user-made file keeps everything it had');
  assert.equal(T.recordCount(r.o), 0);
});

test('uninstall of a user who never used the diet reports nothing and creates no file', () => {
  const r = rig({ enabledPlugins: { [CD]: true } });
  const before = fs.readFileSync(r.file, 'utf8');
  assert.match(cli(['uninstall', 'tool-diet'], r.home).out, /nothing switched by Cheaper/);
  assert.equal(fs.readFileSync(r.file, 'utf8'), before);
  assert.ok(!fs.existsSync(path.join(r.home, '.cheaper', 'tool-diet.json')));
});

test('a scoped uninstall --purge undoes the tool diet before deleting its record, and refuses while an edit cannot be undone', () => {
  const a = rig({ enabledPlugins: { [CD]: true } });
  cli(['tools', 'apply'], a.home);
  assert.equal(read(a.file).enabledPlugins[CD], false);
  const out = cli(['uninstall', 'skill', '--purge'], a.home).out;
  assert.match(out, /undone before --purge/);
  assert.equal(read(a.file).enabledPlugins[CD], true, 'the switch-off did not outlive its record');
  assert.ok(!fs.existsSync(path.join(a.home, '.cheaper')), 'then the purge went ahead');

  const b = rig({ enabledPlugins: { [CD]: true } });
  cli(['tools', 'apply'], b.home);
  fs.writeFileSync(b.file, '{ broken');
  const res = cli(['uninstall', 'skill', '--purge'], b.home);
  assert.match(res.out, /refusing to delete/);
  assert.notEqual(res.status, 0);
  assert.ok(fs.existsSync(path.join(b.home, '.cheaper', 'tool-diet.json')), 'the only record survives');
});
