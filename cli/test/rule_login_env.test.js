'use strict';
// 014 FR-027: whose login a run by itself uses, beyond the variables and the two settings files that
// rule_watch.test.js covers. A stand-in `claude`, invented names and values, temporary homes only.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const WATCH = require('../src/rule_watch');
const { world, put, read, cleanup } = require('./helpers/rule_models');

test.after(cleanup);

const sync = (w, extra) => WATCH.sync({ ...w.o, auto: true, ...extra });
const anthropic = (w, ...rest) => path.join(w.home, '.config', 'anthropic', ...rest);
const profile = (w, name, type, more) => put(anthropic(w, 'configs', `${name}.json`),
  JSON.stringify({ version: '1.0', authentication: { type, federation_rule_id: 'invented-not-a-rule' }, ...more }));
const active = (w, name) => put(anthropic(w, 'active_config'), `${name}\n`);
const env = (name, value = 'invented-not-a-value') => JSON.stringify({ env: { [name]: value } });
const dropIn = (w, body) => put(path.join(w.home, 'managed-settings.d', '10-invented.json'), body);

async function refused(label, arrange, names, extra) {
  const w = world();
  arrange(w);
  const o = { ...w.o, ...(extra ? extra(w) : {}) };
  const r = await WATCH.sync({ ...o, auto: true });
  assert.strictEqual(r.why, 'another_account', label);
  assert.ok(r.detail.includes(names) && !r.detail.includes('invented-not-a'), `${label}: names the place, never a value`);
  assert.strictEqual(w.calls().length, 0, `${label}: nothing is paid for`);
  assert.ok(WATCH.report(o).noAutoBuild.includes(names), `${label}: status says it`);
}
async function builds(label, arrange, extra) {
  const w = world();
  arrange(w);
  assert.strictEqual((await sync(w, extra ? extra(w) : {})).built.filter((b) => b.result === 'installed').length, 2, label);
}

test('an active federation profile: an automatic run makes no call (FR-027)', async () => {
  await refused('the profile named default', (w) => profile(w, 'default', 'oidc_federation'), 'default.json');
  await refused('the one made active', (w) => { profile(w, 'work', 'oidc_federation'); active(w, 'work'); }, 'work.json');
  await refused('beside a login profile', (w) => {
    profile(w, 'default', 'user_oauth'); profile(w, 'work', 'oidc_federation'); active(w, 'work');
  }, 'work.json');
});

test('a profile that cannot be judged stops the run too (FR-027)', async () => {
  await refused('bad JSON', (w) => put(anthropic(w, 'configs', 'default.json'), '{ broken'), 'default.json');
  await refused('an unknown type', (w) => profile(w, 'default', 'invented_type'), 'default.json');
  await refused('no type', (w) => put(anthropic(w, 'configs', 'default.json'), '{}'), 'default.json');
  await refused('a folder in its place', (w) => fs.mkdirSync(anthropic(w, 'configs', 'default.json'), { recursive: true }), 'default.json');
  await refused('a name that is a path', (w) => active(w, '../elsewhere'), 'active_config');
  await refused('another address', (w) => profile(w, 'default', 'user_oauth', { base_url: 'http://invented-not-a-host.test' }), 'default.json');
});

test('no profile, a login profile, a federation profile that is not active: the run goes on (FR-027)', async () => {
  await builds('nothing there', () => {});
  await builds('the folder is empty', (w) => fs.mkdirSync(anthropic(w), { recursive: true }));
  await builds('a login profile', (w) => profile(w, 'default', 'user_oauth', { base_url: 'https://api.anthropic.com' }));
  await builds('not active', (w) => { profile(w, 'default', 'user_oauth'); profile(w, 'work', 'oidc_federation'); });
  await builds('the active one is gone', (w) => { profile(w, 'default', 'oidc_federation'); active(w, 'gone'); });
  // Neither variable goes with the call, so the folder they name is not the one the call reads.
  await builds('named in the shell only', (w) => { w.env.ANTHROPIC_PROFILE = 'work'; profile(w, 'work', 'oidc_federation'); });
});

