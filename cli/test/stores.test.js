'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');

const { tmpdir, cleanup } = require('./helpers/tmp');
const stores = require('../src/stores');

test.after(cleanup);

const CLI = path.join(__dirname, '..');
const DAY = 86_400_000;
const FIELDS = ['id', 'root', 'path', 'env', 'owner', 'purpose', 'counts_as', 'temporary', 'limit', 'clean', 'uninstall'];
const put = (file, text = 'x', age = 0) => {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, text);
  if (age) { const t = new Date(Date.now() - age * DAY); fs.utimesSync(file, t, t); }
  return file;
};
// A home of its own, with the options every call needs.
function home() {
  const dir = tmpdir('stores-');
  const env = { CLAUDE_CONFIG_DIR: path.join(dir, '.claude'), CHEAPER_HOOK_STATE: path.join(dir, 'plugin-data') };
  return { dir, env, opts: { env, home: dir }, cheaper: path.join(dir, '.cheaper') };
}

test('every store has every field, and every temporary one a limit', () => {
  const all = stores.list();
  assert.ok(all.length > 50);
  assert.strictEqual(new Set(all.map((s) => s.id)).size, all.length);
  assert.strictEqual(new Set(all.map((s) => `${s.root}:${s.path}`)).size, all.length);
  for (const s of all) {
    assert.deepStrictEqual(Object.keys(s), FIELDS, s.id);
    assert.ok(['cheaper', 'hook_state', 'claude_config'].includes(s.root), s.id);
    assert.ok(['working', 'history', 'program', 'settings'].includes(s.counts_as), s.id);
    assert.ok(['maintenance', 'self', 'none'].includes(s.clean), s.id);
    assert.ok(['remove', 'keep'].includes(s.uninstall), s.id);
    assert.ok(s.owner && s.purpose && s.path.indexOf('*') === (s.path.endsWith('*') ? s.path.length - 1 : -1), s.id);
    assert.deepStrictEqual(Object.keys(s.limit), ['age_days', 'bytes', 'rows', 'files'], s.id);
    if (s.temporary) assert.ok(Object.values(s.limit).some((v) => v > 0), `${s.id} has no limit`);
    if (s.clean === 'none') assert.ok(['program', 'settings'].includes(s.counts_as), s.id);
  }
  // The files later tasks of spec 002 write.
  const h = home();
  for (const name of ['connect.json', 'run/runtime.json', 'run/resources.json', 'run/hooks.json', 'run/processes/12.json',
    'run/connect.lock', 'plans.db-wal', 'resources.db', 'trials.json', 'trials.db-shm', 'scorecard.json']) {
    assert.ok(stores.match(path.join(h.cheaper, name), h.opts), name);
  }
  assert.deepStrictEqual(stores.list(path.join(h.dir, 'none.json')), []);
});

test('running the command line tool and the hooks leaves no unlisted file, and a planted one is found', { skip: process.platform === 'win32' && 'sandbox PATH is POSIX' }, () => {
  const h = home();
  // `install gateway` runs pip, which gets no network here and installs outside the home; the system's Python
  // would otherwise cache its own bytecode in the home.
  const env = { PATH: '/usr/bin:/bin', HOME: h.dir, USERPROFILE: h.dir, PYTHONDONTWRITEBYTECODE: '1',
    PYTHONUSERBASE: tmpdir('stores-py-'), PIP_NO_INDEX: '1', PIP_NO_CACHE_DIR: '1', PIP_DISABLE_PIP_VERSION_CHECK: '1',
    ...h.env };
  const cwd = tmpdir('stores-cwd-');
  fs.mkdirSync(env.CLAUDE_CONFIG_DIR);
  const run = (args, input) => spawnSync(process.execPath, args, { env, cwd, input, encoding: 'utf8', timeout: 60_000 });
  const cli = (...args) => {
    const r = run([path.join(CLI, 'bin', 'cheaper.js'), ...args], '');
    assert.ok(!r.error && r.status !== null, `${args.join(' ')}: ${r.error}`);
  };
  cli('install', 'skill', 'agents', 'hook', 'gateway', 'plugin', 'stop-trippin');
  cli('install', 'hook', 'plugin'); // again, so the .bak copies appear
  const event = (name) => JSON.stringify({ hook_event_name: name, session_id: 's-1', cwd, source: 'startup', prompt: 'hello' });
  const hooks = path.join(CLI, 'assets', 'plugin', 'hooks');
  for (const name of ['SessionStart', 'UserPromptSubmit', 'Stop']) {
    assert.strictEqual(run([path.join(hooks, 'thrift.js'), name], event(name)).status, 0, name);
  }
  run([path.join(hooks, 'inject-tagline-cmd.js')], event('UserPromptSubmit'));
  run([path.join(hooks, 'stop-tagline.js')], event('Stop'));
  for (const args of [['peek'], ['report'], ['savings'], ['doctor'], ['compact'], ['maintenance'], ['export']]) cli(...args);

  const made = [];
  for (const dir of [h.cheaper, env.CLAUDE_CONFIG_DIR, env.CHEAPER_HOOK_STATE]) {
    assert.ok(fs.existsSync(dir) && fs.readdirSync(dir).length, `the sandbox wrote nothing in ${path.basename(dir)}`);
    made.push(dir);
  }
  assert.deepStrictEqual(stores.unlisted(h.dir, h.opts), []);
  const planted = [put(path.join(h.cheaper, 'planted.bin')), put(path.join(env.CHEAPER_HOOK_STATE, 'planted.bin')),
    put(path.join(env.CLAUDE_CONFIG_DIR, 'planted.bin')), put(path.join(h.dir, '.elsewhere', 'planted.bin'))];
  assert.deepStrictEqual(stores.unlisted(h.dir, h.opts), planted.sort());
});

