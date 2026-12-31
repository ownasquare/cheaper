'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');
const { info } = require('../src/build_info');

const CLI = path.join(__dirname, '..');

function pkg() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-build-'));
  fs.mkdirSync(path.join(root, 'assets', 'gateway', 'app'), { recursive: true });
  fs.mkdirSync(path.join(root, 'test'));
  fs.writeFileSync(path.join(root, 'package.json'), '{"version":"9.9.9"}');
  fs.writeFileSync(path.join(root, 'assets', 'gateway', 'app', 'app.py'), 'x = 1\n');
  return root;
}

test('a one-byte change in a packaged gateway file changes content; a change outside does not', () => {
  const root = pkg();
  const before = info(root).content;
  assert.match(before, /^[0-9a-f]{16}$/);
  fs.writeFileSync(path.join(root, 'test', 't.js'), 'outside');
  assert.strictEqual(info(root).content, before);
  fs.writeFileSync(path.join(root, 'assets', 'gateway', 'app', 'app.py'), 'x = 2\n');
  assert.notStrictEqual(info(root).content, before);
  fs.rmSync(root, { recursive: true, force: true });
});

test('an installed copy reports no commit, and npm gitHead when there is one', () => {
  const root = pkg();
  assert.deepStrictEqual([info(root).version, info(root).commit], ['9.9.9', null]);
  const head = 'a'.repeat(40);
  fs.writeFileSync(path.join(root, 'package.json'), JSON.stringify({ version: '9.9.9', gitHead: head }));
  assert.strictEqual(info(root).commit, head);
  fs.rmSync(root, { recursive: true, force: true });
});

test('`cheaper version --json` prints the three, with content computed as the gateway does', () => {
  const r = spawnSync(process.execPath, [path.join(CLI, 'bin', 'cheaper.js'), 'version', '--json'], { encoding: 'utf8', timeout: 30000 });
  assert.strictEqual(r.status, 0, r.stderr);
  const out = JSON.parse(r.stdout);
  assert.deepStrictEqual(Object.keys(out), ['version', 'commit', 'content']);
  // The gateway's own rule (_code_sha in app.py), written out again so the two cannot drift unseen.
  const app = path.join(CLI, 'assets', 'gateway', 'app');
  const h = require('crypto').createHash('sha256');
  for (const name of fs.readdirSync(app).filter((n) => /\.(py|json|html)$/.test(n)).sort()) {
    h.update('app/' + name + '\0');
    h.update(fs.readFileSync(path.join(app, name)));
    h.update('\0');
  }
  assert.strictEqual(out.content, h.digest('hex').slice(0, 16));
});