test('a profile made active during a run ends it before the next call; the written copy is kept (FR-027)', async () => {
  const w = world(['billing-steps']);
  w.rule('tone-notes');
  const claude = put(path.join(w.home, 'bin', 'claude-then'), `#!/usr/bin/env node
const fs = require('fs'), path = require('path'), cp = require('child_process');
const argv = process.argv.slice(2);
const r = cp.spawnSync(${JSON.stringify(w.o.claude)}, argv, { stdio: 'inherit' });
if (argv.includes('--json-schema')) {
  fs.mkdirSync(${JSON.stringify(anthropic(w, 'configs'))}, { recursive: true });
  fs.writeFileSync(${JSON.stringify(anthropic(w, 'configs', 'default.json'))}, '{"authentication":{"type":"oidc_federation"}}');
}
process.exit(r.status === null ? 1 : r.status);
`, 0o755);
  const r = await sync(w, { claude });
  assert.deepStrictEqual(w.calls().map((c) => c.role), ['writer']);
  assert.deepStrictEqual(r.built.map((b) => b.result), ['unfinished']);
  assert.match(r.built[0].why, /default\.json/);
  fs.rmSync(anthropic(w), { recursive: true });
  w.t.now += 2 * 3600 * 1000;
  await sync(w);
  assert.strictEqual(w.calls().filter((c) => c.role === 'writer').length, 2, 'the first file\'s writer is not paid again');
  assert.strictEqual(w.installed().length, 2);
});

test('settings files an administrator or the account sets are asked too (FR-027)', async () => {
  await refused('a drop-in file', (w) => dropIn(w, env('ANTHROPIC_BASE_URL', 'http://invented-not-a-host.test')), 'ANTHROPIC_BASE_URL');
  await refused('a broken drop-in file', (w) => dropIn(w, '{ broken'), '10-invented.json');
  await refused('settings the server sent', (w) => put(path.join(w.claude, 'remote-settings.json'), env('ANTHROPIC_AUTH_TOKEN')), 'ANTHROPIC_AUTH_TOKEN');
  const plist = (w) => ({ managedPlists: [path.join(w.home, 'invented.plist')] });
  await refused('a device profile that cannot be read', (w) => put(plist(w).managedPlists[0], 'not a plist <'), 'invented.plist', plist);
  await builds('harmless ones', (w) => {
    dropIn(w, env('ANTHROPIC_MODEL'));
    put(path.join(w.home, 'managed-settings.d', 'readme.txt'), 'not JSON');
  }, plist);
});

test('a device profile is read as settings (FR-027)', { skip: process.platform !== 'darwin' }, async () => {
  const xml = (k, v) => `<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0"><dict><key>env</key><dict><key>${k}</key><string>${v}</string></dict></dict></plist>\n`;
  const plist = (w) => ({ managedPlists: [path.join(w.home, 'invented.plist')] });
  await refused('a key', (w) => put(plist(w).managedPlists[0], xml('ANTHROPIC_API_KEY', 'invented-not-a-key')), 'ANTHROPIC_API_KEY', plist);
  await builds('a model name', (w) => put(plist(w).managedPlists[0], xml('ANTHROPIC_MODEL', 'opus')), plist);
});

test('other keys and names that choose an account stop the run; the rest do not (FR-027)', async () => {
  const settings = (body) => (w) => put(w.settings, body);
  for (const [key, value] of [['customHeadersHelper', '/invented-not-a/helper'], ['forceLoginGatewayUrl', 'https://invented-not-a-host.test'],
    ['forceLoginMethod', 'gateway'], ['inferenceIdpOidc', { issuer: 'invented-not-an-issuer' }]]) {
    await refused(key, settings(JSON.stringify({ [key]: value })), key);
  }
  for (const name of ['ANTHROPIC_INVENTED_NEXT_NAME', 'CLAUDE_CODE_CUSTOM_OAUTH_URL', 'CLAUDE_CODE_API_KEY_FILE_DESCRIPTOR',
    'CLAUDE_CODE_SESSION_ACCESS_TOKEN', 'CLAUDE_CONFIG_DIR', 'HOME']) await refused(name, settings(env(name)), name);
  await refused('a profile named off', settings(env('ANTHROPIC_PROFILE', 'off')), 'ANTHROPIC_PROFILE');
  await refused('a newer provider switch in the shell', (w) => { w.env.CLAUDE_CODE_USE_ANTHROPIC_AWS = '1'; }, 'CLAUDE_CODE_USE_ANTHROPIC_AWS');
  await builds('names that choose no account', (w) => put(w.settings, JSON.stringify({
    forceLoginMethod: 'claudeai',
    env: { ANTHROPIC_MODEL: 'opus', ANTHROPIC_DEFAULT_OPUS_MODEL: 'opus', CLAUDE_CODE_MAX_OUTPUT_TOKENS: '9000',
      CLAUDE_CODE_API_KEY_HELPER_TTL_MS: '1', CLAUDE_CODE_USE_BEDROCK: '0', ANTHROPIC_API_KEY: '', CLAUDE_CONFIG_DIR: w.claude, INVENTED_TOKEN: 'x' },
  })));
});

test('a call reads no settings of the folder it runs in (FR-027)', async () => {
  const w = world();
  await sync(w);
  const calls = w.calls();
  assert.ok(calls.length >= 4);
  for (const { argv } of calls) assert.strictEqual(argv[argv.indexOf('--setting-sources') + 1], 'user');
  assert.ok(read(w.settings), 'the settings file is there');
});
