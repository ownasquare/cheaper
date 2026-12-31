'use strict';
// Spec 016 T004: plain install, uninstall, freshness and the state listing of the script runner. Every step runs in a
// child process with a temporary HOME whose path has a space, and with no `claude` on PATH.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const CLI = path.join(__dirname, '..');
const PLUGIN = path.join(CLI, 'assets', 'plugin');
const stores = require('../src/stores');
const S = require('../assets/plugin/hooks/script_rule');
const POSIX = process.platform !== 'win32';

function sandbox(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'script rule install-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const home = path.join(root, 'a home');
  const claude = path.join(home, '.claude');
  const nothing = path.join(root, 'empty-bin');
  fs.mkdirSync(claude, { recursive: true });
  fs.mkdirSync(nothing, { recursive: true });
  const env = { HOME: home, USERPROFILE: home, CLAUDE_CONFIG_DIR: claude, PATH: nothing,
    CHEAPER_HOOK_STATE: path.join(root, 'hook-state'), CHEAPER_MEMORY_BUDGET: '100000000' };
  // Run a few lines against the CLI's source, in its own process so paths.js sees this home.
  const call = (code) => {
    const r = spawnSync(process.execPath, ['-e', code], { cwd: CLI, env, encoding: 'utf8', timeout: 60000 });
    assert.equal(r.status, 0, r.stderr);
    return r.stdout ? JSON.parse(r.stdout) : null;
  };
  const out = (expr) => call(`process.stdout.write(JSON.stringify(${expr}))`);
  const install = (parts) => {
    const results = out(`require('./src/install').install({ components: ${JSON.stringify(parts)} })`);
    for (const r of results) assert.ok(r.ok, r.key + ': ' + r.msg);
  };
  const uninstall = (parts) => out(`require('./src/uninstall').uninstall({ components: ${JSON.stringify(parts)} })`);
  const settingsFile = path.join(claude, 'settings.json');
  const settings = () => JSON.parse(fs.readFileSync(settingsFile, 'utf8'));
  const commands = (evt) => ((settings().hooks || {})[evt] || []).flatMap((e) => e.hooks.map((h) => h.command));
  const files = {
    hook: path.join(home, '.cheaper', 'script_rule.js'),
    state: path.join(home, '.cheaper', 'script-rule.json'),
    agent: path.join(claude, 'agents', 'cheaper-script-runner.md'),
    policy: path.join(home, '.cheaper', 'router-policy.md'),
  };
  // A wired command, run through a shell the way Claude Code runs it.
  const shell = (command, event, extra = {}) => {
    const r = spawnSync(command, { shell: true, input: JSON.stringify(event), encoding: 'utf8', timeout: 20000,
      env: { ...env, PATH: [path.dirname(process.execPath), '/bin', '/usr/bin'].join(path.delimiter), ...extra } });
    return { status: r.status, out: r.stdout || '' };
  };
  const scriptCommand = (evt) => commands(evt).find((c) => c.includes('script_rule.js'));
  const hookLine = (event, extra) => {
    const r = shell(scriptCommand(event.hook_event_name), event, extra);
    assert.equal(r.status, 0);
    return r.out ? JSON.parse(r.out).hookSpecificOutput.additionalContext : '';
  };
  return { root, home, claude, env, out, install, uninstall, settingsFile, settings, commands, files, shell,
    scriptCommand, hookLine };
}

const start = (sid) => ({ hook_event_name: 'SessionStart', session_id: sid, source: 'startup' });
const ask = (sid) => ({ hook_event_name: 'UserPromptSubmit', session_id: sid });
const PLAIN = S.rule(S.AGENT_NAME);

test('default parts into an empty home give the agent, the file and one entry per event; again changes nothing', (t) => {
  const s = sandbox(t);
  const parts = s.out("require('./src/install').DEFAULT_KEYS").filter((key) => ['agents', 'hook'].includes(key));
  assert.deepEqual(parts, ['agents', 'hook'], 'both are default parts');
  s.install(parts);
  assert.ok(fs.existsSync(s.files.agent));
  assert.equal(fs.readFileSync(s.files.hook, 'utf8'), fs.readFileSync(path.join(PLUGIN, 'hooks', 'script_rule.js'), 'utf8'));
  for (const evt of ['SessionStart', 'UserPromptSubmit']) {
    assert.equal(s.commands(evt).filter((c) => c === `node "${s.files.hook}" ${evt}`).length, 1, evt);
  }
  assert.equal(s.commands('SessionStart').length, 2, 'the policy and the script runner');
  assert.equal(s.commands('UserPromptSubmit').length, 1);
  const before = fs.readFileSync(s.settingsFile, 'utf8');
  s.install(['agents', 'hook']);
  assert.equal(fs.readFileSync(s.settingsFile, 'utf8'), before);
});

