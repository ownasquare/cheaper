'use strict';
// `cheaper desktop` / `cheaper menubar`: argument parsing, artifact discovery, the step
// plan, and the real CLI's --print and --help paths in a sandboxed HOME (nothing is
// installed or launched by this file).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');
const D = require('../src/desktop');

const BIN = path.join(__dirname, '..', 'bin', 'cheaper.js');

function sandbox() { return fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-desktop-t-')); }

test('parseArgs', () => {
  assert.deepStrictEqual(D.parseArgs([]), { from: null, autostart: null, launch: true,
                                            gateway: true, print: false });
  const o = D.parseArgs(['--from', 'x.dmg', '--autostart', '--no-launch', '--print']);
  assert.strictEqual(o.from, 'x.dmg');
  assert.strictEqual(o.autostart, true);
  assert.strictEqual(o.launch, false);
  assert.strictEqual(o.print, true);
  assert.strictEqual(D.parseArgs(['--from=y.app']).from, 'y.app');
  assert.strictEqual(D.parseArgs(['--no-autostart']).autostart, false);
  assert.deepStrictEqual(D.parseArgs(['--bogus']).unknown, ['--bogus']);
});

test('installedPath per platform', () => {
  const mac = D.installedPath({ platform: 'darwin', home: '/Users/u' });
  assert.strictEqual(mac.target, '/Applications/Cheaper.app');
  assert.ok(mac.candidates.includes('/Users/u/Applications/Cheaper.app'));
  const win = D.installedPath({ platform: 'win32', home: 'C:\\Users\\u',
                                env: { LOCALAPPDATA: '/la' } });
  assert.match(win.target, /Programs.cheaper-desktop.Cheaper\.exe$/);
  assert.strictEqual(D.installedPath({ platform: 'linux' }).target, null);
});

test('findArtifact: --from wins, missing --from is null, dist prefers the unpacked .app', () => {
  const dir = sandbox();
  const dmg = path.join(dir, 'Cheaper-0.4.1-arm64.dmg');
  fs.writeFileSync(dmg, 'x');
  assert.strictEqual(D.findArtifact({ from: dmg, env: {}, platform: 'darwin', repoDist: '/nope' }), dmg);
  assert.strictEqual(D.findArtifact({ from: path.join(dir, 'missing.dmg'), env: {}, platform: 'darwin' }), null);
  assert.strictEqual(D.findArtifact({ env: {}, platform: 'darwin', repoDist: dir }), dmg);
  const app = path.join(dir, 'mac-arm64', 'Cheaper.app');
  fs.mkdirSync(app, { recursive: true });
  assert.strictEqual(D.findArtifact({ env: {}, platform: 'darwin', repoDist: dir }), app);
  fs.writeFileSync(path.join(dir, 'Cheaper-Setup-0.4.1.exe'), 'x');
  assert.match(D.findArtifact({ env: {}, platform: 'win32', repoDist: dir }), /Cheaper-Setup-0\.4\.1\.exe$/);
  assert.strictEqual(D.findArtifact({ env: {}, platform: 'darwin', repoDist: path.join(dir, 'none') }), null);
});

test('plan: nothing installed and nothing to install stops with a clear message', () => {
  const s = D.plan(D.parseArgs([]), { installed: null, artifact: null, target: '/t', recordFile: '/r', port: 8787 });
  assert.strictEqual(s.length, 1);
  assert.strictEqual(s[0].step, 'missing');
  assert.match(s[0].detail, /--from/);
});

test('plan: install, record, gateway, autostart, launch with the login-item flag', () => {
  const ctx = { installed: null, artifact: '/b/x.dmg', target: '/Applications/Cheaper.app',
                recordFile: '/Users/u/.cheaper/desktop.json', port: 8790 };
  const s = D.plan(D.parseArgs(['--autostart']), ctx);
  assert.deepStrictEqual(s.map((x) => x.step), ['install', 'record', 'gateway', 'autostart-gateway', 'launch']);
  assert.strictEqual(s[1].port, 8790);
  assert.deepStrictEqual(s[4].args, ['--login-item=on']);
  assert.strictEqual(s[4].app, ctx.target);
});

test('plan: already installed, --no-autostart only turns the app login item off', () => {
  const ctx = { installed: '/Applications/Cheaper.app', artifact: null, target: '/x',
                recordFile: '/r', port: 8787 };
  const s = D.plan(D.parseArgs(['--no-autostart', '--no-gateway']), ctx);
  assert.deepStrictEqual(s.map((x) => x.step), ['record', 'launch']);
  assert.deepStrictEqual(s[1].args, ['--login-item=off']);
  assert.strictEqual(s[1].app, '/Applications/Cheaper.app');
});

function cli(args, home) {
  const r = spawnSync(process.execPath, [BIN, ...args], {
    encoding: 'utf8', timeout: 20000,
    env: { PATH: process.env.PATH, HOME: home, USERPROFILE: home, CHEAPER_PORT: '8791',
           CHEAPER_DESKTOP_ARTIFACT: '', NO_COLOR: '1' },
  });
  return { status: r.status, out: (r.stdout || '') + (r.stderr || '') };
}

test('the real CLI: `desktop --print` and `menubar --print` change nothing and agree', () => {
  if (process.platform !== 'darwin' && process.platform !== 'win32') return;
  const home = sandbox();
  const a = cli(['desktop', '--print', '--from', BIN.replace(/cheaper\.js$/, 'missing.dmg')], home);
  assert.strictEqual(a.status, 1, a.out);
  assert.match(a.out, /no such file/);
  const fake = path.join(home, 'Cheaper.app');
  fs.mkdirSync(fake);
  const b = cli(['desktop', '--print', '--from', fake], home);
  const m = cli(['menubar', '--print', '--from', fake], home);
  assert.strictEqual(b.status, 0, b.out);
  assert.strictEqual(b.out, m.out);
  const steps = JSON.parse(b.out.slice(b.out.indexOf('{'))).steps;
  assert.deepStrictEqual(steps.map((x) => x.step), ['install', 'record', 'gateway', 'launch']);
  assert.strictEqual(steps[1].port, 8791);
  assert.deepStrictEqual(fs.readdirSync(home), ['Cheaper.app'], '--print wrote nothing');
});

test('the real CLI: `desktop --help` and `menubar --help` print the shared entry', () => {
  const home = sandbox();
  for (const cmd of ['desktop', 'menubar']) {
    const r = cli([cmd, '--help'], home);
    assert.strictEqual(r.status, 0, r.out);
    assert.match(r.out, /cheaper-desktop|Cheaper menu bar/);
  }
});