test('a file is matched by the longest path, a segment star stays in its folder, and a variable moves a store', () => {
  const h = home();
  const id = (file, opts = h.opts) => (stores.match(path.join(h.cheaper, file), opts) || {}).id;
  assert.strictEqual(id('events/2026-12.ab.cli.jsonl'), 'events');
  assert.strictEqual(id('events/.hw/claude.s.json'), 'events.cursors');
  assert.strictEqual(id('metrics.db-wal'), 'metrics');
  assert.strictEqual(id('metrics.db.d/evil'), undefined);
  assert.strictEqual(id('gateway/app/.venv/lib/x.py'), 'gateway');
  assert.strictEqual(id('gateway.log.1'), 'log.gateway');
  const moved = path.join(h.dir, 'moved');
  const opts = { home: h.dir, env: { ...h.env, CHEAPER_EVENTS_DIR: moved, CHEAPER_DB: path.join(moved, 'm.db') } };
  assert.strictEqual(stores.match(path.join(moved, '2026-12.ab.gw.jsonl'), opts).id, 'events');
  assert.strictEqual(stores.match(path.join(moved, '.hw', 'a.json'), opts).id, 'events.cursors');
  assert.strictEqual(stores.match(path.join(moved, 'm.db-shm'), opts).id, 'metrics');
  // The hooks' folder is read from run/hooks.json when no variable names it.
  put(path.join(h.cheaper, 'run', 'hooks.json'), JSON.stringify({ v: 1, state_dir: moved }));
  assert.strictEqual(stores.match(path.join(moved, 'audit.json'), { home: h.dir, env: {} }).id, 'hooks.audit');
});

test('sizes counts each file once', () => {
  const h = home();
  put(path.join(h.cheaper, 'events', '2026-11.a.cli.jsonl'), '12345');
  put(path.join(h.cheaper, 'events', 'state.json'), '12');
  const by = Object.fromEntries(stores.sizes(h.opts).map((s) => [s.id, s]));
  assert.deepStrictEqual(by.events, { id: 'events', bytes: 5, files: 1 });
  assert.deepStrictEqual(by['events.state'], { id: 'events.state', bytes: 2, files: 1 });
});

test('prune removes only what a temporary store has past its limit', () => {
  const h = home();
  const now = Date.now();
  const old = put(path.join(h.cheaper, 'provider-prices', 'a', 'old.json'), 'x', 100);
  const fresh = put(path.join(h.cheaper, 'provider-prices', 'a', 'fresh.json'));
  const outside = put(path.join(h.dir, 'outside.json'), 'x', 100);
  // Windows needs a privilege to make a link.
  if (process.platform !== 'win32') fs.symlinkSync(outside, path.join(h.cheaper, 'provider-prices', 'link.json'));
  assert.deepStrictEqual(stores.prune('provider_prices', now, h.opts).removed, [old]);
  assert.ok(fs.existsSync(fresh) && fs.existsSync(outside));
  const history = put(path.join(h.cheaper, 'events', '2020-01.a.cli.jsonl'), 'x', 2000);
  const settingsFile = put(path.join(h.env.CLAUDE_CONFIG_DIR, 'settings.json'), 'x', 900);
  for (const s of stores.list()) stores.prune(s.id, now, h.opts);
  assert.ok(fs.existsSync(history) && fs.existsSync(settingsFile));
  assert.deepStrictEqual(stores.prune('no-such-store', now, h.opts).removed, []);
});

test('the newest backup of each settings file stays however old it is', () => {
  const h = home();
  const b = (name, age) => put(path.join(h.cheaper, 'tool-diet-backups', name), 'x', age);
  const older = b('settings.json.2020-01-01T00-00-00-000Z', 50);
  const newest = b('settings.json.2020-02-01T00-00-00-000Z', 40);
  const other = b('settings.local.json.2019-01-01T00-00-00-000Z', 60);
  const only = put(path.join(h.env.CLAUDE_CONFIG_DIR, 'settings.json.bak'), 'x', 400);
  assert.deepStrictEqual(stores.prune('tool_diet_backups', Date.now(), h.opts).removed, [older]);
  assert.deepStrictEqual(stores.prune('claude.settings_backup', Date.now(), h.opts).removed, []);
  for (const f of [newest, other, only]) assert.ok(fs.existsSync(f), f);
});

test('a byte limit removes the oldest first', () => {
  const h = home();
  const a = put(path.join(h.cheaper, 'gateway.log.1'), '123456', 2);
  const b = put(path.join(h.cheaper, 'gateway.log'), '123456');
  const list = stores.list().map((s) => (s.id === 'log.gateway' ? { ...s, clean: 'maintenance', limit: { ...s.limit, bytes: 10 } } : s));
  assert.deepStrictEqual(stores.prune('log.gateway', Date.now(), { ...h.opts, stores: list }).removed, [a]);
  assert.ok(fs.existsSync(b));
});