test('a person\'s own hooks and agents stay through install and uninstall', (t) => {
  const s = sandbox(t);
  const own = { matcher: '', hooks: [{ type: 'command', command: 'echo mine', timeout: 5 }] };
  fs.writeFileSync(s.settingsFile, JSON.stringify({ hooks: { UserPromptSubmit: [own] } }));
  fs.mkdirSync(path.join(s.claude, 'agents'), { recursive: true });
  fs.writeFileSync(path.join(s.claude, 'agents', 'mine.md'), 'mine');
  s.install(['agents', 'hook']);
  assert.ok(s.commands('UserPromptSubmit').includes('echo mine'));
  s.uninstall(['agents', 'hook']);
  assert.deepEqual(s.commands('UserPromptSubmit'), ['echo mine']);
  assert.ok(fs.existsSync(path.join(s.claude, 'agents', 'mine.md')));
});

test('a command of the person\'s own inside one of Cheaper\'s entries stays through install and uninstall', (t) => {
  const s = sandbox(t);
  s.install(['agents', 'hook']);
  const settings = s.settings();
  const mine = { type: 'command', command: 'echo mine', timeout: 5 };
  for (const evt of ['SessionStart', 'UserPromptSubmit']) {
    for (const e of settings.hooks[evt]) e.hooks.push(mine);
  }
  fs.writeFileSync(s.settingsFile, JSON.stringify(settings));
  s.install(['hook']);
  // Three entries held it: two at session start (policy, script runner), one at the prompt.
  const count = (evt, command) => s.commands(evt).filter((c) => c === command).length;
  assert.equal(count('SessionStart', 'echo mine'), 2);
  assert.equal(count('UserPromptSubmit', 'echo mine'), 1);
  for (const evt of ['SessionStart', 'UserPromptSubmit']) assert.equal(count(evt, `node "${s.files.hook}" ${evt}`), 1, evt);
  const before = fs.readFileSync(s.settingsFile, 'utf8');
  s.install(['hook']);
  assert.equal(fs.readFileSync(s.settingsFile, 'utf8'), before);
  s.uninstall(['agents', 'hook']);
  assert.deepEqual(s.commands('SessionStart'), ['echo mine', 'echo mine']);
  assert.deepEqual(s.commands('UserPromptSubmit'), ['echo mine']);
});

test('the Windows commands, by an injected platform', (t) => {
  const s = sandbox(t);
  const cmd = s.out("require('./src/install').cheaperHookCmd('win32')");
  assert.equal(cmd, `type "${s.files.policy}"`);
  assert.equal(s.out("require('./src/paths').scriptRuleCmd('SessionStart')"), `node "${s.files.hook}" SessionStart`);
});

test('the wired commands give the instruction, the withdrawal and nothing', { skip: !POSIX }, (t) => {
  const s = sandbox(t);
  s.install(['agents', 'hook']);
  const off = { CHEAPER_SCRIPT_RUNNER: 'off' };
  assert.equal(s.hookLine(start('a')), PLAIN);
  assert.equal(s.hookLine(ask('a')), '');
  assert.equal(s.hookLine(ask('a'), off), S.OFF_LINE);
  assert.equal(s.hookLine(ask('a'), off), '');
  assert.equal(s.hookLine(start('b'), off), '');
  // With no node on the path the policy command still prints the policy.
  const policy = s.commands('SessionStart').find((c) => c.includes('router-policy.md'));
  const r = s.shell(policy, start('c'), { PATH: '/bin' });
  assert.equal(r.status, 0);
  assert.equal(r.out, fs.readFileSync(s.files.policy, 'utf8'));
});

