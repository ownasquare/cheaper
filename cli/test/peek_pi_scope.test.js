'use strict';
// Pi's peek scope: the generic collector opens every .json under the harness dir and
// turns any `messages` array it finds into priced records. Pi's home also holds
// agent/auth.json, so when the dir was ~/.pi a credentials file was read as chat
// history. The dir is now ~/.pi/agent/sessions. Synthetic fixtures only.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');

const HOME = fs.mkdtempSync(path.join(os.tmpdir(), 'peek-pi-home-'));
for (const k of ['CODEX_HOME', 'CLAUDE_CONFIG_DIR', 'GROK_HOME', 'COPILOT_HOME']) delete process.env[k];
process.env.HOME = HOME;
process.env.USERPROFILE = HOME;
process.env.CHEAPER_PEEK_HOME = HOME;
process.env.PATH = '/usr/bin' + path.delimiter + '/bin'; // no `pi` binary in reach
test.after(() => fs.rmSync(HOME, { recursive: true, force: true }));

const { HARNESSES, collectHarness, isInstalled } = require('../src/peek/adapters');
const pi = HARNESSES.find((h) => h.key === 'pi');

function write(rel, body) {
  const p = path.join(HOME, rel);
  fs.mkdirSync(path.dirname(p), { recursive: true });
  fs.writeFileSync(p, body);
}

// A file outside sessions/ shaped so the generic collector WOULD turn it into a record.
write('.pi/agent/auth.json', JSON.stringify({ messages: [
  { role: 'user', content: 'AUTH-MARKER question' },
  { role: 'assistant', model: 'claude-sonnet-4-5', content: 'AUTH-MARKER answer' },
] }));
// A session transcript in the documented place.
write('.pi/agent/sessions/--proj--/2026-12-15_sess.jsonl', [
  { type: 'message', message: { role: 'user', content: [{ type: 'text', text: 'SESSION-MARKER rename a variable' }] } },
  { type: 'message', message: { role: 'assistant', model: 'claude-sonnet-4-5', content: [{ type: 'text', text: 'done' }] } },
].map((o) => JSON.stringify(o)).join('\n') + '\n');

test('pi reads its sessions directory, not the whole ~/.pi home', () => {
  assert.strictEqual(pi.dir, '~/.pi/agent/sessions');
});

test('a session transcript produces a record (positive control)', () => {
  const r = collectHarness(pi, {});
  assert.ok(r.records.length >= 1, JSON.stringify(r));
  assert.ok(r.records.some((x) => /SESSION-MARKER/.test(x.text)));
});

test('agent/auth.json is never read as history', () => {
  const r = collectHarness(pi, {});
  assert.ok(r.records.length >= 1);
  assert.deepStrictEqual(r.records.filter((x) => /AUTH-MARKER/.test(x.text || '')), []);
});

test('Pi is still detected when only ~/.pi exists (no sessions folder, no binary)', () => {
  const sessions = path.join(HOME, '.pi', 'agent', 'sessions');
  const parked = sessions + '.parked';
  fs.renameSync(sessions, parked);
  try {
    assert.strictEqual(isInstalled(pi), true);
    fs.renameSync(path.join(HOME, '.pi'), path.join(HOME, '.pi.gone'));
    try { assert.strictEqual(isInstalled(pi), false, 'negative control: no ~/.pi, no bin'); }
    finally { fs.renameSync(path.join(HOME, '.pi.gone'), path.join(HOME, '.pi')); }
  } finally { fs.renameSync(parked, sessions); }
});
