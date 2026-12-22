'use strict';
// opener.js: how the sign-in address reaches the browser. Pure: `spawn` is injected, so no browser is ever launched.

const test = require('node:test');
const assert = require('node:assert');
const { EventEmitter } = require('events');
const { openUrl } = require('../src/account/opener');

// The address the CLI really opens: it carries several `&`, which is the whole point of this module.
const URL_WITH_AMPERSANDS = 'https://account.cheaper.app/authorize?response_type=code&client_id=cheaper-cli'
  + '&redirect_uri=http%3A%2F%2F127.0.0.1%3A53124%2Fcallback&state=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'
  + '&code_challenge=BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB&code_challenge_method=S256&platform=win32';

function fakeSpawn() {
  const calls = [];
  const sp = (cmd, args, options) => {
    const child = new EventEmitter();
    child.unref = () => { child.unrefd = true; };
    calls.push({ cmd, args, options, child });
    return child;
  };
  sp.calls = calls;
  return sp;
}

test('Windows: rundll32 url.dll,FileProtocolHandler with the address as ONE argument; never cmd, never start', () => {
  const sp = fakeSpawn();
  assert.strictEqual(openUrl(URL_WITH_AMPERSANDS, null, { platform: 'win32', spawn: sp }), true);
  assert.strictEqual(sp.calls.length, 1);
  const c = sp.calls[0];
  assert.strictEqual(c.cmd, 'rundll32.exe');
  assert.deepStrictEqual(c.args, ['url.dll,FileProtocolHandler', URL_WITH_AMPERSANDS], 'the address, & and all, is one untouched argument');
  assert.ok(!/cmd|start/i.test(c.cmd + c.args[0]), 'no shell is involved');
  assert.ok((URL_WITH_AMPERSANDS.match(/&/g) || []).length >= 5, 'non-empty companion: the test address really has ampersands');
});

test('macOS uses open and Linux and the rest use xdg-open, each with the address as one argument', () => {
  for (const [platform, cmd] of [['darwin', 'open'], ['linux', 'xdg-open'], ['freebsd', 'xdg-open']]) {
    const sp = fakeSpawn();
    assert.strictEqual(openUrl(URL_WITH_AMPERSANDS, null, { platform, spawn: sp }), true);
    assert.deepStrictEqual([sp.calls[0].cmd, sp.calls[0].args], [cmd, [URL_WITH_AMPERSANDS]], platform);
  }
});

test('the launcher is detached with ignored stdio and unref\'d, so it neither blocks nor inherits the terminal', () => {
  const sp = fakeSpawn();
  openUrl('https://account.cheaper.app/authorize?x=1', null, { platform: 'linux', spawn: sp });
  assert.strictEqual(sp.calls[0].options.detached, true);
  assert.strictEqual(sp.calls[0].options.stdio, 'ignore');
  assert.strictEqual(sp.calls[0].child.unrefd, true);
});

test('a launcher that is missing reports through onError instead of crashing the process', () => {
  const sp = fakeSpawn();
  let reported = 0;
  assert.strictEqual(openUrl('https://x.test/', () => { reported++; }, { platform: 'linux', spawn: sp }), true);
  sp.calls[0].child.emit('error', Object.assign(new Error('spawn xdg-open ENOENT'), { code: 'ENOENT' }));
  assert.strictEqual(reported, 1);
  // With no onError the 'error' event is still handled (an unhandled one would throw).
  const sp2 = fakeSpawn();
  openUrl('https://x.test/', null, { platform: 'linux', spawn: sp2 });
  assert.doesNotThrow(() => sp2.calls[0].child.emit('error', new Error('boom')));
});

test('a spawn that throws synchronously is reported as false', () => {
  assert.strictEqual(openUrl('https://x.test/', null, { platform: 'linux', spawn: () => { throw new Error('nope'); } }), false);
});

test('the opener is the one index.js uses (not the shared openurl.js with its cmd /c start)', () => {
  const fs = require('fs');
  const path = require('path');
  const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'account', 'index.js'), 'utf8');
  assert.ok(/require\('\.\/opener'\)/.test(src));
  assert.ok(!/openurl/.test(src), 'index.js reaches the shared opener');
});