test('plugin after plain: entries, files and agent copy are gone', { skip: !POSIX }, (t) => {
  const s = sandbox(t);
  s.install(['agents', 'hook']);
  s.hookLine(start('a'));
  fs.writeFileSync(s.files.state + '.123.tmp', '{}');
  s.install(['plugin']);
  for (const evt of ['SessionStart', 'UserPromptSubmit']) assert.deepEqual(s.commands(evt), [], evt);
  for (const f of [s.files.hook, s.files.state, s.files.state + '.123.tmp', s.files.agent]) assert.ok(!fs.existsSync(f), f);
});

test('plain after plugin: the line comes once, from the plugin, or from the standalone hook with the plugin off',
  { skip: !POSIX }, (t) => {
    const s = sandbox(t);
    s.install(['plugin']);
    s.install(['agents', 'hook']);
    const plugin = (event) => {
      const r = spawnSync(process.execPath, [path.join(PLUGIN, 'hooks', 'thrift.js')],
        { env: s.env, input: JSON.stringify(event), encoding: 'utf8', timeout: 20000 });
      assert.equal(r.status, 0, r.stderr);
      return r.stdout;
    };
    const times = (text) => text.split('[Cheaper script runner]').length - 1;
    const both = [plugin(start('p')), s.hookLine(start('p')), plugin(ask('p')), s.hookLine(ask('p'))].join('\n');
    assert.equal(times(both), 1);
    const doc = s.settings();
    doc.enabledPlugins[S.PLUGIN_ID] = false;
    fs.writeFileSync(s.settingsFile, JSON.stringify(doc));
    // Claude Code runs no hook of a disabled plugin, so only the wired commands speak.
    assert.equal(times([s.hookLine(start('q')), s.hookLine(ask('q'))].join('\n')), 1);
  });

test('uninstall leaves nothing, also when only the hook file or the state file remained', (t) => {
  const s = sandbox(t);
  const gone = () => {
    for (const f of [s.files.hook, s.files.state]) assert.ok(!fs.existsSync(f), f);
  };
  s.install(['agents', 'hook']);
  fs.writeFileSync(s.files.state, '{}');
  s.uninstall(['agents', 'hook']);
  gone();
  assert.ok(!fs.existsSync(s.files.agent));
  for (const evt of ['SessionStart', 'UserPromptSubmit']) assert.deepEqual(s.commands(evt), [], evt);
  for (const name of ['hook', 'state']) {
    fs.writeFileSync(s.files[name], 'x');
    const [row] = s.uninstall(['hook']);
    assert.doesNotMatch(row.msg, /not present/, name);
    gone();
  }
});

test('no unlisted file after a plain install and one run of both commands; a planted one is named', { skip: !POSIX }, (t) => {
  const s = sandbox(t);
  s.install(['agents', 'hook']);
  s.hookLine(start('a'));
  s.hookLine(ask('a'));
  assert.ok(fs.existsSync(s.files.state), 'non-vacuity: the commands wrote their state');
  const opts = { env: s.env, home: s.home };
  assert.deepEqual(stores.unlisted(s.home, opts), []);
  const planted = path.join(s.home, '.cheaper', 'planted.bin');
  fs.writeFileSync(planted, 'x');
  assert.deepEqual(stores.unlisted(s.home, opts), [planted]);
});

test('freshness names a missing command, a changed file and a missing agent', (t) => {
  const s = sandbox(t);
  s.install(['agents', 'hook']);
  const row = (key) => s.out(`require('./src/freshness').claudeSurfaces().find((x) => x.key === '${key}')`);
  assert.equal(row('hook').state, 'ok', row('hook').hint);
  const good = fs.readFileSync(s.settingsFile, 'utf8');
  const doc = JSON.parse(good);
  delete doc.hooks.UserPromptSubmit;
  fs.writeFileSync(s.settingsFile, JSON.stringify(doc));
  assert.equal(row('hook').state, 'stale');
  assert.match(row('hook').hint, /UserPromptSubmit.*cheaper install hook/);
  fs.writeFileSync(s.settingsFile, good);
  fs.appendFileSync(s.files.hook, '// changed\n');
  assert.equal(row('hook').state, 'stale');
  assert.match(row('hook').hint, /script_rule\.js.*cheaper install hook/);
  fs.rmSync(s.files.agent);
  assert.match(row('agents').hint, /cheaper-script-runner\.md.*cheaper install agents/);
});
